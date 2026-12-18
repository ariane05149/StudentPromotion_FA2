"""Shared feature code: used by the notebook (training) AND the web app (prediction).

Keeping ONE copy guarantees that training and deployment engineer features the same way.
"""
import numpy as np
import pandas as pd

# ---- the original (un-engineered) model inputs -------------------------------------------
INPUT_COLUMNS = [
    "programme", "level", "semester_1_avg", "semester_2_avg", "annual_avg",
    "registered_modules", "passed_modules", "failed_modules",
    "registered_credits", "earned_credits", "attendance",
    "core_modules_failed", "reassessment_modules", "previous_repeats",
]
CATEGORICAL_INPUTS = ["programme"]
NUMERIC_INPUTS = [c for c in INPUT_COLUMNS if c not in CATEGORICAL_INPUTS]

# ---- engineered indicators (each one is justified in the notebook) ------------------------
ENGINEERED_COLUMNS = [
    "pass_rate", "fail_rate", "credit_completion_rate", "credit_gap",
    "semester_change", "semester_min", "core_fail_flag",
    "reassessment_rate", "repeat_flag", "low_attendance_flag",
]
MODEL_NUMERIC = NUMERIC_INPUTS + ENGINEERED_COLUMNS
MODEL_CATEGORICAL = CATEGORICAL_INPUTS

# Columns that must NEVER be used as predictors (names, IDs, label, post-decision stamps, sensitive)
EXCLUDED_FROM_MODEL = [
    "student_id", "student_name", "gender", "age", "fees_balance_rwf", "promotion_decision",
    "decision_recorded_at", "raw_id", "source_system", "ingestion_batch", "notes",
]

KNOWN_PROGRAMMES = [
    "Civil Engineering", "Electrical Engineering", "Information Technology",
    "Mechanical Engineering", "Software Engineering",
]
VALID_LEVELS = (5, 6, 7)
PASS_MARK = 50.0
LOW_ATTENDANCE = 75.0


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """Return INPUT_COLUMNS + ENGINEERED_COLUMNS. NaN stays NaN (it is handled by the imputer
    inside the pipeline, fitted on training folds only). Never creates Inf."""
    out = df[INPUT_COLUMNS].copy()
    for c in NUMERIC_INPUTS:
        out[c] = pd.to_numeric(out[c], errors="coerce")
    reg_m = out["registered_modules"].where(out["registered_modules"] > 0)
    reg_c = out["registered_credits"].where(out["registered_credits"] > 0)
    out["pass_rate"] = out["passed_modules"] / reg_m
    out["fail_rate"] = out["failed_modules"] / reg_m
    out["credit_completion_rate"] = out["earned_credits"] / reg_c
    out["credit_gap"] = out["registered_credits"] - out["earned_credits"]
    out["semester_change"] = out["semester_2_avg"] - out["semester_1_avg"]
    out["semester_min"] = out[["semester_1_avg", "semester_2_avg"]].min(axis=1, skipna=False)
    out["core_fail_flag"] = (out["core_modules_failed"] > 0).astype(float).where(out["core_modules_failed"].notna())
    out["reassessment_rate"] = out["reassessment_modules"] / reg_m
    out["repeat_flag"] = (out["previous_repeats"] > 0).astype(float).where(out["previous_repeats"].notna())
    out["low_attendance_flag"] = (out["attendance"] < LOW_ATTENDANCE).astype(float).where(out["attendance"].notna())
    return out.replace([np.inf, -np.inf], np.nan)


def validate_input(row: dict) -> list:
    """Mandatory-input check for NEW / LIVE students. Returns a list of error messages.
    An empty list means the record may be scored. No value is ever invented here."""
    errors = []
    def num(k):
        v = row.get(k)
        if v is None or (isinstance(v, float) and np.isnan(v)) or str(v).strip() == "":
            errors.append(f"{k} is missing")
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            errors.append(f"{k} is not a number ({v!r})")
            return None
        if not np.isfinite(f):
            errors.append(f"{k} is not finite")
            return None
        return f

    if not str(row.get("programme") or "").strip():
        errors.append("programme is missing")
    v = {k: num(k) for k in NUMERIC_INPUTS}
    if v["level"] is not None and v["level"] not in VALID_LEVELS:
        errors.append("level must be 5, 6 or 7")
    for k in ("semester_1_avg", "semester_2_avg", "annual_avg", "attendance"):
        if v[k] is not None and not (0 <= v[k] <= 100):
            errors.append(f"{k} must be between 0 and 100 (got {v[k]})")
    for k in ("registered_modules", "passed_modules", "failed_modules", "registered_credits",
              "earned_credits", "core_modules_failed", "reassessment_modules", "previous_repeats"):
        if v[k] is not None and v[k] < 0:
            errors.append(f"{k} cannot be negative (got {v[k]})")
    if v["registered_modules"] is not None and v["registered_modules"] <= 0:
        errors.append("registered_modules must be greater than 0")
    if None not in (v["registered_modules"], v["passed_modules"], v["failed_modules"]):
        if v["passed_modules"] + v["failed_modules"] != v["registered_modules"]:
            errors.append("module counts are inconsistent (passed + failed must equal registered)")
    if None not in (v["registered_credits"], v["earned_credits"]):
        if v["earned_credits"] > v["registered_credits"]:
            errors.append("earned_credits is greater than registered_credits")
    if None not in (v["registered_modules"], v["passed_modules"], v["registered_credits"], v["earned_credits"]):
        if v["passed_modules"] == v["registered_modules"] and v["earned_credits"] != v["registered_credits"]:
            errors.append("all modules passed but earned credits differ from registered credits")
        if v["passed_modules"] == 0 and v["earned_credits"] != 0:
            errors.append("no module passed but earned credits are not zero")
    if None not in (v["failed_modules"], v["core_modules_failed"]):
        if v["core_modules_failed"] > v["failed_modules"]:
            errors.append("core_modules_failed is greater than failed_modules")
    if None not in (v["semester_1_avg"], v["semester_2_avg"], v["annual_avg"]):
        if abs(v["annual_avg"] - (v["semester_1_avg"] + v["semester_2_avg"]) / 2) > 1.5:
            errors.append("annual_avg is inconsistent with the two semester averages")
    return errors
