# Zippto Night Owl Streamlit Dashboard

## Run locally

From the project root, create and activate a virtual environment, then install
the project dependencies:

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

On macOS or Linux, activate the environment with:

```bash
source .venv/bin/activate
```

Start the dashboard from the project root:

```bash
streamlit run dashboard/app.py
```

The app reads aggregated CSV exports from
`data/processed/powerbi/`. If they are missing, regenerate them from the project
root with:

```bash
python src/prepare_powerbi.py
```

The dashboard intentionally does not load customer-level experiment records.

## Streamlit Community Cloud

Deploy the repository with `dashboard/app.py` as the app file. The app resolves
prepared data paths relative to the repository root; commit the required
aggregated exports under `data/processed/powerbi/` along with the app and
`requirements.txt`.
