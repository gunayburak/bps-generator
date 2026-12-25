# BPS Research Generator · Streamlit pilot

A browser interface for the v14.1 native EnergyPlus 25.2 generator. The app builds IDFs. Run the downloaded HVAC model separately in EnergyPlus with a compatible EPW.

## Deploy privately

1. Start a private GitHub repository. Place the extracted files at its root, including all three Python files and the requirements file. The optional hidden .streamlit folder contains theme and upload settings. Commit to the main branch. Keep credentials, drawings, reports and generated models out of Git.
2. Sign in at [Streamlit Community Cloud](https://share.streamlit.io/). Authorize GitHub access for this repository. Select **Create app**, choose the repository and branch, and enter `streamlit_app.py` as the main file.
3. In **Advanced settings**, choose Python 3.12. Leave secrets empty. Deploy and verify that access is private in the sharing settings before inviting any testers. [Deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) · [Sharing guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app).
4. Test manual generation first. Open **Review & generate**, click **Generate model** and download the full package. Inspect the HVAC IDF and the HTML preview.

## Using the pilot

- **Manual** – edit geometry, envelope, loads and HVAC. To move zones, select them on the receiving air handler. Adding storeys assigns new zones to the first system. Review assignments whenever the footprint changes.
- **Extraction** – use unlocked, non-sensitive PDF sets up to 150 MiB combined. Use only documents approved for the host and OpenAI. Choosing files uploads them to the host. The app receives the API key and uses it for the run. Only enter a dedicated key on a deployment you trust. Enter an available model ID with image input and structured outputs. The default model and cost estimates come from the original desktop version. Check access and actual charges in your API account.
- **Start API search** makes multiple paid requests using the current model as the starting point. Text and page images are sent with project context. Keep the tab connected. Stop takes effect between requests. One extraction runs per server process. There is no persistent job queue, spending cap or recovery after a restart. Reloading can lose results while requests continue.
- **Confidence** displays the original evidence alongside current edits. Export CSV or JSON for review. Gas and electric coils can represent hydronic or district heat. Check the assumed fuel before interpreting end uses. The native model has no explicit district energy loop.
- **Review & generate** checks structure and produces the HVAC IDF, geometry-only IDF, preview, diagrams and input files. AI exports may contain source excerpts, context and file names. Store them accordingly.

The application uses session state and per-run temporary folders. It does not intentionally save API keys or PDFs in the project or its downloads. The web pilot omits the desktop-only reference-building comparison and local PDF viewer. There is no EnergyPlus installation on the server. Check resource usage with representative drawings before group use.

## Local launch

Use Python 3.12 from the extracted folder.

```sh
python -m venv .venv
# Activate .venv for your shell, then run
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```
