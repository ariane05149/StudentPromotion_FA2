from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from app import db, security, workflow as wf
from app.security import role_required, audit
from app.routes.shared import prediction_overview

bp = Blueprint("registrar", __name__, url_prefix="/registrar")
REG = role_required("REGISTRAR")


@bp.route("/")
@REG
def dashboard():
    rows = prediction_overview()
    counts = {"students": len(rows), "ready": sum(r["state"] == "READY" for r in rows), "blocked": sum(r["state"] == "BLOCKED" for r in rows), "published": sum(r["state"] == "PUBLISHED" for r in rows)}
    to_confirm = db.query("""SELECT p.id, p.predicted_label, p.run_at, s.student_code, u.full_name FROM predictions p JOIN students s ON s.id=p.student_id JOIN users u ON u.id=s.user_id
                             WHERE p.status='PREDICTED' ORDER BY p.run_at""")
    res = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) n FROM results GROUP BY status")}
    return render_template("registrar/dashboard.html", counts=counts, to_confirm=to_confirm, res=res)


@bp.route("/students", methods=["GET", "POST"])
@REG
def students():
    if request.method == "POST":
        try:
            sid, code = wf.create_student(g.user, request.form, security.hash_password, security.password_problems)
            audit("STUDENT_CREATE", "student", sid, code); flash(f"Student {code} created. Username = {code.lower()}; the temporary password must be changed at first sign-in.", "success")
            return redirect(url_for("registrar.student", sid=sid))
        except wf.WorkflowError as e:
            flash(str(e), "danger")
    rows = db.query("""SELECT s.id, s.student_code, u.full_name, s.programme, s.level, s.academic_year,
                       (SELECT COUNT(*) FROM enrollments e WHERE e.student_id=s.id) modules FROM students s JOIN users u ON u.id=s.user_id ORDER BY s.student_code""")
    return render_template("registrar/students.html", rows=rows, programmes=wf.KNOWN_PROGRAMMES, default_year=wf.current_app.config["DEFAULT_YEAR"])


@bp.route("/students/<int:sid>", methods=["GET", "POST"])
@REG
def student(sid):
    st = db.query("SELECT s.*, u.full_name, u.email FROM students s JOIN users u ON u.id=s.user_id WHERE s.id=%s", (sid,), one=True) or abort(404)
    if request.method == "POST":
        try:
            wf.save_summary(g.user, sid, request.form); audit("SUMMARY_SAVE", "student", sid, st["student_code"]); flash("Semester summary saved. Any earlier prediction for this student was marked stale.", "success")
        except wf.WorkflowError as e:
            flash(str(e), "danger")
        return redirect(url_for("registrar.student", sid=sid))
    summ = db.query("SELECT * FROM semester_summaries WHERE student_id=%s AND academic_year=%s", (sid, st["academic_year"]), one=True) or {}
    rd = wf.student_readiness(sid)
    preds = db.query("SELECT id, status, predicted_label, decision, run_at, model_version FROM predictions WHERE student_id=%s ORDER BY id DESC", (sid,))
    return render_template("registrar/student.html", st=st, summ=summ, rd=rd, preds=preds)


@bp.route("/rosters")
@REG
def rosters():
    mods = db.query("""SELECT m.*, u.full_name lecturer, (SELECT COUNT(*) FROM enrollments e WHERE e.module_id=m.id) enrolled,
                       (SELECT COUNT(*) FROM enrollments e JOIN results r ON r.enrollment_id=e.id WHERE e.module_id=m.id AND r.status='FORWARDED') forwarded
                       FROM modules m JOIN users u ON u.id=m.lecturer_id ORDER BY m.department, m.level, m.code""")
    return render_template("registrar/rosters.html", mods=mods)


@bp.route("/rosters/<int:mid>")
@REG
def roster(mid):
    m = db.query("SELECT m.*, u.full_name lecturer FROM modules m JOIN users u ON u.id=m.lecturer_id WHERE m.id=%s", (mid,), one=True) or abort(404)
    return render_template("registrar/roster.html", m=m, rows=wf.roster(mid))


@bp.route("/results")
@REG
def results():
    rows = db.query("""SELECT s.student_code, u.full_name, m.code, m.title, m.department, r.cat, r.sa, r.final_score, r.forwarded_at, fu.full_name forwarded_by
                       FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id JOIN students s ON s.id=e.student_id JOIN users u ON u.id=s.user_id
                       JOIN users fu ON fu.id=r.forwarded_by WHERE r.status='FORWARDED' ORDER BY r.forwarded_at DESC""")
    return render_template("registrar/results.html", rows=rows)


@bp.route("/predictions")
@REG
def predictions():
    rows = prediction_overview()
    queue = db.query("""SELECT p.id, p.status, p.predicted_label, p.run_at, p.model_version, s.student_code, u.full_name FROM predictions p JOIN students s ON s.id=p.student_id JOIN users u ON u.id=s.user_id
                        ORDER BY p.id DESC LIMIT 60""")
    return render_template("registrar/predictions.html", rows=rows, queue=queue)
