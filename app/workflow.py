"""Business rules of the promotion workflow. Every rule is enforced HERE (backend), never only in HTML/JavaScript.

Lecturer: DRAFT -> SUBMITTED (read-only)  |  HoD: SUBMITTED -> FORWARDED (or return with a reason -> DRAFT again)
Registrar/Admin: run model only on FORWARDED + complete records  |  Registrar: PREDICTED -> CONFIRMED
Administrator: CONFIRMED -> APPROVED + published (can never bypass the Registrar)
"""
import hashlib, json, re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from flask import current_app
from app import db
from ml.features import KNOWN_PROGRAMMES

CLASSES = ("PROMOTED", "REPEAT", "REVIEW")


class WorkflowError(Exception):
    """A business-rule violation with a message that is safe to show to the user."""


class WorkflowForbidden(Exception):
    """The user is not allowed to touch this record (ownership / department / role)."""


def now():
    return datetime.now().replace(microsecond=0)


def num(v, lo, hi, label, required=False):
    s = ("" if v is None else str(v)).strip()
    if s == "":
        if required: raise WorkflowError(f"{label} is required")
        return None
    try:
        d = Decimal(s.replace(",", "."))
    except InvalidOperation:
        raise WorkflowError(f"{label} must be a number")
    if not d.is_finite() or d < Decimal(lo) or d > Decimal(hi):
        raise WorkflowError(f"{label} must be between {lo} and {hi}")
    return d.quantize(Decimal("0.01"))


def text(v, label, minlen=1, maxlen=500):
    s = (v or "").strip()
    if len(s) < minlen: raise WorkflowError(f"{label} is required" if minlen <= 1 else f"{label} must be at least {minlen} characters")
    if len(s) > maxlen: raise WorkflowError(f"{label} is too long (max {maxlen})")
    return s


# --------------------------------------------------------------------------------------------- invalidation
def invalidate_predictions(student_id, reason, user_id):
    """Marks / registrations / summaries changed -> earlier unapproved recommendations are STALE and must be re-run and re-reviewed."""
    rows = db.query("SELECT id FROM predictions WHERE student_id=%s AND status IN ('PREDICTED','CONFIRMED','RETURNED')", (student_id,))
    for r in rows:
        db.execute("UPDATE predictions SET status='STALE', stale_reason=%s, stale_at=%s WHERE id=%s", (reason[:200], now(), r["id"]))
        db.execute("INSERT INTO reviews (prediction_id, reviewer_id, action, note) VALUES (%s,%s,'STALE',%s)", (r["id"], user_id, reason[:500]))
    return len(rows)


# --------------------------------------------------------------------------------------------- modules (HoD only)
def create_module(user, f):
    if user["role"] != "HOD": raise WorkflowForbidden("only the HoD creates modules")
    code = text(f.get("code"), "Module code", maxlen=20).upper()
    if not re.fullmatch(r"[A-Z0-9\-]{3,20}", code): raise WorkflowError("Module code may contain letters, digits and '-' only")
    title = text(f.get("title"), "Module title", 3, 120)
    try:
        credits, level = int(f.get("credits", "")), int(f.get("level", ""))
    except ValueError:
        raise WorkflowError("Credits and level must be whole numbers")
    if not 1 <= credits <= 30: raise WorkflowError("Credits must be between 1 and 30")
    if level not in (5, 6, 7): raise WorkflowError("Level must be 5, 6 or 7")
    year = (f.get("academic_year") or "").strip()
    m = re.fullmatch(r"(\d{4})/(\d{4})", year)
    if not m or int(m[2]) != int(m[1]) + 1: raise WorkflowError("Academic year must look like 2025/2026")
    lec = db.query("SELECT id, department FROM users WHERE id=%s AND role='LECTURER' AND is_active=1", (f.get("lecturer_id"),), one=True)
    if not lec or lec["department"] != user["department"]:
        raise WorkflowError("Choose an active lecturer from your own department")
    if db.query("SELECT id FROM modules WHERE code=%s AND academic_year=%s AND department=%s", (code, year, user["department"]), one=True):
        raise WorkflowError(f"Module {code} already exists for {year}")
    with db.transaction():
        mid = db.execute("INSERT INTO modules (code,title,credits,level,academic_year,department,is_core,is_compulsory,lecturer_id,created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                         (code, title, credits, level, year, user["department"], 1 if f.get("is_core") else 0, 1 if f.get("is_compulsory", "on") else 0, lec["id"], user["id"]))
    return mid


def update_module(user, module_id, f):
    """HoD edits title / credits / core / compulsory of a module in their own department."""
    mod = db.query("SELECT * FROM modules WHERE id=%s", (module_id,), one=True)
    if not mod or mod["department"] != user["department"]: raise WorkflowForbidden("module is outside your department")
    title = text(f.get("title"), "Module title", 3, 120)
    try: credits = int(f.get("credits", ""))
    except ValueError: raise WorkflowError("Credits must be a whole number")
    if not 1 <= credits <= 30: raise WorkflowError("Credits must be between 1 and 30")
    core, comp = 1 if f.get("is_core") else 0, 1 if f.get("is_compulsory") else 0
    has_marks = db.query("SELECT COUNT(*) n FROM results r JOIN enrollments e ON e.id=r.enrollment_id WHERE e.module_id=%s", (module_id,), one=True)["n"]
    if credits != mod["credits"] and has_marks: raise WorkflowError("Credits cannot be changed after marks were entered for this module")
    with db.transaction():
        db.execute("UPDATE modules SET title=%s, credits=%s, is_core=%s, is_compulsory=%s WHERE id=%s", (title, credits, core, comp, module_id))
        if (credits, core, comp) != (mod["credits"], mod["is_core"], mod["is_compulsory"]):
            for st in db.query("SELECT student_id FROM enrollments WHERE module_id=%s", (module_id,)):
                invalidate_predictions(st["student_id"], "Module definition changed", user["id"])


def reassign_lecturer(user, module_id, lecturer_id):
    mod = db.query("SELECT * FROM modules WHERE id=%s", (module_id,), one=True)
    if not mod or mod["department"] != user["department"]: raise WorkflowForbidden("module is outside your department")
    lec = db.query("SELECT id FROM users WHERE id=%s AND role='LECTURER' AND is_active=1 AND department=%s", (lecturer_id, user["department"]), one=True)
    if not lec: raise WorkflowError("Choose an active lecturer from your own department")
    pending = db.query("SELECT COUNT(*) n FROM results r JOIN enrollments e ON e.id=r.enrollment_id WHERE e.module_id=%s AND r.status='SUBMITTED'", (module_id,), one=True)["n"]
    if pending: raise WorkflowError("Cannot change the lecturer while submitted marks wait for HoD review")
    with db.transaction():
        db.execute("UPDATE modules SET lecturer_id=%s WHERE id=%s", (lec["id"], module_id))


# --------------------------------------------------------------------------------------------- students / registration / summaries
def create_student(user, f, hash_fn, password_check):
    code = text(f.get("student_code"), "Student code", maxlen=20).upper()
    if not re.fullmatch(r"\d{2}RP\d{5}", code): raise WorkflowError("Student code must look like 26RP00765")
    name = text(f.get("full_name"), "Full name", 3, 100)
    email = text(f.get("email"), "Email", 5, 120).lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email): raise WorkflowError("Email address is not valid")
    prog = (f.get("programme") or "").strip()
    if prog not in KNOWN_PROGRAMMES: raise WorkflowError("Choose a programme from the list")
    try: level = int(f.get("level", ""))
    except ValueError: raise WorkflowError("Level must be 5, 6 or 7")
    if level not in (5, 6, 7): raise WorkflowError("Level must be 5, 6 or 7")
    year = (f.get("academic_year") or current_app.config["DEFAULT_YEAR"]).strip()
    if not re.fullmatch(r"\d{4}/\d{4}", year): raise WorkflowError("Academic year must look like 2025/2026")
    adm = (f.get("admission_date") or "").strip() or None
    if adm:
        try: datetime.strptime(adm, "%Y-%m-%d")
        except ValueError: raise WorkflowError("Admission date must be YYYY-MM-DD")
    pw = f.get("password") or ""
    probs = password_check(pw)
    if probs: raise WorkflowError("Temporary password needs " + ", ".join(probs))
    if db.query("SELECT id FROM students WHERE student_code=%s", (code,), one=True): raise WorkflowError("A student with this code already exists")
    if db.query("SELECT id FROM users WHERE username=%s OR email=%s", (code.lower(), email), one=True): raise WorkflowError("Username or email already in use")
    with db.transaction():
        uid = db.execute("INSERT INTO users (username,full_name,email,role,department,password_hash,must_change_password,created_by) VALUES (%s,%s,%s,'STUDENT',NULL,%s,1,%s)",
                         (code.lower(), name, email, hash_fn(pw), user["id"]))
        sid = db.execute("INSERT INTO students (student_code,user_id,programme,level,academic_year,admission_date,created_by) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                         (code, uid, prog, level, year, adm, user["id"]))
    return sid, code


def eligible_modules(student):
    return db.query("""SELECT m.*, u.full_name lecturer_name,
                       EXISTS(SELECT 1 FROM enrollments e WHERE e.module_id=m.id AND e.student_id=%s) registered
                       FROM modules m JOIN users u ON u.id=m.lecturer_id
                       WHERE m.department=%s AND m.level=%s AND m.academic_year=%s ORDER BY m.is_compulsory DESC, m.code""",
                    (student["id"], student["programme"], student["level"], student["academic_year"]))


def register_module(student, module_id, actor_id):
    mod = db.query("SELECT * FROM modules WHERE id=%s", (module_id,), one=True)
    if not mod or (mod["department"], mod["level"], mod["academic_year"]) != (student["programme"], student["level"], student["academic_year"]):
        raise WorkflowError("This module is not open for your programme, level and academic year")
    if db.query("SELECT id FROM enrollments WHERE student_id=%s AND module_id=%s", (student["id"], module_id), one=True):
        raise WorkflowError("You are already registered for this module")
    if db.query("SELECT id FROM predictions WHERE student_id=%s AND published=1", (student["id"],), one=True):
        raise WorkflowError("Registration is closed: a promotion decision has already been published")
    with db.transaction():
        eid = db.execute("INSERT INTO enrollments (student_id,module_id) VALUES (%s,%s)", (student["id"], module_id))
        invalidate_predictions(student["id"], "New module registration", actor_id)
    return eid


def save_summary(user, student_id, f):
    st = db.query("SELECT * FROM students WHERE id=%s", (student_id,), one=True)
    if not st: raise WorkflowError("Student not found")
    s1 = num(f.get("semester_1_avg"), 0, 100, "Semester 1 average")
    s2 = num(f.get("semester_2_avg"), 0, 100, "Semester 2 average")
    att = num(f.get("attendance"), 0, 100, "Attendance (%)")
    re_m = num(f.get("reassessment_modules"), 0, 50, "Reassessment modules")
    rep = num(f.get("previous_repeats"), 0, 10, "Previous repeats")
    for lab, v in (("Reassessment modules", re_m), ("Previous repeats", rep)):
        if v is not None and v != v.to_integral_value(): raise WorkflowError(f"{lab} must be a whole number")
    with db.transaction():
        db.execute("""INSERT INTO semester_summaries (student_id,academic_year,semester_1_avg,semester_2_avg,attendance,reassessment_modules,previous_repeats,updated_by,updated_at)
                      VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE semester_1_avg=VALUES(semester_1_avg), semester_2_avg=VALUES(semester_2_avg),
                      attendance=VALUES(attendance), reassessment_modules=VALUES(reassessment_modules), previous_repeats=VALUES(previous_repeats),
                      updated_by=VALUES(updated_by), updated_at=VALUES(updated_at)""",
                   (student_id, st["academic_year"], s1, s2, att, re_m, rep, user["id"], now()))
        invalidate_predictions(student_id, "Semester summary changed", user["id"])


# --------------------------------------------------------------------------------------------- marks (Lecturer)
def _own_module(user, module_id):
    mod = db.query("SELECT * FROM modules WHERE id=%s", (module_id,), one=True)
    if not mod or mod["lecturer_id"] != user["id"]:
        raise WorkflowForbidden("module is not assigned to this lecturer")
    return mod


def roster(module_id):
    return db.query("""SELECT e.id enrollment_id, s.id student_id, s.student_code, u.full_name, r.id result_id, r.cat, r.sa, r.final_score,
                       COALESCE(r.status,'DRAFT') status, r.return_reason
                       FROM enrollments e JOIN students s ON s.id=e.student_id JOIN users u ON u.id=s.user_id
                       LEFT JOIN results r ON r.enrollment_id=e.id WHERE e.module_id=%s ORDER BY s.student_code""", (module_id,))


def save_marks(user, module_id, entries):
    """entries: list of {enrollment_id, cat, sa}. All-or-nothing: if one row is invalid nothing is saved."""
    _own_module(user, module_id)
    errors, clean = [], []
    for ent in entries:
        row = db.query("""SELECT e.id eid, s.student_code, s.id student_id, r.id rid, r.cat, r.sa, r.status FROM enrollments e JOIN students s ON s.id=e.student_id
                          LEFT JOIN results r ON r.enrollment_id=e.id WHERE e.id=%s AND e.module_id=%s""", (ent.get("enrollment_id"), module_id), one=True)
        if not row: raise WorkflowForbidden("student is not registered in this module")
        label = row["student_code"]
        if row["status"] in ("SUBMITTED", "FORWARDED"):
            if ent.get("cat") not in (None, "") or ent.get("sa") not in (None, ""): errors.append(f"{label}: marks are read-only (already {row['status'].lower()}); the HoD must return them first")
            continue
        try:
            cat = num(ent.get("cat"), 0, 40, f"{label} CAT"); sa = num(ent.get("sa"), 0, 60, f"{label} SA")
        except WorkflowError as e:
            errors.append(str(e)); continue
        clean.append((row, cat, sa))
    if errors: raise WorkflowError(" • ".join(errors))
    saved = 0
    with db.transaction():
        for row, cat, sa in clean:
            final = (cat + sa) if (cat is not None and sa is not None) else None
            if row["rid"]:
                db.execute("UPDATE results SET cat=%s, sa=%s, final_score=%s, return_reason=NULL, updated_by=%s, updated_at=%s WHERE id=%s", (cat, sa, final, user["id"], now(), row["rid"])); rid = row["rid"]
            else:
                rid = db.execute("INSERT INTO results (enrollment_id,cat,sa,final_score,status,updated_by,updated_at) VALUES (%s,%s,%s,%s,'DRAFT',%s,%s)", (row["eid"], cat, sa, final, user["id"], now()))
            db.execute("INSERT INTO result_history (result_id,changed_by,change_type,old_cat,new_cat,old_sa,new_sa,old_status,new_status) VALUES (%s,%s,'SAVE_DRAFT',%s,%s,%s,%s,%s,'DRAFT')",
                       (rid, user["id"], row["cat"], cat, row["sa"], sa, row["status"] or "DRAFT"))
            saved += 1
    return saved


def submit_marks(user, module_id):
    _own_module(user, module_id)
    drafts = db.query("""SELECT r.id, r.cat, r.sa, s.student_code FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN students s ON s.id=e.student_id
                         WHERE e.module_id=%s AND r.status='DRAFT'""", (module_id,))
    ready = [d for d in drafts if d["cat"] is not None and d["sa"] is not None]
    skipped = [d["student_code"] for d in drafts if d["cat"] is None or d["sa"] is None]
    missing_rows = db.query("SELECT s.student_code FROM enrollments e JOIN students s ON s.id=e.student_id LEFT JOIN results r ON r.enrollment_id=e.id WHERE e.module_id=%s AND r.id IS NULL", (module_id,))
    skipped += [m["student_code"] for m in missing_rows]
    if not ready: raise WorkflowError("Nothing to submit: enter complete CAT and SA marks (and save them) first")
    with db.transaction():
        for d in ready:
            db.execute("UPDATE results SET status='SUBMITTED', submitted_by=%s, submitted_at=%s WHERE id=%s AND status='DRAFT'", (user["id"], now(), d["id"]))
            db.execute("INSERT INTO result_history (result_id,changed_by,change_type,old_status,new_status) VALUES (%s,%s,'SUBMIT','DRAFT','SUBMITTED')", (d["id"], user["id"]))
    return len(ready), skipped


# --------------------------------------------------------------------------------------------- HoD review
def _hod_results(user, ids):
    ids = [int(i) for i in ids if str(i).isdigit()]
    if not ids: raise WorkflowError("Select at least one result")
    fmt = ",".join(["%s"] * len(ids))
    rows = db.query(f"""SELECT r.*, m.department, m.code module_code, e.student_id FROM results r JOIN enrollments e ON e.id=r.enrollment_id
                        JOIN modules m ON m.id=e.module_id WHERE r.id IN ({fmt}) FOR UPDATE""", tuple(ids))
    if len(rows) != len(set(ids)): raise WorkflowError("Some selected results do not exist")
    if any(r["department"] != user["department"] for r in rows): raise WorkflowForbidden("result is outside your department")
    return rows


def forward_results(user, ids, verified=False, evidence=None):
    if not verified:
        raise WorkflowError("Tick the confirmation that you verified these marks against the official mark sheets before forwarding")
    evidence = (evidence or "").strip()[:300]
    with db.transaction():
        rows = _hod_results(user, ids)
        bad = [r for r in rows if r["status"] != "SUBMITTED"]
        if bad:
            raise WorkflowError("Only SUBMITTED marks can be forwarded (" + ", ".join(f"{b['module_code']}#{b['id']}: {b['status']}" for b in bad[:5]) + ")")
        for r in rows:
            if r["cat"] is None or r["sa"] is None or r["final_score"] is None or abs(r["cat"] + r["sa"] - r["final_score"]) > Decimal("0.01"):
                raise WorkflowError("A selected result is incomplete or its final score is inconsistent with CAT + SA – return it to the lecturer")
        for r in rows:
            db.execute("UPDATE results SET status='FORWARDED', forwarded_by=%s, forwarded_at=%s, return_reason=NULL WHERE id=%s", (user["id"], now(), r["id"]))
            db.execute("INSERT INTO result_history (result_id,changed_by,change_type,old_status,new_status,note) VALUES (%s,%s,'FORWARD','SUBMITTED','FORWARDED',%s)", (r["id"], user["id"], "Verified against official mark sheets; forwarded to Registrar and Administrator" + (f" – evidence: {evidence}" if evidence else "")))
    return len(rows)


def return_results(user, ids, reason):
    reason = text(reason, "A reason for the correction", 5, 500)
    with db.transaction():
        rows = _hod_results(user, ids)
        for r in rows:
            if r["status"] == "DRAFT": raise WorkflowError("A selected result is already a draft with the lecturer")
            if db.query("SELECT id FROM predictions WHERE student_id=%s AND published=1", (r["student_id"],), one=True):
                raise WorkflowError("A decision is already published for one of these students; marks cannot be reopened here")
        students = set()
        for r in rows:
            db.execute("UPDATE results SET status='DRAFT', return_reason=%s, forwarded_by=NULL, forwarded_at=NULL, submitted_by=NULL, submitted_at=NULL WHERE id=%s", (reason, r["id"]))
            db.execute("INSERT INTO result_history (result_id,changed_by,change_type,old_status,new_status,note) VALUES (%s,%s,'RETURN',%s,'DRAFT',%s)", (r["id"], user["id"], r["status"], reason))
            students.add(r["student_id"])
        for sid in students:
            invalidate_predictions(sid, "Marks were returned to the lecturer for correction", user["id"])
    return len(rows)


# --------------------------------------------------------------------------------------------- readiness (data completeness gate)
def student_readiness(student_id):
    """Decides whether the model may be run. NEVER fills in a missing official value."""
    st = db.query("SELECT s.*, u.full_name FROM students s JOIN users u ON u.id=s.user_id WHERE s.id=%s", (student_id,), one=True)
    out = {"student": st, "ok": False, "reasons": [], "modules": [], "record": None, "snapshot": None, "hash": None}
    if not st:
        out["reasons"].append("Student not found"); return out
    reasons, year = out["reasons"], st["academic_year"]
    sm = db.query("SELECT * FROM semester_summaries WHERE student_id=%s AND academic_year=%s", (student_id, year), one=True) or {}
    for key, label in (("semester_1_avg", "Semester 1 average"), ("semester_2_avg", "Semester 2 average"), ("attendance", "Attendance"),
                       ("reassessment_modules", "Reassessment modules count"), ("previous_repeats", "Previous repeats count")):
        if sm.get(key) is None: reasons.append(f"{label} is missing – the Registrar must record it (the model will not guess it)")
    mods = db.query("""SELECT m.id, m.code, m.title, m.credits, m.is_core, m.is_compulsory, e.id enrollment_id, r.id result_id, r.cat, r.sa, r.final_score, r.status
                       FROM enrollments e JOIN modules m ON m.id=e.module_id LEFT JOIN results r ON r.enrollment_id=e.id
                       WHERE e.student_id=%s AND m.academic_year=%s ORDER BY m.code""", (student_id, year))
    out["modules"] = mods
    compulsory = db.query("SELECT id, code FROM modules WHERE department=%s AND level=%s AND academic_year=%s AND is_compulsory=1", (st["programme"], st["level"], year))
    have = {m["id"] for m in mods}
    missing = [c["code"] for c in compulsory if c["id"] not in have]
    out["compulsory_total"], out["compulsory_registered"] = len(compulsory), len(compulsory) - len(missing)
    if not compulsory: reasons.append("No approved compulsory curriculum exists for this programme/level/year")
    if missing: reasons.append(f"Not registered for {len(missing)} compulsory module(s): {', '.join(missing)}")
    if not mods: reasons.append("The student has no module registrations")
    for m in mods:
        if m["status"] is None: reasons.append(f"{m['code']}: no marks entered")
        elif m["status"] != "FORWARDED": reasons.append(f"{m['code']}: marks are {m['status']} – they must be HoD-forwarded first")
        else:
            if m["cat"] is None or m["sa"] is None or m["final_score"] is None: reasons.append(f"{m['code']}: CAT, SA or final score missing")
            elif not (0 <= m["cat"] <= 40 and 0 <= m["sa"] <= 60) or abs(m["cat"] + m["sa"] - m["final_score"]) > Decimal("0.01"):
                reasons.append(f"{m['code']}: CAT/SA out of range or final score inconsistent with CAT + SA")
        if not m["credits"] or m["credits"] <= 0: reasons.append(f"{m['code']}: credits are missing or invalid")
    if reasons: return out
    pm = float(current_app.config["PASS_MARK"])
    passed = [m for m in mods if float(m["final_score"]) >= pm]; failed = [m for m in mods if float(m["final_score"]) < pm]
    s1, s2 = float(sm["semester_1_avg"]), float(sm["semester_2_avg"])
    rec = {"programme": st["programme"], "level": st["level"], "semester_1_avg": s1, "semester_2_avg": s2, "annual_avg": round((s1 + s2) / 2, 1),
           "registered_modules": len(mods), "passed_modules": len(passed), "failed_modules": len(failed),
           "registered_credits": sum(m["credits"] for m in mods), "earned_credits": sum(m["credits"] for m in passed),
           "attendance": float(sm["attendance"]), "core_modules_failed": sum(1 for m in failed if m["is_core"]),
           "reassessment_modules": int(sm["reassessment_modules"]), "previous_repeats": int(sm["previous_repeats"])}
    snap = {"student_code": st["student_code"], "academic_year": year, "record": rec,
            "marks": [{"module": m["code"], "cat": float(m["cat"]), "sa": float(m["sa"]), "final": float(m["final_score"]), "credits": m["credits"], "core": bool(m["is_core"])} for m in mods]}
    out.update(ok=True, record=rec, snapshot=snap, hash=hashlib.sha256(json.dumps(snap, sort_keys=True).encode()).hexdigest())
    return out


# --------------------------------------------------------------------------------------------- predictions & governance
def run_prediction(user, student_id, svc):
    if user["role"] not in ("REGISTRAR", "ADMIN"): raise WorkflowForbidden("only the Registrar or Administrator runs predictions")
    if not svc.ready: raise WorkflowError("Prediction service unavailable: " + (svc.error or "model not loaded"))
    rd = student_readiness(student_id)
    if not rd["ok"]: raise WorkflowError("Prediction blocked – " + " • ".join(rd["reasons"]))
    if db.query("SELECT id FROM predictions WHERE student_id=%s AND published=1", (student_id,), one=True):
        raise WorkflowError("A promotion decision is already published for this student")
    res = svc.predict_records([rd["record"]])[0]
    if res["status"] == "NOT_SCORED": raise WorkflowError("Prediction blocked – " + res["reason"])
    with db.transaction():
        db.execute("UPDATE predictions SET status='STALE', stale_reason='Superseded by a new run', stale_at=%s WHERE student_id=%s AND status IN ('PREDICTED','CONFIRMED')", (now(), student_id))
        pid = db.execute("""INSERT INTO predictions (student_id,academic_year,status,input_snapshot,input_hash,features,model_version,predicted_label,scores,run_by,run_at)
                            VALUES (%s,%s,'PREDICTED',%s,%s,%s,%s,%s,%s,%s,%s)""",
                         (student_id, rd["student"]["academic_year"], json.dumps(rd["snapshot"]), rd["hash"], json.dumps(res["engineered"]), svc.version,
                          res["predicted_label"], json.dumps(res["scores"]), user["id"], now()))
        db.execute("INSERT INTO reviews (prediction_id,reviewer_id,action,note) VALUES (%s,%s,'RUN',%s)", (pid, user["id"], "; ".join(res["warnings"]) or None))
    return pid, res


def run_batch(user, student_ids, svc):
    out = []
    for sid in student_ids:
        st = db.query("SELECT s.student_code, u.full_name FROM students s JOIN users u ON u.id=s.user_id WHERE s.id=%s", (sid,), one=True)
        if not st: continue
        try:
            pid, res = run_prediction(user, sid, svc)
            out.append({"student_id": sid, "code": st["student_code"], "name": st["full_name"], "ok": True, "prediction_id": pid, "label": res["predicted_label"], "message": "; ".join(res["warnings"]) or "OK"})
        except WorkflowError as e:
            out.append({"student_id": sid, "code": st["student_code"], "name": st["full_name"], "ok": False, "message": str(e)})
    return out


def _lock_prediction(pid):
    p = db.query("SELECT * FROM predictions WHERE id=%s FOR UPDATE", (pid,), one=True)
    if not p: raise WorkflowError("Prediction not found")
    return p


def _still_valid(p):
    rd = student_readiness(p["student_id"])
    if not rd["ok"] or rd["hash"] != p["input_hash"]:
        db.execute("UPDATE predictions SET status='STALE', stale_reason='Underlying data changed since the prediction was made', stale_at=%s WHERE id=%s", (now(), p["id"]))
        db.execute("INSERT INTO reviews (prediction_id,reviewer_id,action,note) VALUES (%s,%s,'STALE','Detected at review time')", (p["id"], p["run_by"]))
        return False
    return True


def confirm_prediction(user, pid, note):
    if user["role"] != "REGISTRAR": raise WorkflowForbidden("only the Registrar confirms predictions")
    note = text(note, "Verification evidence", 5, 500)
    with db.transaction():
        p = _lock_prediction(pid)
        if p["status"] != "PREDICTED": raise WorkflowError(f"This prediction is {p['status']} and cannot be confirmed")
        if not _still_valid(p):
            db.commit(); raise WorkflowError("The marks or registrations changed after this prediction – it is now STALE. Run it again.")
        db.execute("UPDATE predictions SET status='CONFIRMED', confirmed_by=%s, confirmed_at=%s, confirm_note=%s WHERE id=%s", (user["id"], now(), note, pid))
        db.execute("INSERT INTO reviews (prediction_id,reviewer_id,action,note) VALUES (%s,%s,'CONFIRM',%s)", (pid, user["id"], note))


def return_prediction(user, pid, reason):
    if user["role"] not in ("REGISTRAR", "ADMIN"): raise WorkflowForbidden("not allowed")
    reason = text(reason, "A reason", 5, 500)
    with db.transaction():
        p = _lock_prediction(pid)
        allowed = ("PREDICTED",) if user["role"] == "REGISTRAR" else ("CONFIRMED",)
        if p["status"] not in allowed: raise WorkflowError(f"A {user['role'].title()} cannot return a prediction that is {p['status']}")
        db.execute("UPDATE predictions SET status='RETURNED', returned_by=%s, returned_at=%s, return_reason=%s WHERE id=%s", (user["id"], now(), reason, pid))
        db.execute("INSERT INTO reviews (prediction_id,reviewer_id,action,note) VALUES (%s,%s,%s,%s)", (pid, user["id"], "RETURN" if user["role"] == "REGISTRAR" else "ADMIN_RETURN", reason))


def approve_prediction(user, pid, decision, note):
    if user["role"] != "ADMIN": raise WorkflowForbidden("only the Administrator approves and publishes")
    if decision not in CLASSES: raise WorkflowError("Choose PROMOTED, REPEAT or REVIEW")
    note = text(note, "Regulation / decision justification", 10, 500)
    with db.transaction():
        p = _lock_prediction(pid)
        if p["status"] != "CONFIRMED" or not p["confirmed_by"]:
            raise WorkflowError("Approval refused: the Registrar has not confirmed this prediction (the Administrator cannot bypass the Registrar)")
        if not _still_valid(p):
            db.commit(); raise WorkflowError("The underlying marks changed – the prediction is now STALE and must be re-run and re-confirmed.")
        db.execute("UPDATE predictions SET status='APPROVED', decision=%s, decision_note=%s, approved_by=%s, approved_at=%s, published=1 WHERE id=%s", (decision, note, user["id"], now(), pid))
        db.execute("INSERT INTO reviews (prediction_id,reviewer_id,action,note) VALUES (%s,%s,'APPROVE',%s)", (pid, user["id"], f"{decision}: {note}"))


def published_result(student_id):
    p = db.query("""SELECT p.*, a.full_name approver FROM predictions p JOIN users a ON a.id=p.approved_by WHERE p.student_id=%s AND p.published=1 AND p.status='APPROVED'
                    ORDER BY p.approved_at DESC LIMIT 1""", (student_id,), one=True)
    if not p: return None, []
    marks = db.query("""SELECT m.code, m.title, m.credits, r.cat, r.sa, r.final_score FROM enrollments e JOIN modules m ON m.id=e.module_id JOIN results r ON r.enrollment_id=e.id
                        WHERE e.student_id=%s AND m.academic_year=%s AND r.status='FORWARDED' ORDER BY m.code""", (student_id, p["academic_year"]))
    return p, marks


def drift_report(meta):
    """Compare live inputs (last 200 predictions) with training statistics stored in the model metadata."""
    ref = (meta or {}).get("reference_statistics") or {}
    rows = db.query("SELECT input_snapshot, features FROM predictions ORDER BY id DESC LIMIT 200")
    recs = []
    for r in rows:
        snap = r["input_snapshot"]; feat = r["features"]
        snap = json.loads(snap) if isinstance(snap, str) else snap; feat = json.loads(feat) if isinstance(feat, str) else feat
        recs.append({**snap["record"], **feat})
    out = {"n": len(recs), "rows": []}
    if len(recs) < 5: return out
    import numpy as np
    for k, st in ref.items():
        vals = [r[k] for r in recs if r.get(k) is not None]
        if len(vals) < 5 or not st.get("std"): continue
        mean = float(np.mean(vals)); z = (mean - st["mean"]) / (st["std"] / len(vals) ** 0.5)
        out["rows"].append({"feature": k, "train_mean": st["mean"], "live_mean": round(mean, 3), "z": round(z, 2), "flag": abs(z) > 3})
    return out
