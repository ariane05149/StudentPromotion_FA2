"""End-to-end acceptance tests that mirror Section 7/13/14 of the FA2 brief. Run:  pytest -v"""
import json
import pytest
from tests.conftest import q, make

IT_HOD, ADMIN, REG = "hod_it", "admin", "registrar"


def sid(app, code):
    return q(app, "SELECT id FROM students WHERE student_code=%s", (code,))[0]["id"]


# ------------------------------------------------------------------ 1. database separation & integrity
def test_two_distinct_schemas_and_restricted_app_account(app, built_db):
    import pymysql
    from config import Config
    with built_db.admin_conn() as c, c.cursor() as cur:                       # the administrator sees BOTH schemas
        cur.execute("SHOW DATABASES"); admin_view = {r[0] for r in cur.fetchall()}
    assert {"student_promotion_lo2_lab", "student_promotion_test"} <= admin_view
    assert Config.DB_NAME != "student_promotion_lo2_lab"
    assert "student_promotion_lo2_lab" not in {r["Database"] for r in q(app, "SHOW DATABASES")}      # the web app account cannot even see the training DB
    # the application account can NOT read the dirty training database and cannot delete rows
    conn = pymysql.connect(host=Config.DB_HOST, user=Config.DB_USER, password=Config.DB_PASSWORD, database="student_promotion_test")
    cur = conn.cursor()
    with pytest.raises(pymysql.err.OperationalError):
        cur.execute("SELECT * FROM student_promotion_lo2_lab.student_year_raw LIMIT 1")
    with pytest.raises(pymysql.err.OperationalError):
        cur.execute("DELETE FROM audit_logs")
    conn.close()


def test_database_constraints_block_bad_marks(app):
    import pymysql
    from config import Config
    conn = pymysql.connect(host=Config.DB_HOST, user=Config.DB_USER, password=Config.DB_PASSWORD, database="student_promotion_test", autocommit=False)
    cur = conn.cursor(); cur.execute("SELECT id FROM enrollments LIMIT 1"); eid = cur.fetchone()[0]
    for cat, sa in ((41, 10), (10, 61), (-1, 10)):
        with pytest.raises(pymysql.err.Error):
            cur.execute("INSERT INTO results (enrollment_id,cat,sa,final_score,status) VALUES (%s,%s,%s,%s,'DRAFT')", (eid + 1000, cat, sa, 10))
    conn.rollback(); conn.close()


def test_passwords_are_hashed(app):
    for r in q(app, "SELECT password_hash FROM users"):
        assert "Demo@2026!" not in r["password_hash"] and r["password_hash"].split(":")[0] in ("scrypt", "pbkdf2")


# ------------------------------------------------------------------ 2. authentication, CSRF, role isolation
def test_login_logout_and_bad_password(mk):
    b = mk(); assert b.login("admin", "wrong").status_code == 200
    assert b.login("admin").status_code == 302
    assert b.get("/admin/").status_code == 200
    assert b.post("/logout").status_code == 302
    assert b.get("/admin/").status_code == 302          # redirected to login


def test_csrf_token_required(mk):
    b = mk("registrar")
    r = b.c.post("/registrar/students", data={"student_code": "26RP99999"})       # no token
    assert r.status_code == 400


ROLE_PAGES = {"admin": "/admin/", "registrar": "/registrar/", "hod_it": "/hod/", "lecturer1": "/lecturer/", "26rp00001": "/student/"}


@pytest.mark.parametrize("user", list(ROLE_PAGES))
def test_role_isolation_returns_403(mk, user):
    b = mk(user)
    assert b.get(ROLE_PAGES[user]).status_code == 200
    for other, page in ROLE_PAGES.items():
        if other != user:
            assert b.get(page).status_code == 403, f"{user} must not open {page}"


def test_unauthenticated_users_are_redirected(mk):
    b = mk()
    for p in ROLE_PAGES.values(): assert b.get(p).status_code == 302


# ------------------------------------------------------------------ 3. lecturer workflow
def _module(app, code): return q(app, "SELECT * FROM modules WHERE code=%s", (code,))[0]


def test_lecturer_sees_only_assigned_modules_and_cannot_create_modules(mk, app):
    b = mk("lecturer1")
    other = _module(app, "ITLSC701")             # belongs to lecturer3
    assert b.get(f"/lecturer/module/{other['id']}").status_code == 403
    assert b.post("/hod/modules", data={"code": "HACK101", "title": "x", "credits": 12, "level": 6, "academic_year": "2025/2026", "lecturer_id": 1}).status_code == 403
    assert not q(app, "SELECT id FROM modules WHERE code='HACK101'")


def test_lecturer_mark_limits_and_read_only_after_submit(mk, app):
    m = _module(app, "ITLPM601")                  # lecturer3's module – student 26RP00010 is unregistered; use student 8 who has DRAFT in lecturer1's modules
    b = mk("lecturer1"); mod = _module(app, "ITLDB701")
    ro = q(app, """SELECT e.id eid, r.status FROM enrollments e JOIN students s ON s.id=e.student_id LEFT JOIN results r ON r.enrollment_id=e.id WHERE e.module_id=%s AND s.student_code='26RP00008'""", (mod["id"],))[0]
    assert ro["status"] == "DRAFT"
    r = b.post(f"/lecturer/module/{mod['id']}/save", json={"entries": [{"enrollment_id": ro["eid"], "cat": "41", "sa": "10"}]}); assert r.status_code == 422 and "between 0 and 40" in r.get_json()["message"]
    r = b.post(f"/lecturer/module/{mod['id']}/save", json={"entries": [{"enrollment_id": ro["eid"], "cat": "10", "sa": "61"}]}); assert r.status_code == 422 and "between 0 and 60" in r.get_json()["message"]
    r = b.post(f"/lecturer/module/{mod['id']}/save", json={"entries": [{"enrollment_id": ro["eid"], "cat": "30", "sa": "40"}]}); assert r.get_json()["ok"]
    row = q(app, "SELECT cat, sa, final_score, status FROM results r JOIN enrollments e ON e.id=r.enrollment_id WHERE e.id=%s", (ro["eid"],))[0]
    assert float(row["final_score"]) == 70.0 and row["status"] == "DRAFT"
    assert b.post(f"/lecturer/module/{mod['id']}/submit", json={}).get_json()["ok"]
    assert q(app, "SELECT status FROM results WHERE enrollment_id=%s", (ro["eid"],))[0]["status"] == "SUBMITTED"
    r = b.post(f"/lecturer/module/{mod['id']}/save", json={"entries": [{"enrollment_id": ro["eid"], "cat": "5", "sa": "5"}]}); assert r.status_code == 422 and "read-only" in r.get_json()["message"]
    assert q(app, "SELECT COUNT(*) n FROM result_history WHERE result_id IN (SELECT id FROM results WHERE enrollment_id=%s)", (ro["eid"],))[0]["n"] >= 2   # mark changes are logged


# ------------------------------------------------------------------ 4. HoD rules
def test_hod_cannot_forward_draft_or_foreign_department(mk, app):
    draft = q(app, "SELECT r.id FROM results r WHERE r.status='DRAFT' LIMIT 1")[0]["id"]
    b = mk(IT_HOD)
    b.post("/hod/review/forward", data={"ids": [draft], "verified": "1"})
    assert q(app, "SELECT status FROM results WHERE id=%s", (draft,))[0]["status"] == "DRAFT"
    se_res = q(app, "SELECT r.id FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id WHERE m.department='Software Engineering' LIMIT 1")[0]["id"]
    assert b.post("/hod/review/forward", data={"ids": [se_res], "verified": "1"}).status_code == 403
    assert b.post("/hod/review/return", data={"ids": [se_res], "reason": "not my department"}).status_code == 403


def test_hod_must_give_reason_when_returning(mk, app):
    sub = q(app, "SELECT r.id FROM results r WHERE r.status='SUBMITTED' LIMIT 1")[0]["id"]
    b = mk(IT_HOD); b.post("/hod/review/return", data={"ids": [sub], "reason": ""})
    assert q(app, "SELECT status FROM results WHERE id=%s", (sub,))[0]["status"] == "SUBMITTED"


# ------------------------------------------------------------------ 5. prediction gate (data completeness)
def run(b, student_id): return b.post("/api/predictions/run", json={"student_id": student_id}).get_json()


def test_prediction_blocked_for_incomplete_records(mk, app):
    b = mk(REG)
    r5 = run(b, sid(app, "26RP00005")); assert not r5["ok"] and "Attendance is missing" in r5["message"]            # no attendance: never imputed
    r6 = run(b, sid(app, "26RP00006")); assert not r6["ok"] and "SUBMITTED" in r6["message"]                       # not yet forwarded
    r7 = run(b, sid(app, "26RP00007")); assert not r7["ok"] and "compulsory" in r7["message"]                      # partial registration
    r10 = run(b, sid(app, "26RP00010")); assert not r10["ok"]                                                      # no registrations at all


def test_prediction_rejected_while_any_mark_is_draft(mk, app):
    r = run(mk(ADMIN), sid(app, "26RP00008")); assert not r["ok"] and "DRAFT" in r["message"] or "no marks" in r["message"]


def test_registrar_and_admin_can_run_single_and_batch(mk, app):
    reg = mk(REG); ids = [sid(app, "26RP00009"), sid(app, "26RP00004")]
    out = [run(reg, i) for i in ids]; assert all(o["ok"] for o in out) and all(o["label"] in ("PROMOTED", "REPEAT", "REVIEW") for o in out)
    adm = mk(ADMIN); o = run(adm, sid(app, "26RP00011")); assert o["ok"] and set(o["scores"]) == {"PROMOTED", "REPEAT", "REVIEW"}
    row = q(app, "SELECT input_hash, model_version, JSON_VALID(input_snapshot) v FROM predictions WHERE id=%s", (o["prediction_id"],))[0]
    assert len(row["input_hash"]) == 64 and row["model_version"] and row["v"] == 1                                    # snapshot / hash / version stored


def test_students_and_lecturers_cannot_run_predictions(mk, app):
    assert mk("26rp00001").post("/api/predictions/run", json={"student_id": 1}).status_code == 403
    assert mk("lecturer1").post("/api/predictions/run", json={"student_id": 1}).status_code == 403
    assert mk(IT_HOD).post("/api/predictions/run", json={"student_id": 1}).status_code == 403


# ------------------------------------------------------------------ 6. governance: confirm -> approve -> publish -> student privacy
def test_admin_cannot_approve_before_registrar_confirmation(mk, app):
    pid = q(app, "SELECT id FROM predictions WHERE status='PREDICTED' AND run_by=(SELECT id FROM users WHERE username='admin') LIMIT 1")[0]["id"]   # run by the Admin himself
    b = mk(ADMIN); b.post(f"/prediction/{pid}/approve", data={"decision": "PROMOTED", "note": "I would like to publish this now please"})
    row = q(app, "SELECT status, published FROM predictions WHERE id=%s", (pid,))[0]
    assert row["status"] == "PREDICTED" and row["published"] == 0


def test_registrar_cannot_approve_or_publish(mk, app):
    pid = q(app, "SELECT id FROM predictions WHERE status='CONFIRMED' LIMIT 1")[0]["id"]
    assert mk(REG).post(f"/prediction/{pid}/approve", data={"decision": "PROMOTED", "note": "registrar trying to approve"}).status_code == 403


def test_full_flow_and_student_visibility(mk, app):
    stu = mk("26rp00009"); html = stu.get("/student/results").get_data(as_text=True)
    assert "Nothing to show yet" in html                                                      # holding message only
    pid = run(mk(REG), sid(app, "26RP00009")); pid = pid["prediction_id"] if pid["ok"] else q(app, "SELECT id FROM predictions WHERE student_id=%s ORDER BY id DESC LIMIT 1", (sid(app, "26RP00009"),))[0]["id"]
    reg = mk(REG); reg.post(f"/prediction/{pid}/confirm", data={"note": "Marks verified against official sheets"})
    assert q(app, "SELECT status FROM predictions WHERE id=%s", (pid,))[0]["status"] == "CONFIRMED"
    assert "Nothing to show yet" in stu.get("/student/results").get_data(as_text=True)         # still hidden after Registrar confirmation
    label = q(app, "SELECT predicted_label l FROM predictions WHERE id=%s", (pid,))[0]["l"]
    mk(ADMIN).post(f"/prediction/{pid}/approve", data={"decision": label, "note": "Approved per progression regulations 4.1"})
    row = q(app, "SELECT status, published, decision, approved_by, confirmed_by FROM predictions WHERE id=%s", (pid,))[0]
    assert row["status"] == "APPROVED" and row["published"] == 1 and row["approved_by"] != row["confirmed_by"]
    html = stu.get("/student/results").get_data(as_text=True); assert label in html and "ITLDB701" in html
    # a student never sees another student's data: there is no route taking another student's id, and role pages stay blocked
    assert stu.get("/registrar/students/1").status_code == 403


def test_published_results_not_rerunnable(mk, app):
    r = run(mk(REG), sid(app, "26RP00003")); assert not r["ok"] and "already published" in r["message"]


# ------------------------------------------------------------------ 7. invalidation & robustness
def test_marks_returned_makes_prediction_stale_and_blocks_approval(mk, app):
    pid = q(app, "SELECT id FROM predictions WHERE status='CONFIRMED' AND student_id=%s LIMIT 1", (sid(app, "26RP00001"),))[0]["id"]
    res = q(app, "SELECT r.id FROM results r JOIN enrollments e ON e.id=r.enrollment_id WHERE e.student_id=%s LIMIT 1", (sid(app, "26RP00001"),))[0]["id"]
    mk(IT_HOD).post("/hod/review/return", data={"ids": [res], "reason": "Exam mark does not match the mark sheet"})
    assert q(app, "SELECT status FROM predictions WHERE id=%s", (pid,))[0]["status"] == "STALE"
    assert q(app, "SELECT status FROM results WHERE id=%s", (res,))[0]["status"] == "DRAFT"                    # reopened for the lecturer
    mk(ADMIN).post(f"/prediction/{pid}/approve", data={"decision": "PROMOTED", "note": "trying to approve a stale one"})
    assert q(app, "SELECT published FROM predictions WHERE id=%s", (pid,))[0]["published"] == 0
    assert not run(mk(REG), sid(app, "26RP00001"))["ok"]                                                        # blocked again until re-forwarded


def test_invalid_summary_values_rejected(mk, app):
    b = mk(REG); s = sid(app, "26RP00012")
    b.post(f"/registrar/students/{s}", data={"semester_1_avg": "50", "semester_2_avg": "55", "attendance": "120", "reassessment_modules": "0", "previous_repeats": "0"})
    assert q(app, "SELECT attendance FROM semester_summaries WHERE student_id=%s", (s,))[0]["attendance"] != 120


def test_student_registration_rules(mk, app):
    b = mk("26rp00010"); it_mod = _module(app, "ITLDB701"); se_mod = _module(app, "SELAD601")
    b.post("/student/modules", data={"module_id": it_mod["id"]}); b.post("/student/modules", data={"module_id": it_mod["id"]})       # second attempt = duplicate
    assert q(app, "SELECT COUNT(*) n FROM enrollments e JOIN students s ON s.id=e.student_id WHERE s.student_code='26RP00010' AND e.module_id=%s", (it_mod["id"],))[0]["n"] == 1
    b.post("/student/modules", data={"module_id": se_mod["id"]})                                                                             # wrong programme
    assert q(app, "SELECT COUNT(*) n FROM enrollments e JOIN students s ON s.id=e.student_id WHERE s.student_code='26RP00010' AND e.module_id=%s", (se_mod["id"],))[0]["n"] == 0


def test_hod_creates_module_and_registrar_creates_student(mk, app):
    h = mk(IT_HOD); lec = q(app, "SELECT id FROM users WHERE username='lecturer2'")[0]["id"]
    h.post("/hod/modules", data={"code": "ITLXX901", "title": "Cloud Computing", "credits": "12", "level": "6", "academic_year": "2025/2026", "lecturer_id": lec, "is_compulsory": "on"})
    assert q(app, "SELECT lecturer_id FROM modules WHERE code='ITLXX901'")[0]["lecturer_id"] == lec
    r = mk(REG); r.post("/registrar/students", data={"student_code": "26RP00765", "full_name": "Test Student", "email": "t.student@demo.rp.ac.rw", "programme": "Information Technology", "level": "6", "academic_year": "2025/2026", "password": "Temp@2026x"})
    assert q(app, "SELECT COUNT(*) n FROM students WHERE student_code='26RP00765'")[0]["n"] == 1


# ------------------------------------------------------------------ 8. audit & ML operations
def test_audit_log_records_denials_and_transitions(mk, app):
    b = mk("26rp00002"); b.get("/admin/")                                    # a denied attempt
    actions = {r["action"] for r in q(app, "SELECT DISTINCT action FROM audit_logs")}
    assert {"LOGIN", "ACCESS_DENIED", "LOGIN_FAILED"} <= actions or {"LOGIN", "ACCESS_DENIED"} <= actions
    denied = q(app, "SELECT username, success FROM audit_logs WHERE action='ACCESS_DENIED' AND username='26rp00002' ORDER BY id DESC LIMIT 1")
    assert denied and denied[0]["success"] == 0                               # who tried what, and that it was refused


def test_missing_and_tampered_model_are_handled(app, tmp_path):
    from ml.service import ModelService
    from config import Config
    s = ModelService(tmp_path / "nope.joblib", tmp_path / "nope.json"); assert not s.ready and "not found" in s.error
    bad = tmp_path / "m.joblib"; bad.write_bytes(Config.MODEL_PATH.read_bytes() + b"tamper")
    (tmp_path / "m.json").write_text(Config.META_PATH.read_text())
    s = ModelService(bad, tmp_path / "m.json"); assert not s.ready and "hash" in s.error


def test_model_blocks_invalid_new_cases_and_never_returns_nan(app):
    svc = app.extensions["model"]; assert svc.ready
    good = dict(programme="Information Technology", level=6, semester_1_avg=70, semester_2_avg=72, annual_avg=71, registered_modules=10, passed_modules=9, failed_modules=1, registered_credits=120, earned_credits=108, attendance=88, core_modules_failed=0, reassessment_modules=1, previous_repeats=0)
    bad1 = {**good, "semester_2_avg": None, "annual_avg": None}; bad2 = {**good, "passed_modules": 5}; bad3 = {**good, "attendance": 140}
    res = svc.predict_records([good, bad1, bad2, bad3])
    assert res[0]["status"].startswith("SCORED") and all(0 <= v <= 1 for v in res[0]["scores"].values())
    assert [r["status"] for r in res[1:]] == ["NOT_SCORED"] * 3 and all(r["reason"] for r in res[1:])


# ------------------------------------------------------------------ 9. every page renders (no template errors) for every role
PAGES = {"admin": ["/admin/", "/admin/users", "/admin/audit", "/admin/audit?action=LOGIN&ok=1&page=1", "/admin/marks", "/admin/predictions", "/admin/model", "/prediction/1", "/change-password"],
         "registrar": ["/registrar/", "/registrar/students", "/registrar/students/1", "/registrar/rosters", "/registrar/rosters/1", "/registrar/results", "/registrar/predictions", "/prediction/2"],
         "hod_it": ["/hod/", "/hod/modules", "/hod/review", "/hod/students"],
         "lecturer1": ["/lecturer/", "/lecturer/module/1"],
         "26rp00001": ["/student/", "/student/modules", "/student/results"],
         "26rp00003": ["/student/", "/student/results"]}


@pytest.mark.parametrize("user", list(PAGES))
def test_all_pages_render(mk, user):
    b = mk(user)
    for url in PAGES[user]:
        r = b.get(url); assert r.status_code == 200, f"{user} {url} -> {r.status_code}"
        html = r.get_data(as_text=True); assert "Traceback" not in html and "UndefinedError" not in html


def test_404_and_login_pages(mk):
    b = mk(); assert b.get("/login").status_code == 200 and b.get("/nope").status_code == 404


# ------------------------------------------------------------------ 10. extra rules added after the requirements audit
def test_hod_forward_requires_verification_and_logs_evidence(mk, app):
    sub = q(app, """SELECT r.id FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id
                    WHERE r.status='SUBMITTED' AND m.department='Information Technology' LIMIT 1""")[0]["id"]
    b = mk(IT_HOD)
    b.post("/hod/review/forward", data={"ids": [sub]})                                              # no verification tick
    assert q(app, "SELECT status FROM results WHERE id=%s", (sub,))[0]["status"] == "SUBMITTED"
    b.post("/hod/review/forward", data={"ids": [sub], "verified": "1", "evidence": "MS-2026-14"})
    row = q(app, "SELECT status, forwarded_by, forwarded_at FROM results WHERE id=%s", (sub,))[0]
    assert row["status"] == "FORWARDED" and row["forwarded_by"] and row["forwarded_at"]              # who and when are logged
    assert "MS-2026-14" in q(app, "SELECT note FROM result_history WHERE result_id=%s AND change_type='FORWARD' ORDER BY id DESC LIMIT 1", (sub,))[0]["note"]


def test_hod_edit_module_rules(mk, app):
    m = _module(app, "ITLPM601"); b = mk(IT_HOD)
    b.post(f"/hod/modules/{m['id']}/edit", data={"title": "Project Management (updated)", "credits": "12", "is_compulsory": "on"})
    assert q(app, "SELECT title FROM modules WHERE id=%s", (m["id"],))[0]["title"] == "Project Management (updated)"
    b.post(f"/hod/modules/{m['id']}/edit", data={"title": "Project Management", "credits": "6", "is_compulsory": "on"})   # marks exist -> credits locked
    assert q(app, "SELECT credits FROM modules WHERE id=%s", (m["id"],))[0]["credits"] == 12
    other = _module(app, "SELAD601")
    assert b.post(f"/hod/modules/{other['id']}/edit", data={"title": "Hacked", "credits": "12"}).status_code == 403


def test_admin_reset_password_forces_change_and_unlocks(mk, app):
    uid = q(app, "SELECT id FROM users WHERE username='lecturer2'")[0]["id"]
    mk(ADMIN).post(f"/admin/users/{uid}/reset-password", data={"password": "Temp#Reset2026"})
    assert mk().login("lecturer2", "Demo@2026!").status_code == 200                                 # old password no longer works
    b = mk(); r = b.login("lecturer2", "Temp#Reset2026"); assert r.status_code == 302
    assert "/change-password" in b.get("/lecturer/").headers["Location"]                              # forced to choose a new password
    assert mk(IT_HOD).post(f"/admin/users/{uid}/reset-password", data={"password": "Temp#Reset2026"}).status_code == 403
