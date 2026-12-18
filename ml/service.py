"""Prediction service shared by the notebook and the Flask app.

- Loads the saved joblib pipeline ONLY from the project's models/ folder and checks its SHA-256
  against the metadata file first (never load an untrusted model file).
- Validates the feature schema, blocks invalid/missing mandatory inputs (NOT_SCORED) and never invents values.
- Scores are model scores, NOT calibrated probabilities. Output is advisory only.
"""
import hashlib, json, logging, sys
from pathlib import Path
import numpy as np
import pandas as pd

from ml.features import INPUT_COLUMNS, KNOWN_PROGRAMMES, engineer_features, validate_input

log = logging.getLogger("promotion.ml")

ACTIONS = {
    "PROMOTED": "Model leans PROMOTED – Registrar must verify marks and regulations before confirming.",
    "REPEAT": "Model leans REPEAT – Registrar must check the academic record and regulations; consider appeal rights.",
    "REVIEW": "Model leans REVIEW – refer to HoD/Registrar for a manual academic review.",
}


class ModelError(Exception):
    """Meaningful problem with the model artifact (missing, tampered, wrong schema...)."""


class ModelService:
    def __init__(self, model_path, meta_path):
        self.model_path, self.meta_path = Path(model_path), Path(meta_path)
        self.pipeline, self.meta, self.error, self.warning = None, None, None, None
        self.load()

    # ---------------------------------------------------------------- loading / start-up validation
    def load(self):
        import joblib
        try:
            if not self.meta_path.exists():
                raise ModelError(f"Model metadata not found: {self.meta_path.name}. Run scripts/export_model.py or the notebook.")
            if not self.model_path.exists():
                raise ModelError(f"Model artifact not found: {self.model_path.name}. Run the notebook to export it.")
            self.meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
            import sklearn
            if self.meta.get("scikit_learn") and self.meta["scikit_learn"] != sklearn.__version__:
                self.warning = (f"Model was exported with scikit-learn {self.meta['scikit_learn']} but {sklearn.__version__} is installed. "
                                "If loading fails, run  pip install -r requirements.txt  or re-export the model (python scripts/export_model.py).")
                log.warning(self.warning)
            digest = hashlib.sha256(self.model_path.read_bytes()).hexdigest()
            if digest != self.meta.get("artifact_sha256"):
                raise ModelError("Model file hash does not match its metadata – file is untrusted or was modified. Not loaded.")
            if self.meta.get("feature_schema", {}).get("input_columns") != INPUT_COLUMNS:
                raise ModelError("Feature schema in the model metadata differs from the application's schema. Re-export the model.")
            self.pipeline = joblib.load(self.model_path)
            self._smoke_test()
            self.error = None
            log.info("Model %s (%s) loaded OK", self.meta.get("model_version"), self.meta.get("algorithm"))
        except ModelError as e:
            self.pipeline, self.error = None, str(e)
            log.error("Model not available: %s", self.error)
        except Exception as e:  # noqa
            self.pipeline, self.error = None, f"Model could not be loaded ({type(e).__name__}: {e}). {self.warning or 'Re-export the model with scripts/export_model.py in this environment.'}"
            log.exception("Model load failure")

    def _smoke_test(self):
        ref = self.meta["smoke_test"]
        df = pd.DataFrame([ref["input"]])[INPUT_COLUMNS]
        pred = self.pipeline.predict(df)[0]
        if pred != ref["expected_label"]:
            raise ModelError("Start-up validation failed: the reloaded model gives a different answer on the reference record.")
        Xt = self.pipeline[:-1].transform(df)
        Xt = Xt.toarray() if hasattr(Xt, "toarray") else np.asarray(Xt)
        if not np.isfinite(Xt).all():
            raise ModelError("Start-up validation failed: transformed features contain NaN/Inf.")

    @property
    def ready(self):
        return self.pipeline is not None

    @property
    def version(self):
        return (self.meta or {}).get("model_version", "unavailable")

    @property
    def classes(self):
        return list(self.pipeline.classes_) if self.ready else []

    # ---------------------------------------------------------------- prediction
    def predict_records(self, records):
        """records: list of dicts with INPUT_COLUMNS. Returns one result dict per record."""
        if not self.ready:
            raise ModelError(self.error or "Model is not loaded.")
        out = []
        for rec in records:
            res = {"inputs": {c: rec.get(c) for c in INPUT_COLUMNS}, "engineered": {}, "status": "NOT_SCORED",
                   "reason": "", "predicted_label": None, "scores": {}, "action": "", "warnings": []}
            errs = validate_input(rec)
            if errs:
                res["reason"] = "; ".join(errs)
                res["action"] = "No recommendation issued. Correct the source record and run again."
                out.append(res); continue
            df = pd.DataFrame([rec])[INPUT_COLUMNS]
            eng = engineer_features(df)
            res["engineered"] = {k: (None if pd.isna(v) else round(float(v), 4)) for k, v in eng.iloc[0].items() if k not in INPUT_COLUMNS}
            Xt = self.pipeline[:-1].transform(df)
            Xt = Xt.toarray() if hasattr(Xt, "toarray") else np.asarray(Xt)
            if not np.isfinite(Xt).all():                      # defence in depth
                res["reason"] = "Transformed features contain NaN/Inf – blocked."; out.append(res); continue
            proba = self.pipeline.predict_proba(df)[0]
            classes = list(self.pipeline.classes_)
            res["scores"] = {c: round(float(p), 4) for c, p in zip(classes, proba)}
            res["predicted_label"] = classes[int(np.argmax(proba))]
            res["status"] = "SCORED"
            if str(rec.get("programme")) not in KNOWN_PROGRAMMES:
                res["warnings"].append("Programme was not in the training data – treat the score with extra caution.")
            if max(proba) < 0.6:
                res["warnings"].append("Low separation between classes – manual review recommended.")
            if res["warnings"]:
                res["status"] = "SCORED_WITH_WARNING"
            res["action"] = ACTIONS[res["predicted_label"]]
            out.append(res)
        return out
