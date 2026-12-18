"""Reproducible OFFLINE model export (retraining procedure). Never run inside the production web app.

    python scripts/export_model.py

It re-executes the notebook end-to-end (clean -> features -> tuning -> one-time hold-out test -> joblib + metadata).
After it finishes: read the new metrics in models/promotion_model_metadata.json, bump model_version if you accept
the model, then restart the web application (its start-up check verifies the file hash, schema and a smoke test).
"""
import runpy, sys
from pathlib import Path
sys.argv = [sys.argv[0]]
runpy.run_path(str(Path(__file__).with_name("build_notebook.py")), run_name="__main__")
