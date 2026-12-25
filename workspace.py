"""Per-session model, isolated exports and bounded, in-process extraction."""
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
from io import BytesIO
from copy import deepcopy
from queue import Queue
from threading import BoundedSemaphore, Event, Thread
import json
import re
import bps_core as b

# Only this lock is shared. No document, credential, job result or model is cached.
_pdf_slot = BoundedSemaphore(1)
MAX_BYTES = 150 * 1024**2

def geometry(values):
    return b.Inputs(**dict(values, occ_days=tuple(values["occ_days"])))

def zones_for(values):
    return [z["name"] for z in b.model_geometry(geometry(values))[0]]

def default_system(name, zones):
    return asdict(b.HVACSystem(name=name, zones=list(zones)))

def synchronize(rows, zones):
    """Keep manual assignments. Give newly created zones to the first AHU."""
    assigned = set()
    for r in rows:
        r["zones"] = [z for z in r["zones"] if z in zones]
        assigned.update(r["zones"])
    added = [z for z in zones if z not in assigned]
    rows[0]["zones"].extend(added)
    for r in rows:
        if r["heating"]=="Heat pump" or not r["zones"]:
            r["control_zone"]=""
        elif r["control_zone"] not in r["zones"]:
            r["control_zone"]=r["zones"][0]
    return added

def audit(result, g, systems, originals):
    now = {"geometry":g, "hvac":systems}
    sections = [("Geometry",result["geo_audit"],g)]
    for name,fields in result["hvac_audit"].items():
        current = systems[originals.index(name)] if name in originals else {}
        sections.append((name, fields, current))
    rows=[]
    for name,fields,current in sections:
        for key,rec in fields.items():
            value=current.get(key)
            status="Removed" if key not in current else ("Edited" if json.dumps(value)!=json.dumps(rec["value"]) else "Imported")
            rows.append(dict(rec,section=name,field=key,current=value,status=status))
    return b.WebReport(result,now,rows)

def reports(report, folder):
    for ext in ("csv","json"):
        report.write_report(folder/("BPS_confidence."+ext))

def export(g, rows, report=None):
    model=geometry(g)
    systems=[b.HVACSystem(**r) for r in rows]
    errors=b.hvac_validate(systems,zones_for(g))
    if errors:
        raise ValueError("\n".join(errors))
    with TemporaryDirectory(prefix="bps-export-") as tmp:
        root=Path(tmp)
        src=root/"building.idf"
        b.generate(model,src)
        idf,summary=b.build_model(src,systems,root)
        summary.update(source_idf=src.name,output_idf=idf.name)
        (root/"hvac_report.json").write_text(json.dumps(summary,indent=2),encoding="utf8")
        (root/"inputs.json").write_text(json.dumps(dict(geometry=g,hvac=rows),indent=2),encoding="utf8")
        if report:
            reports(report,root)
        output=BytesIO()
        with ZipFile(output,"w",ZIP_DEFLATED) as archive:
            for path in sorted(root.iterdir()):
                if path.is_file():
                    archive.write(path,path.name)
        return idf.read_bytes(),output.getvalue()

class Job:
    def __init__(self):
        self.events=Queue()
        self.cancel=Event()
        self.status="Opening documents"
        self.usage={}

    def start(self, key, model, context, files, g, rows):
        if not _pdf_slot.acquire(blocking=False):
            raise ValueError("Another drawing set is being processed. Please try again later.")
        try:
            Thread(target=self._run,args=(key,model,context,files,deepcopy(g),deepcopy(rows)),daemon=True).start()
        except BaseException:
            _pdf_slot.release()
            raise

    def _run(self,key,model,context,files,g,rows):
        def notify(kind,value):
            if kind=="status":
                self.events.put((kind,value))
        try:
            with TemporaryDirectory(prefix="bps-pdf-") as tmp:
                paths=[]
                for i,(name,data) in enumerate(files,1):
                    base=re.sub(r"[^A-Za-z0-9._ -]","_",Path(name.replace(chr(92),"/")).stem)[:100]
                    path=Path(tmp)/f"{i:02}_{base}.pdf"
                    path.write_bytes(data)
                    paths.append(path)
                files.clear()
                data=None
                result=b.run_extraction(key,model,paths,context,b.Inputs,b.HVACSystem,
                    b.model_geometry,b.hvac_validate,notify,cancel=self.cancel,
                    current_geometry=g,current_systems=rows,effort="low",mode="Standard",
                    meter=lambda totals:self.events.put(("usage",totals)))
            self.events.put(("cancelled",None) if self.cancel.is_set() else ("done",result))
        except b.ExtractionCancelled:
            self.events.put(("cancelled",None))
        except Exception as exc:
            code=getattr(exc,"status_code",None)
            msg={401:"Check the API key.",429:"The project reached its rate or usage limit.",
                 404:"Check the model ID and access for this API project.",
                 400:"Check the model’s image and structured output support."}.get(code)
            if not msg:
                msg="Check that the PDFs are readable and unlocked, and that your model and network are available."
            self.events.put(("error",msg))
        finally:
            _pdf_slot.release()
