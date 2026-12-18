# %% [markdown]
# # FA2 – Student Automatic Promotion: LO2 Data Pipeline, Model Development and Evaluation
# **Rwanda Polytechnic – Huye College · ICT (Option IT)** · Individual assignment FA2 · December 2026
#
# This notebook runs end-to-end against **MySQL on localhost** (database `student_promotion_lo2_lab`, the
# supplied dataset, imported unchanged). It covers: environment and schema validation → profiling and issue
# register → cleaning with quarantine → transformation → feature engineering → model comparison and tuning →
# one-time hold-out evaluation → new-student predictions → saved joblib pipeline with metadata.
#
# > **Advisory only.** PROMOTED / REPEAT / REVIEW are *synthetic historical training labels*. Predictions are
# > recommendations; the lecturer/HoD verify marks, the Registrar confirms and the Administrator approves.

# %% [markdown]
# ## 1. Working environment and database connection (rubric: MySQL setup, reproducibility)
# Credentials come from environment variables (`.env`, never committed). Default = XAMPP (`root`, no password).

# %%
import os, sys, re, json, hashlib, platform, warnings, datetime as dt
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
import matplotlib.pyplot as plt
import seaborn as sns
import sklearn, joblib
from sqlalchemy import create_engine, text, inspect
from dotenv import load_dotenv

warnings.filterwarnings("ignore")
ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")
FIG = ROOT / "docs" / "figures"; FIG.mkdir(parents=True, exist_ok=True)

NAVY, GOLD, SLATE, CREAM, RED, TEAL = "#0B1F3A", "#F2B705", "#5B6B84", "#F6F2E7", "#C0392B", "#1B7F79"
plt.rcParams.update({"figure.facecolor": "white", "axes.facecolor": "white", "axes.edgecolor": SLATE,
                     "axes.titleweight": "bold", "axes.titlecolor": NAVY, "axes.labelcolor": NAVY,
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})
PALETTE = [NAVY, GOLD, SLATE, TEAL, RED, "#8E6C00"]

def savefig(name):
    plt.tight_layout(); plt.savefig(FIG / f"{name}.png", dpi=140, bbox_inches="tight"); plt.show()

DB = dict(host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "3306")),
          user=os.getenv("TRAIN_DB_USER", os.getenv("DB_ADMIN_USER", "root")),
          password=os.getenv("TRAIN_DB_PASSWORD", os.getenv("DB_ADMIN_PASSWORD", "")),
          name=os.getenv("TRAIN_DB_NAME", "student_promotion_lo2_lab"))
URL = f"mysql+pymysql://{DB['user']}:{DB['password']}@{DB['host']}:{DB['port']}/{DB['name']}"
engine = create_engine(URL)
with engine.connect() as con:
    print("Connected to:", con.execute(text("SELECT VERSION()")).scalar(), "| database:", con.execute(text("SELECT DATABASE()")).scalar())
print("Python", platform.python_version(), "| pandas", pd.__version__, "| scikit-learn", sklearn.__version__)

# %% [markdown]
# ### 1.1 Schema validation
# We check that the supplied raw tables exist with the expected columns and show the row counts.

# %%
EXPECTED = {
    "student_year_raw": ["raw_id","student_id","student_name","academic_year","programme","level","age","gender","admission_date",
        "semester_1_avg","semester_2_avg","annual_avg","registered_modules","passed_modules","failed_modules","registered_credits",
        "earned_credits","attendance","core_modules_failed","reassessment_modules","previous_repeats","fees_balance_rwf",
        "promotion_decision","decision_recorded_at","source_system","ingestion_batch","notes"],
    "module_result_raw": ["raw_id","student_id","academic_year","module_code","module_name","attempt_number","cat_score","exam_score",
        "final_score","credits","module_result","assessment_date","lecturer_code","source_system"],
    "student_prediction_samples": None, "issue_catalog": None, "lab_tasks": None,
}
insp = inspect(engine); rows = []
for t, cols in EXPECTED.items():
    present = t in insp.get_table_names()
    got = [c["name"] for c in insp.get_columns(t)] if present else []
    ok = present and (cols is None or got == cols)
    with engine.connect() as con:
        n = con.execute(text(f"SELECT COUNT(*) FROM `{t}`")).scalar() if present else None
    rows.append({"table": t, "exists": present, "columns": len(got), "schema_ok": ok, "rows": n})
schema_report = pd.DataFrame(rows); display(schema_report)
assert schema_report.schema_ok.all(), "Schema differs from the supplied dataset"
print("✔ Schema validated – raw tables are only READ in this notebook; they are never modified.")

raw_sy = pd.read_sql("SELECT * FROM student_year_raw", engine)
raw_mr = pd.read_sql("SELECT * FROM module_result_raw", engine)
samples_raw = pd.read_sql("SELECT * FROM student_prediction_samples", engine)
issue_catalog = pd.read_sql("SELECT * FROM issue_catalog", engine)
display(issue_catalog)

# %% [markdown]
# ## 2. Preprocessing overview – profiling the raw data (rubric: cleaning, diagnostics)
# Everything in the raw tables is stored as **text** (so the dirty values survive the import). We profile the
# field types, missingness, the target distribution, duplicates, invalid ranges and contradictions.

# %%
print("Raw student-year rows:", len(raw_sy), "| raw module rows:", len(raw_mr))
profile = pd.DataFrame({"mysql_type": [str(c["type"]) for c in insp.get_columns("student_year_raw")],
                        "distinct": raw_sy.nunique().values,
                        "null_or_blank": [(raw_sy[c].isna() | raw_sy[c].astype(str).str.strip().isin(["", "None"])).sum() for c in raw_sy.columns]},
                       index=raw_sy.columns)
display(profile)

# %% [markdown]
# ### 2.1 Placeholder-aware parser (shared by the whole notebook)
# `parse_num` understands decimal commas (`88,5`), percent signs (`75,0%`), `RWF 250,000`, and treats
# `''`, `N/A`, `?`, `null` and free text (`seventy`) as **not parseable → NaN + logged**. It never guesses.

# %%
PLACEHOLDERS = {"", "null", "none", "n/a", "na", "unknown", "?", "-", "--", "nan"}
def classify_cell(x):
    """Return (parsed_value, issue_type or None)."""
    if x is None: return np.nan, "missing_placeholder"
    s = str(x).strip().lower()
    if s in PLACEHOLDERS: return np.nan, "missing_placeholder"
    issue = None
    if "%" in s or "rwf" in s: issue = "format_suffix"
    s = s.replace("%", "").replace("rwf", "").strip()
    if re.fullmatch(r"-?\d+,\d{1,2}", s): s = s.replace(",", "."); issue = "decimal_comma"
    else:
        if "," in s: issue = "thousands_comma"
        s = s.replace(",", "")
    try: return float(s), issue
    except ValueError: return np.nan, "text_not_numeric"

ISSUES = []   # the ISSUE REGISTER: every problem found, with the action taken
def log_issue(table, raw_id, column, raw_value, issue, action):
    ISSUES.append(dict(table=table, raw_id=raw_id, column=column, raw_value=None if raw_value is None else str(raw_value),
                       issue_type=issue, action=action))

NUM_COLS = ["semester_1_avg","semester_2_avg","annual_avg","registered_modules","passed_modules","failed_modules",
            "registered_credits","earned_credits","attendance","core_modules_failed","reassessment_modules","previous_repeats"]
parsed = raw_sy.copy()
for c in NUM_COLS:
    res = [classify_cell(v) for v in raw_sy[c]]
    parsed[c] = [r[0] for r in res]
    for rid, v, (val, iss) in zip(raw_sy.raw_id, raw_sy[c], res):
        if iss: log_issue("student_year_raw", rid, c, v, iss, "parsed" if iss in ("decimal_comma","format_suffix","thousands_comma") else "set to NaN (not invented)")

# visual profile: missingness + target distribution
fig, ax = plt.subplots(1, 2, figsize=(12, 4))
miss = parsed[NUM_COLS].isna().sum().sort_values()
ax[0].barh(miss.index, miss.values, color=NAVY); ax[0].set_title("Missing / unparseable numeric cells (raw)")
for i, v in enumerate(miss.values): ax[0].text(v + .1, i, int(v), va="center", color=NAVY)
lab = raw_sy.promotion_decision.fillna("MISSING").value_counts()
ax[1].bar(lab.index, lab.values, color=[GOLD if k in ("PROMOTED","REPEAT","REVIEW") else SLATE for k in lab.index])
ax[1].set_title("Target values as stored (note spelling variants)"); ax[1].tick_params(axis="x", rotation=30)
savefig("01_raw_missing_and_target")

# %%
# invalid ranges / contradictions found by simple rule checks on the PARSED raw data
checks = {
 "average outside 0–100": int(((parsed[["semester_1_avg","semester_2_avg","annual_avg"]] < 0) | (parsed[["semester_1_avg","semester_2_avg","annual_avg"]] > 100)).any(axis=1).sum()),
 "attendance outside 0–100": int(((parsed.attendance < 0) | (parsed.attendance > 100)).sum()),
 "annual_avg ≠ mean(sem1, sem2) (±1.5)": int(((parsed.annual_avg - (parsed.semester_1_avg + parsed.semester_2_avg) / 2).abs() > 1.5).sum()),
 "passed + failed ≠ registered modules": int((parsed.passed_modules + parsed.failed_modules != parsed.registered_modules).sum()),
 "earned credits ≠ passed × 12": int((parsed.earned_credits != parsed.passed_modules * 12).sum()),
 "exact duplicate student-year rows": int(raw_sy.drop(columns=["raw_id"]).duplicated().sum()),
 "duplicate student-year keys": int(raw_sy.assign(k=raw_sy.student_id.str.strip().str.upper()+"|"+raw_sy.academic_year.str.strip()).k.duplicated().sum()),
 "non-standard academic_year": int((~raw_sy.academic_year.isin(["2024/2025","2025/2026"])).sum()),
 "non-standard programme spelling": int((~raw_sy.programme.isin(["Civil Engineering","Electrical Engineering","Information Technology","Mechanical Engineering","Software Engineering"])).sum()),
 "non-standard level": int((~raw_sy.level.isin(["5","6","7"])).sum()),
 "target not in {PROMOTED, REPEAT, REVIEW}": int((~raw_sy.promotion_decision.isin(["PROMOTED","REPEAT","REVIEW"])).sum()),
}
pre_checks = pd.Series(checks, name="affected_rows"); display(pre_checks.to_frame())
