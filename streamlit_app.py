"""Run with streamlit run streamlit_app.py"""
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from queue import Empty
import json
import math
import streamlit as st
import bps_core as b
import workspace as w

st.set_page_config(page_title="BPS · Research Generator",page_icon="🏢",layout="wide")
st.markdown("""<style>
.block-container{max-width:1250px;padding-top:3.4rem}
[data-testid=stSidebar] {border-right:1px solid #94a3b840}
[data-testid=stMetricValue]{font-size:1.65rem}
h1,h2,h3{letter-spacing:-.035em}
[data-testid=stSidebar] div[role=radiogroup] {gap:.85rem}
</style>""",unsafe_allow_html=True)
S=st.session_state
PAGES=["Drawings","Geometry","Envelope","Internal loads","HVAC","Confidence","Review & generate"]

def goto(page):
    S.page=page

def reset():
    S.clear()

def install(g,rows,source=None):
    S.g=g
    S.rows=rows
    S.source=source
    S.originals=[r["name"] if source else None for r in rows]
    S.active=0
    S.rev=S.get("rev",0)+1
    S.bundle=None
    S.previous_zones=w.zones_for(g)

if "g" not in S:
    initial=asdict(b.Inputs())
    install(initial,[w.default_system("AHU_1",w.zones_for(initial))])

def refresh():
    S.rev+=1
    S.bundle=None

def edit(scope,k,widget):
    obj=S.g if scope=="g" else S.rows[scope]
    val=S[widget]
    obj[k]=tuple(val) if k=="occ_days" else val
    S.bundle=None

def field(k,label,scope="g",choices=None,**options):
    obj=S.g if scope=="g" else S.rows[scope]
    val=obj[k]
    widget=f"v{S.rev}_{scope}_{k}"
    args=dict(key=widget,on_change=edit,args=(scope,k,widget),**options)
    if widget not in S:
        S[widget]=list(val) if isinstance(val,(tuple,list)) else val
    if isinstance(val,(tuple,list)):
        return st.multiselect(label,choices,**args)
    if choices is not None:
        return st.selectbox(label,choices,**args)
    if isinstance(val,bool):
        return st.toggle(label,**args)
    if isinstance(val,str):
        return st.text_input(label,**args)
    if isinstance(val,int):
        return st.number_input(label,step=1,**args)
    return st.number_input(label,step=0.1,format="%.3f",**args)

def fields(items,scope="g",n=3):
    cols=st.columns(min(n,len(items)))
    for j,(k,label) in enumerate(items):
        with cols[j%len(cols)]:
            field(k,label,scope)

def nav(label,to):
    st.button(label,on_click=goto,args=(to,),type="primary")

@st.fragment(run_every=2)
def progress():
    job=S.job
    while True:
        try:
            kind,value=job.events.get_nowait()
        except Empty:
            break
        if kind in ("usage","status"):
            setattr(job,kind,value)
            continue
        del S.job
        if kind=="done":
            install(w.asdict(w.geometry(value["geometry"])),value["hvac"],value)
            S.page="Confidence"
            S.notice=("success","The generator is populated. Review the assumptions before exporting.")
        elif kind=="cancelled":
            S.notice=("warning","Search stopped. Earlier requests may have incurred charges.")
        else:
            S.notice=("error","Extraction stopped. "+value+" Earlier requests may have incurred charges.")
        st.rerun()
    st.title("Reading the drawings")
    st.text(job.status)
    st.caption(f"{job.usage.get('requests',0)} requests · {b.usage_label(job.usage)}")
    st.info("Keep this tab connected. If you reload or close it, you may lose the results and requests may continue.")
    if st.button("Stop after current request",disabled=job.cancel.is_set()):
        job.cancel.set()
        st.rerun(scope="fragment")

if S.get("job"):
    progress()
    st.stop()

g=S.g
rows=S.rows
problem=None
try:
    p=w.geometry(g)
    zones,surfaces,windows,shades=b.model_geometry(p)
    zone_names=[z["name"] for z in zones]
    if zone_names!=S.previous_zones:
        added=w.synchronize(rows,zone_names)
        S.previous_zones=zone_names
        refresh()
        S.notice=("warning","Geometry changed. Review HVAC assignments. New zones go to the first system.")
    else:
        for r in rows:
            if r["heating"]=="Heat pump":
                r["control_zone"]=""
            elif r["control_zone"] not in r["zones"]:
                r["control_zone"]=next(iter(r["zones"]),"")
except (ValueError,ArithmeticError) as e:
    problem=str(e)
    zone_names=S.previous_zones

with st.sidebar:
    st.markdown("### BPS &nbsp; / &nbsp; Research")
    st.caption("ENERGYPLUS 25.2   ·   WEB PILOT")
    page=st.radio("Workspace",PAGES,key="page",label_visibility="collapsed")
    st.divider()
    if not problem:
        st.metric("Gross floor area",f"{sum(z['area'] for z in zones):,.0f} m²")
        st.caption(f"{len(zones)} thermal zones  ·  {len(rows)} air systems")
    st.caption("Session only. Download your files before refreshing.")
    with st.popover("Reset project"):
        st.write("Clear this session and start again?")
        st.button("Clear project",on_click=reset)

if "notice" in S:
    severity,message=S.pop("notice")
    getattr(st,severity)(message)
if problem:
    st.error(problem)

def preview():
    if problem:return
    view=st.radio("Drawing",["Plan","Dimensions","South","East"],horizontal=True)
    if view=="Dimensions":
        svg=b.shape_schematic(p)
    elif view in ("South","East"):
        svg=b.elevation(p,surfaces,windows,shades,view[0])
    else:
        svg=b.plan(p,zones,windows,shades)
    st.image(svg,width="stretch")

def drawings():
    st.title("Build an energy model")
    st.write("Extract inputs from drawings or begin with an editable four-zone floor plan.")
    a,c=st.columns([1.65,1])
    with a,st.container(border=True):
        st.subheader("Drawings & specifications")
        st.caption("Use only files approved for processing on this host and by OpenAI. Avoid restricted or confidential drawings.")
        with st.form("extract",clear_on_submit=True):
            files=st.file_uploader("PDF files",type=["pdf"],accept_multiple_files=True,help="Up to 150 MiB combined. Files are uploaded to the server when selected.")
            context=st.text_input("Building context (optional)",placeholder="City, building use, construction year, district heat…",max_chars=1500)
            model=st.text_input("OpenAI model ID",value="gpt-6.1-terra",help="Use a model available to your project with image and structured output support.")
            key=st.text_input("Your OpenAI API key",type="password",autocomplete="off")
            st.caption("This server receives your key for the run. Starting a search sends context, text and selected images to OpenAI in multiple paid requests. Results replace current inputs.")
            submitted=st.form_submit_button("Start API search",type="primary",disabled=bool(problem))
        if submitted:
            if not files or not key.strip() or not model.strip():
                st.error("Provide PDF files, a model ID and your key.")
            elif sum(f.size for f in files)>w.MAX_BYTES:
                st.error("Reduce the combined PDF size to 150 MiB.")
            else:
                job=w.Job()
                try:
                    job.start(key.strip(),model.strip(),context,[(f.name,f.getvalue()) for f in files],g,rows)
                except ValueError as e:
                    st.warning(str(e))
                else:
                    S.job=job
                    st.rerun()
    with c,st.container(border=True):
        st.subheader("Manual setup")
        st.write("No API key required. Start with the current model and edit each section.")
        if not problem:
            st.image(b.shape_schematic(p),width="stretch")
        nav("Edit geometry","Geometry")
        st.caption("Each floor has four thermal zones. The download includes a native IDF, diagrams and model inputs.")
    st.caption("Use one browser tab throughout extraction. A cloud restart or browser reload can discard this session.")

def geometry_page():
    st.title("Geometry")
    a,c=st.columns([1,1.3])
    with a:
        field("shape","Footprint",choices=b.SHAPES)
        fields([("ew","a · East–west (m)"),("ns","b · North–south (m)")])
        if g["shape"]!="Rectangle":
            st.caption(b.SHAPE_NOTES[g["shape"]])
            fields([("c","c (m)"),("d","d (m)")])
        fields([("storeys","Above grade"),("below_grade_storeys","Below grade")])
        field("height","Floor height (m)")
        st.caption("Four zones per storey · 20 storeys maximum")
    with c:preview()
    nav("Edit envelope","Envelope")

def envelope():
    st.title("Envelope")
    st.caption("RSI applies to the insulation layer. Slab RSI is applied across the entire ground-contact slab.")
    for col,k,label in zip(st.columns(4),["wall_r","roof_r","floor_r","window_u"],["Wall RSI","Roof RSI","Slab RSI","Window USI"]):
        with col:field(k,label,choices=list(map(float,b.BINS[k])))
    field("window_shgc","Solar heat gain coefficient")
    st.subheader("Windows & shading")
    for d in ["North","South","East","West"]:
        k=d[0].lower()
        cols=st.columns(4)
        with cols[0]:field("wwr_"+k,d+" WWR (%)",choices=list(map(float,b.BINS["wwr_"+k])))
        with cols[1]:field("overhang_"+k,d+" overhang")
        with cols[2]:field("overhang_depth_"+k,"Projection (m)",disabled=not g["overhang_"+k])
        with cols[3]:field("overhang_gap_"+k,"Head gap (m)",disabled=not g["overhang_"+k])
    st.caption("Fixed infiltration · 0.25 L/s per m² of above-grade exterior envelope")
    nav("Edit internal loads","Internal loads")

def loads():
    st.title("Internal loads")
    fields([("area_per_person","Floor area (m²/person)"),("watts_per_person","Heat gain (W/person)"),
            ("lighting_w_m2","Lighting (W/m²)"),("equipment_w_m2","Equipment (W/m²)")],n=2)
    st.subheader("Occupancy")
    field("occ_days","Occupied days",choices=b.WEEKDAYS)
    fields([("occ_start","Arrival (HH:MM)"),("occ_end","Departure (HH:MM)")])
    nav("Edit HVAC","HVAC")

def select_ahu():
    S.active=S.ahu_index

def add_ahu():
    i=1
    while f"ahu_{i}" in [r["name"].casefold() for r in rows]:
        i+=1
    rows.append(w.default_system(f"AHU_{i}",[]))
    S.originals.append(None)
    S.active=len(rows)-1
    S.pop("ahu_index",None)
    refresh()

def remove_ahu():
    rows.pop(S.active)
    S.originals.pop(S.active)
    S.active=0
    S.pop("ahu_index",None)
    w.synchronize(rows,zone_names)
    refresh()

def assign(i):
    selected=set(S[f"assigned_{S.rev}_{i}"])
    if not selected:
        S.notice=("warning","Each air system needs at least one zone.")
        refresh()
        return
    rows[i]["zones"]=[z for z in zone_names if z in selected]
    for j,r in enumerate(rows):
        if i!=j:
            r["zones"]=[z for z in r["zones"] if z not in selected]
    added=w.synchronize(rows,zone_names)
    if added:S.notice=("warning","Unassigned zones returned to the first system. To move zones, select them on the receiving AHU.")
    refresh()

def hvac():
    st.title("Air systems")
    if problem:
        st.info("Correct the building inputs to edit system assignments.")
        return
    a,c,d=st.columns([3,1,1],vertical_alignment="bottom")
    with a:
        if "ahu_index" not in S:S.ahu_index=S.active
        st.selectbox("Active system",list(range(len(rows))),format_func=lambda i:f"{i+1} · {rows[i]['name']} ({len(rows[i]['zones'])} zones)",
                     key="ahu_index",on_change=select_ahu)
    c.button("Add system",on_click=add_ahu,disabled=len(rows)>=len(zone_names))
    d.button("Remove",on_click=remove_ahu,disabled=len(rows)==1,help="Returns this AHU’s zones to the first remaining system.")
    i=S.active
    r=rows[i]
    field("name","System name",i,max_chars=48)
    st.multiselect("Served zones",zone_names,default=r["zones"],key=f"assigned_{S.rev}_{i}",on_change=assign,args=(i,),
                   help="Select zones here to transfer them from other AHUs. Unassigned zones return to the first system.")
    if not r["zones"]:st.warning("Select the zones this AHU will take over.")
    with st.container(border=True):
        st.subheader("Heating & air distribution")
        a,c,d=st.columns(3)
        with a:
            field("heating","Main heating",i,b.CHOICES["heating"])
            if r["heating"]=="Heat pump":
                field("rated_heating_cop","Rated heating COP",i)
                field("backup","Backup heating",i,b.CHOICES["backup"])
            elif r["zones"]:
                field("control_zone","Control zone",i,r["zones"])
        with c:
            field("fan_type","Fan",i,b.CHOICES["fan_type"])
            field("min_terminal_airflow_fraction","Terminal minimum (0–1)",i,disabled=r["fan_type"]=="Constant")
        with d:
            field("perimeter_heating","Duct reheat",i)
            field("reheat_fuel","Terminal fuel",i,b.CHOICES["reheat_fuel"],disabled=not r["perimeter_heating"])
            st.caption("Single-speed DX cooling · fixed")
    with st.expander("Outdoor air & heat recovery",expanded=True):
        a,c,d=st.columns(3)
        with a:
            field("ventilation_mode","Minimum ventilation during",i,b.CHOICES["ventilation_mode"])
            field("outdoor_air_lps_m2","Outdoor air (L/s·m²)",i)
        with c:
            field("dcv","CO₂ demand control",i)
            if r["dcv"]:
                fields([("co2_low","Low (ppm)"),("co2_high","High (ppm)")],i)
        with d:
            field("heat_recovery","Heat recovery",i)
            field("economizer","Economizer",i)
            if r["economizer"]:field("economizer_high","Outdoor limit (°C)",i)
    with st.expander("Operating hours & thermostats"):
        field("days","Operating days",i,b.DAY_NAMES)
        fields([("start","Start (HH:MM)"),("end","End (HH:MM)")],i)
        field("night_cycle","Night cycling",i)
        fields([("occupied_heat","Occupied heating (°C)"),("occupied_cool","Occupied cooling (°C)"),
                ("unoccupied_heat","Unoccupied heating (°C)"),("unoccupied_cool","Unoccupied cooling (°C)")],i,2)
    with st.expander("Supply air temperature"):
        field("sat_mode","Control",i,b.CHOICES["sat_mode"])
        if r["sat_mode"]=="Constant":
            field("sat_fixed","Setpoint (°C)",i)
        else:
            fields([("sat_min","Minimum SAT (°C)"),("sat_max","Maximum SAT (°C)")],i)
            if r["sat_mode"]=="Outdoor reset":
                fields([("oat_low","Low outdoor (°C)"),("oat_high","High outdoor (°C)")],i)
            else:
                fields([("trim","Trim (°C)"),("respond","Response (°C)"),("request_offset","Offset (°C)"),("update_minutes","Interval (min)")],i,2)
    for err in b.hvac_validate([b.HVACSystem(**r) for r in rows],zone_names):
        st.error(err)
    nav("Review model","Review & generate")

def report():
    return w.audit(S.source,g,rows,S.originals) if S.source else None

def confidence():
    st.title("Confidence & evidence")
    if not S.source:
        st.info("The confidence report appears after a drawing search. Manual models can go directly to review.")
        nav("Go to drawings","Drawings")
        return
    data=S.source
    rep=report()
    perf=data["performance"]
    st.caption(f"{data['model']} · {perf['elapsed_seconds']/60:.1f} min · {b.usage_label(perf['totals'])} using the desktop rate table")
    for col,level in zip(st.columns(3),b.LEVELS):
        col.metric(level+" confidence",sum(r["confidence"]==level for r in rep.rows))
    st.write("Edit inputs in their model sections. Confidence reflects the original extraction.")
    a,c=st.columns(2)
    level=a.selectbox("Confidence",["All",*b.LEVELS])
    section=c.selectbox("Section",["All",*dict.fromkeys(r["section"] for r in rep.rows)])
    subset=[r for r in rep.rows if level in ("All",r["confidence"]) and section in ("All",r["section"])]
    if subset:
        subset.sort(key=lambda r:r["confidence"]!="Low")
        st.dataframe([{k.title():b.display(r[k]) for k in ("section","field","confidence","value","current","status","basis","reason","source")} for r in subset],
                     hide_index=True,width="stretch")
        r=subset[st.selectbox("Inspect evidence",list(range(len(subset))),format_func=lambda j:subset[j]["section"]+" · "+subset[j]["field"])]
        st.text(r["reason"])
        for flag in r["flags"]:st.text("• "+flag)
        for fid in r["refs"]:st.text(rep.fact_line(fid))
        for line in rep.decision_lines(r):st.text(line)
    else:st.info("No matching fields.")
    with st.expander("Operating sequences"):st.text(data["sequence_report"])
    with st.expander("Drawing inventory & warnings"):
        st.dataframe([dict(ID=k,PDF=m["file"],Page=m["page"],Sheet=m.get("sheet",""),Title=m.get("title","")) for k,m in data["sheets"].items()],hide_index=True)
        st.text("\n".join(data["warnings"]))
    with TemporaryDirectory() as tmp:
        w.reports(rep,Path(tmp))
        for col,path in zip(st.columns(2),sorted(Path(tmp).iterdir())):
            col.download_button("Download "+path.suffix[1:].upper(),path.read_bytes(),path.name,on_click="ignore")
    nav("Review model","Review & generate")

def review():
    st.title("Review & generate")
    if problem:return
    systems=[b.HVACSystem(**r) for r in rows]
    errors=b.hvac_validate(systems,zone_names)
    if not p.occ_days:errors.append("Select at least one occupied day.")
    for r in [g,*rows]:
        if any(isinstance(v,float) and not math.isfinite(v) for v in r.values()):
            errors.append("Use finite numbers for all inputs.")
    st.caption(f"{p.shape} · {p.ew:g} × {p.ns:g} m · {p.storeys} above grade · {p.below_grade_storeys} below grade")
    a,c=st.columns([1.3,1])
    with a:preview()
    with c:
        st.subheader("Fabric & loads")
        st.write(f"Wall / roof / slab RSI  ·  {p.wall_r:g} / {p.roof_r:g} / {p.floor_r:g}")
        st.write(f"Window USI  ·  {p.window_u:g}   ·   SHGC {p.window_shgc:g}")
        st.write("WWR  ·  "+"  ·  ".join(f"{d.upper()} {g['wwr_'+d]:g}%" for d in "nsew"))
        st.write(f"{p.area_per_person:g} m²/person  ·  {p.occ_start}–{p.occ_end}")
        st.write(f"Lighting {p.lighting_w_m2:g} W/m²  ·  Equipment {p.equipment_w_m2:g} W/m²")
    for r,system in zip(rows,systems):
        with st.container(border=True):
            st.text("\n".join(b.review_system(system)))
            if not errors:
                for _,msg in b.operational_checks(r,g):st.warning(msg)
    for e in errors:st.error(e)
    if S.source:st.info("Check low-confidence inputs. The ZIP includes source excerpts, filenames and the project context.")
    st.caption("Structural checks only. Run the final IDF in EnergyPlus 25.2 with the appropriate weather file to verify operation.")
    if st.button("Generate model",type="primary",disabled=bool(errors)):
        try:
            with st.spinner("Building geometry and HVAC…"):
                S.bundle=w.export(g,rows,report())
        except (ValueError,RuntimeError,ArithmeticError) as e:
            st.error(str(e))
    if S.bundle and not errors:
        st.success("Native model generated and structural checks passed.")
        a,c=st.columns(2)
        a.download_button("Download HVAC model",S.bundle[0],"building_HVAC.idf","application/octet-stream",on_click="ignore")
        c.download_button("Download full package",S.bundle[1],"BPS_model.zip","application/zip",on_click="ignore")
        st.caption("The package contains both IDFs, a browser preview, diagrams, inputs and the HVAC report.")

dict(zip(PAGES,[drawings,geometry_page,envelope,loads,hvac,confidence,review]))[page]()
