# %% [markdown]
# ## 3. Data cleaning with an issue register and quarantine (rubric: cleaning, diagnostics, quarantine)
# **Rules we follow** (from the brief):
# 1. The raw tables are **never changed**. Clean data goes to *new* tables (`clean_student_year`, `clean_module_result`).
# 2. **Repair only with defensible source evidence** (e.g. `annual_avg` is the mean of the two semesters in 96 % of rows,
#    so a clearly impossible annual value can be recomputed from the two semesters). Everything repaired is flagged.
# 3. Anything ambiguous or contradictory goes to the **quarantine table** with a reason – never silently fixed.
# 4. A missing / conflicting **target label is never invented**; that row is excluded from supervised learning.

# %%
QUAR = []   # quarantine register
def quarantine(table, raw_id, student_id, reason, detail=""):
    QUAR.append(dict(table=table, raw_id=raw_id, student_id=student_id, reason=reason, detail=str(detail)))

CANON_PROG = {"civil engineering": "Civil Engineering", "electrical engineering": "Electrical Engineering",
              "information technology": "Information Technology", "it": "Information Technology",
              "info tech": "Information Technology", "infomation technology": "Information Technology",
              "mechanical engineering": "Mechanical Engineering", "software engineering": "Software Engineering"}
WORD_LEVEL = {"five": 5, "six": 6, "seven": 7}
LABELS = {"PROMOTED", "REPEAT", "REVIEW"}

def norm_year(s):
    m = re.fullmatch(r"(\d{4})\s*[/-]\s*(\d{2,4})", str(s).strip())
    if not m: return None
    a, b = int(m[1]), int(m[2]); b = b + 2000 if b < 100 else b
    return f"{a}/{b}" if b == a + 1 else None          # '2026/2025' (reversed) -> None -> quarantine

def norm_level(s):
    t = str(s).strip().lower()
    if t in WORD_LEVEL: return WORD_LEVEL[t]
    m = re.search(r"(\d)", t); return int(m[1]) if m and int(m[1]) in (5, 6, 7) else None

def parse_date(x):
    """Accept the date formats found in the data; impossible dates (e.g. 2024-02-30) become NaT."""
    t = str(x).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m-%d-%Y", "%d-%m-%Y"):
        try: return pd.Timestamp(dt.datetime.strptime(t, fmt))
        except ValueError: pass
    return pd.NaT
def year_window(y):   # academic year '2025/2026' -> (2025-09-01, 2026-08-31)
    a = int(y[:4]); return pd.Timestamp(a, 9, 1), pd.Timestamp(a + 1, 8, 31)

# ---------- module table first (we need assessment dates for the timeline check) ----------
mr = raw_mr.copy()
mr["student_id"] = mr.student_id.fillna("").astype(str).str.strip().str.upper()
mr["module_code"] = mr.module_code.fillna("").astype(str).str.strip().str.upper()
mr["academic_year_n"] = mr.academic_year.map(norm_year)
mr["assessment_date_n"] = mr.assessment_date.map(parse_date)
for c in ["cat_score", "exam_score", "final_score", "credits", "attempt_number"]:
    res = [classify_cell(v) if str(v).strip().lower() != "first" else (1.0, "word_number") for v in raw_mr[c]]
    mr[c] = [r[0] for r in res]
    for rid, v, (val, iss) in zip(raw_mr.raw_id, raw_mr[c], res):
        if iss and iss != "thousands_comma": log_issue("module_result_raw", rid, c, v, iss, "parsed" if val == val else "set to NaN (not invented)")
modal_name = raw_mr[raw_mr.module_code.fillna("").str.strip().str.len() > 0].assign(module_code=lambda d: d.module_code.str.strip().str.upper()).groupby("module_code").module_name.agg(lambda s: s.value_counts().index[0])
modal_credit = mr[(mr.credits > 0) & (mr.credits <= 30) & mr.module_code.isin(modal_name.index)].groupby("module_code").credits.agg(lambda s: s.value_counts().index[0])
print("Module master derived from the data:", modal_name.to_dict(), modal_credit.to_dict())

mr_keep = []
valid_students_raw = set(raw_sy.student_id.fillna("").astype(str).str.strip().str.upper())
for i, r in mr.iterrows():
    rid, sid = r.raw_id, r.student_id
    if r.module_code not in modal_name.index: quarantine("module_result_raw", rid, sid, "missing/unknown module code", r.module_code); continue
    if sid not in valid_students_raw: quarantine("module_result_raw", rid, sid, "orphan record (student not in student table)"); continue
    if pd.isna(r.academic_year_n): quarantine("module_result_raw", rid, sid, "invalid academic year", r.academic_year); continue
    if not (r.attempt_number >= 1): quarantine("module_result_raw", rid, sid, "invalid attempt number", raw_mr.attempt_number[i]); continue
    cat, ex, fin, cr = r.cat_score, r.exam_score, r.final_score, r.credits
    cat_ok, ex_ok = (cat == cat and 0 <= cat <= 40), (ex == ex and 0 <= ex <= 60)
    fin_ok = fin == fin and 0 <= fin <= 100
    derived = []
    if cat_ok and ex_ok:
        if not fin_ok or abs(fin - (cat + ex)) > 0.6:
            log_issue("module_result_raw", rid, "final_score", raw_mr.final_score[i], "inconsistent_total", "recomputed = CAT + exam")
            fin = round(cat + ex, 1); derived.append("final_score")
    elif fin_ok and cat_ok and not ex_ok and 0 <= fin - cat <= 60:
        log_issue("module_result_raw", rid, "exam_score", raw_mr.exam_score[i], "out_of_range", "recomputed = final - CAT"); ex = round(fin - cat, 1); derived.append("exam_score")
    elif fin_ok and ex_ok and not cat_ok and 0 <= fin - ex <= 40:
        log_issue("module_result_raw", rid, "cat_score", raw_mr.cat_score[i], "out_of_range", "recomputed = final - exam"); cat = round(fin - ex, 1); derived.append("cat_score")
    else:
        quarantine("module_result_raw", rid, sid, "unrecoverable marks", f"CAT={raw_mr.cat_score[i]} exam={raw_mr.exam_score[i]} final={raw_mr.final_score[i]}"); continue
    if not (cr == cr and 0 < cr <= 30):
        log_issue("module_result_raw", rid, "credits", raw_mr.credits[i], "invalid_credits", "replaced by the module's credit value used by every other record"); cr = modal_credit[r.module_code]; derived.append("credits")
    adate = r.assessment_date_n
    lo, hi = year_window(r.academic_year_n)
    if adate == adate and not (lo <= adate <= hi):
        log_issue("module_result_raw", rid, "assessment_date", raw_mr.assessment_date[i], "implausible_date", "date ignored (NaT); marks kept"); adate = pd.NaT
    elif adate != adate:
        log_issue("module_result_raw", rid, "assessment_date", raw_mr.assessment_date[i], "invalid_date", "date ignored (NaT); marks kept")
    grade_raw = str(raw_mr.module_result[i]).strip().upper()[:1]
    grade = "PASS" if fin >= 50 else "FAIL"
    if grade_raw in ("P", "F") and (grade_raw == "P") != (fin >= 50):
        quarantine("module_result_raw", rid, sid, "stored grade contradicts the marks", f"final={fin} stored={raw_mr.module_result[i]}"); continue
    mr_keep.append(dict(raw_id=rid, student_id=sid, academic_year=r.academic_year_n, module_code=r.module_code, module_name=modal_name[r.module_code],
                        attempt_number=int(r.attempt_number), cat_score=cat, exam_score=ex, final_score=fin, credits=cr, module_result=grade,
                        assessment_date=adate, derived_fields=",".join(derived)))
clean_mr = pd.DataFrame(mr_keep)
before = len(clean_mr)
dups = clean_mr.duplicated(["student_id", "academic_year", "module_code", "attempt_number"], keep="first")
for _, r in clean_mr[dups].iterrows(): quarantine("module_result_raw", r.raw_id, r.student_id, "duplicate module attempt", r.module_code)
clean_mr = clean_mr[~dups].reset_index(drop=True)
print(f"Module rows: raw {len(raw_mr)} → clean {len(clean_mr)} (quarantined {len(raw_mr)-len(clean_mr)})")

# %%
# ---------- student-year table ----------
sy = parsed.copy()
sy["student_id"] = raw_sy.student_id.fillna("").astype(str).str.strip().str.upper().replace({"NONE": "", "NAN": ""}).str.replace(r"^0+(?=\d{2}RP)", "", regex=True)
sy["academic_year_n"] = raw_sy.academic_year.map(norm_year)
sy["programme_n"] = raw_sy.programme.astype(str).str.strip().str.lower().map(CANON_PROG)
sy["level_n"] = raw_sy.level.map(norm_level)
sy["label_n"] = raw_sy.promotion_decision.astype(str).str.strip().str.upper().where(lambda s: s.isin(LABELS))
sy["admission_dt"] = raw_sy.admission_date.map(parse_date)
sy["decision_dt"] = raw_sy.decision_recorded_at.map(parse_date)
last_assess = clean_mr.groupby(["student_id", "academic_year"]).assessment_date.max().rename("last_assessment").reset_index()
sy = sy.merge(last_assess, left_on=["student_id", "academic_year_n"], right_on=["student_id", "academic_year"], how="left", suffixes=("", "_m"))

# exact duplicates (identical in every column except the technical raw_id)
content_cols = [c for c in raw_sy.columns if c != "raw_id"]
exact_dup = raw_sy.duplicated(content_cols, keep="first")
for rid in raw_sy.raw_id[exact_dup]: log_issue("student_year_raw", rid, "*", "", "exact_duplicate", "extra copy removed (first kept)")

IMPUTABLE = ["semester_1_avg", "semester_2_avg", "annual_avg", "attendance", "reassessment_modules", "previous_repeats"]
keep = []
for i, r in sy.iterrows():
    rid, sid = r.raw_id, r.student_id
    if exact_dup[i]: continue
    if not re.fullmatch(r"\d{2}RP\d{5}", sid): quarantine("student_year_raw", rid, sid, "missing/invalid student identifier"); continue
    if pd.isna(r.academic_year_n): quarantine("student_year_raw", rid, sid, "invalid academic year", raw_sy.academic_year[i]); continue
    if pd.isna(r.programme_n): quarantine("student_year_raw", rid, sid, "unknown programme", raw_sy.programme[i]); continue
    if pd.isna(r.level_n): quarantine("student_year_raw", rid, sid, "invalid level", raw_sy.level[i]); continue
    if pd.isna(r.label_n):
        quarantine("student_year_raw", rid, sid, "missing or ambiguous target label (never invented)", raw_sy.promotion_decision[i]); continue
    if r.admission_dt != r.admission_dt:
        log_issue("student_year_raw", rid, "admission_date", raw_sy.admission_date[i], "invalid_date", "date ignored (not a model input)")
    elif r.admission_dt > year_window(r.academic_year_n)[1]:
        quarantine("student_year_raw", rid, sid, "admission date after the end of the academic year (future date)", raw_sy.admission_date[i]); continue
    if r.last_assessment == r.last_assessment and r.decision_dt == r.decision_dt and r.decision_dt < r.last_assessment:
        quarantine("student_year_raw", rid, sid, "decision recorded before final assessments (timeline contradiction)", f"{r.decision_dt.date()} < {r.last_assessment.date()}"); continue
    v = {c: r[c] for c in NUM_COLS}
    derived = []
    # structural counts must be present, non-negative
    if any(v[c] != v[c] or v[c] < 0 for c in ["registered_modules","passed_modules","failed_modules","earned_credits","core_modules_failed"]):
        quarantine("student_year_raw", rid, sid, "missing or negative module/credit count", {c: raw_sy[c][i] for c in ["registered_modules","passed_modules","failed_modules","earned_credits","core_modules_failed"]}); continue
    if v["registered_credits"] != v["registered_credits"] and v["registered_modules"] > 0:
        v["registered_credits"] = v["registered_modules"] * 12; derived.append("registered_credits")
    if (v["registered_modules"] <= 0 or v["passed_modules"] + v["failed_modules"] != v["registered_modules"]
            or v["earned_credits"] > v["registered_credits"] or v["earned_credits"] != v["passed_modules"] * 12
            or v["core_modules_failed"] > v["failed_modules"]):
        quarantine("student_year_raw", rid, sid, "contradictory module/credit totals (not forced to PROMOTED)",
                   {c: raw_sy[c][i] for c in ["registered_modules","passed_modules","failed_modules","registered_credits","earned_credits"]}); continue
    # invalid ranges -> NaN (we do not know the true value)
    for c in ["semester_1_avg", "semester_2_avg", "annual_avg", "attendance"]:
        if v[c] == v[c] and not (0 <= v[c] <= 100):
            log_issue("student_year_raw", rid, c, raw_sy[c][i], "out_of_range", "set to NaN"); v[c] = np.nan
    for c in ["reassessment_modules", "previous_repeats"]:
        if v[c] == v[c] and v[c] < 0: log_issue("student_year_raw", rid, c, raw_sy[c][i], "out_of_range", "set to NaN"); v[c] = np.nan
    s1, s2, an = v["semester_1_avg"], v["semester_2_avg"], v["annual_avg"]
    # evidence-based repairs: annual = mean(sem1, sem2)  (holds for ~96% of the rows)
    if s1 == s1 and s2 == s2:
        exp = round((s1 + s2) / 2, 1)
        if an != an or abs(an - exp) > 1.5:
            log_issue("student_year_raw", rid, "annual_avg", raw_sy.annual_avg[i], "inconsistent_with_semesters", f"recomputed as mean(sem1, sem2) = {exp}"); v["annual_avg"] = exp; derived.append("annual_avg")
    elif an == an and (s1 == s1) != (s2 == s2):
        other = s1 if s1 == s1 else s2; missing = "semester_2_avg" if s1 == s1 else "semester_1_avg"
        cand = round(2 * an - other, 1)
        if 0 <= cand <= 100:
            log_issue("student_year_raw", rid, missing, raw_sy[missing][i], "recoverable_from_annual", f"recomputed = 2×annual − other semester = {cand}"); v[missing] = cand; derived.append(missing)
    n_missing = sum(v[c] != v[c] for c in IMPUTABLE)
    if n_missing > 2:
        quarantine("student_year_raw", rid, sid, "too many missing academic fields to impute safely", [c for c in IMPUTABLE if v[c] != v[c]]); continue
    keep.append({**dict(raw_id=rid, student_id=sid, academic_year=r.academic_year_n, programme=r.programme_n, level=r.level_n), **v,
                 "promotion_decision": r.label_n, "derived_fields": ",".join(derived),
                 "missing_fields_before_imputation": ",".join(c for c in IMPUTABLE if v[c] != v[c])})
clean_sy = pd.DataFrame(keep)
# after cleaning: the same student-year must not appear twice
key = clean_sy.student_id + "|" + clean_sy.academic_year
same_content = clean_sy.duplicated([c for c in clean_sy.columns if c not in ("raw_id",)], keep="first")
for _, r in clean_sy[same_content].iterrows(): log_issue("student_year_raw", r.raw_id, "*", "", "logical_duplicate", "identical student-year removed")
clean_sy = clean_sy[~same_content]
key = clean_sy.student_id + "|" + clean_sy.academic_year
conflict = key.duplicated(keep=False)
for _, r in clean_sy[conflict].iterrows(): quarantine("student_year_raw", r.raw_id, r.student_id, "same student-year with different data/labels (ambiguous)", r.promotion_decision)
clean_sy = clean_sy[~conflict].reset_index(drop=True)
for c in ["level", "registered_modules", "passed_modules", "failed_modules", "registered_credits", "earned_credits", "core_modules_failed"]:
    clean_sy[c] = clean_sy[c].astype(int)
print(f"Student-year rows: raw {len(raw_sy)} → clean {len(clean_sy)}  | quarantined {sum(q['table']=='student_year_raw' for q in QUAR)}  | exact duplicates removed {int(exact_dup.sum())}")
issue_register = pd.DataFrame(ISSUES); quarantine_df = pd.DataFrame(QUAR)
display(issue_register.groupby(["table", "issue_type"]).size().rename("count").reset_index())
display(quarantine_df.groupby(["table", "reason"]).size().rename("rows").reset_index())

# %% [markdown]
# ### 3.1 Quarantine list (rows we refused to repair or use)

# %%
display(quarantine_df[quarantine_df.table == "student_year_raw"].drop(columns="table").head(40))

# %% [markdown]
# ### 3.2 Before / after quality counts
# The same audit function is run on the parsed raw data (before) and on the clean table (after).

# %%
def audit(df, raw=True):
    out = {}
    avg = df[["semester_1_avg", "semester_2_avg", "annual_avg"]]
    out["averages outside 0–100"] = int(((avg < 0) | (avg > 100)).any(axis=1).sum())
    out["attendance outside 0–100"] = int(((df.attendance < 0) | (df.attendance > 100)).sum())
    out["annual ≠ mean of semesters"] = int(((df.annual_avg - (df.semester_1_avg + df.semester_2_avg) / 2).abs() > 1.5).sum())
    out["passed+failed ≠ registered"] = int((df.passed_modules + df.failed_modules != df.registered_modules).sum())
    out["earned credits inconsistent"] = int((df.earned_credits != df.passed_modules * 12).sum())
    ids = (df.student_id.astype(str).str.strip().str.upper() + "|" + (df.academic_year.astype(str).str.strip()))
    out["duplicate student-year keys"] = int(ids.duplicated().sum())
    out["non-standard academic_year"] = int((~df.academic_year.isin(["2024/2025", "2025/2026"])).sum())
    out["non-standard programme"] = int((~df.programme.isin(CANON_PROG.values())).sum())
    out["invalid level"] = int((~pd.to_numeric(df.level, errors="coerce").isin([5, 6, 7])).sum())
    out["target not in {PROMOTED, REPEAT, REVIEW}"] = int((~df.promotion_decision.isin(LABELS)).sum())
    out["NaN cells in model inputs"] = int(df[NUM_COLS].isna().sum().sum())
    out["rows"] = len(df)
    return out
before_df = parsed.assign(student_id=raw_sy.student_id, academic_year=raw_sy.academic_year, programme=raw_sy.programme, level=raw_sy.level, promotion_decision=raw_sy.promotion_decision)
qa = pd.DataFrame({"before (raw, parsed)": audit(before_df), "after (clean table)": audit(clean_sy)})
display(qa)
fig, ax = plt.subplots(figsize=(10, 4.6)); q2 = qa.drop(index="rows")
y = np.arange(len(q2)); ax.barh(y + .2, q2.iloc[:, 0], .4, color=RED, label="before"); ax.barh(y - .2, q2.iloc[:, 1], .4, color=TEAL, label="after")
ax.set_yticks(y); ax.set_yticklabels(q2.index); ax.invert_yaxis(); ax.legend(); ax.set_title("Data quality: issues before vs after cleaning")
savefig("02_quality_before_after")
print("Note: the remaining NaN cells are NOT silently filled – they are imputed later, INSIDE the training folds only, and exported with flags.")

# %% [markdown]
# ### 3.3 Persist the clean outputs to MySQL (raw tables are untouched)

# %%
clean_out = clean_sy.copy()
clean_out["cleaned_at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
clean_out.to_sql("clean_student_year", engine, if_exists="replace", index=False)
clean_mr.assign(assessment_date=clean_mr.assessment_date.dt.strftime("%Y-%m-%d")).to_sql("clean_module_result", engine, if_exists="replace", index=False)
quarantine_df.to_sql("quarantine_records", engine, if_exists="replace", index=False)
issue_register.to_sql("issue_register", engine, if_exists="replace", index=False)
qa.reset_index().rename(columns={"index": "metric"}).to_sql("data_quality_before_after", engine, if_exists="replace", index=False)
with engine.connect() as con:
    for t in ["student_year_raw", "module_result_raw", "clean_student_year", "clean_module_result", "quarantine_records", "issue_register"]:
        print(f"{t:22s}", con.execute(text(f"SELECT COUNT(*) FROM `{t}`")).scalar())
