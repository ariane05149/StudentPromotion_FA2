from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from app import db, workflow as wf
from app.security import role_required, audit

bp = Blueprint("hod", __name__, url_prefix="/hod")
HOD = role_required("HOD")


def _fail(e):
    if isinstance(e, wf.WorkflowForbidden):
        audit("ACCESS_DENIED", detail=str(e), success=False); abort(403)
    flash(str(e), "danger")


@bp.route("/")
@HOD
def dashboard():
    d = g.user["department"]
    res = {r["status"]: r["n"] for r in db.query("""SELECT r.status, COUNT(*) n FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id WHERE m.department=%s GROUP BY r.status""", (d,))}
    mods = db.query("""SELECT m.*, u.full_name lecturer, (SELECT COUNT(*) FROM enrollments e WHERE e.module_id=m.id) enrolled,
                       (SELECT COUNT(*) FROM enrollments e JOIN results r ON r.enrollment_id=e.id WHERE e.module_id=m.id AND r.status='SUBMITTED') submitted,
                       (SELECT COUNT(*) FROM enrollments e JOIN results r ON r.enrollment_id=e.id WHERE e.module_id=m.id AND r.status='FORWARDED') forwarded
                       FROM modules m JOIN users u ON u.id=m.lecturer_id WHERE m.department=%s ORDER BY m.level, m.code""", (d,))
    students = db.query("SELECT COUNT(*) n FROM students WHERE programme=%s", (d,), one=True)["n"]
    return render_template("hod/dashboard.html", res=res, mods=mods, students=students)


@bp.route("/modules", methods=["GET", "POST"])
@HOD
def modules():
    d = g.user["department"]
    if request.method == "POST":
        try:
            mid = wf.create_module(g.user, request.form); audit("MODULE_CREATE", "module", mid, request.form.get("code", "")); flash("Module created and lecturer assigned.", "success")
        except (wf.WorkflowError, wf.WorkflowForbidden) as e:
            _fail(e)
        return redirect(url_for("hod.modules"))
    lecturers = db.query("SELECT id, full_name FROM users WHERE role='LECTURER' AND is_active=1 AND department=%s ORDER BY full_name", (d,))
    mods = db.query("""SELECT m.*, u.full_name lecturer, (SELECT COUNT(*) FROM enrollments e WHERE e.module_id=m.id) enrolled FROM modules m JOIN users u ON u.id=m.lecturer_id
                       WHERE m.department=%s ORDER BY m.academic_year DESC, m.level, m.code""", (d,))
    return render_template("hod/modules.html", lecturers=lecturers, mods=mods, default_year=wf.current_app.config["DEFAULT_YEAR"])


@bp.route("/modules/<int:mid>/edit", methods=["POST"])
@HOD
def edit(mid):
    try:
        wf.update_module(g.user, mid, request.form); audit("MODULE_EDIT", "module", mid); flash("Module updated.", "success")
    except (wf.WorkflowError, wf.WorkflowForbidden) as e:
        _fail(e)
    return redirect(url_for("hod.modules"))


@bp.route("/modules/<int:mid>/lecturer", methods=["POST"])
@HOD
def reassign(mid):
    try:
        wf.reassign_lecturer(g.user, mid, request.form.get("lecturer_id")); audit("MODULE_REASSIGN", "module", mid); flash("Lecturer changed.", "success")
    except (wf.WorkflowError, wf.WorkflowForbidden) as e:
        _fail(e)
    return redirect(url_for("hod.modules"))


@bp.route("/review")
@HOD
def review():
    rows = db.query("""SELECT r.id, r.status, r.cat, r.sa, r.final_score, r.submitted_at, r.return_reason, m.id module_id, m.code, m.title, s.student_code, u.full_name, lu.full_name lecturer
                       FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id JOIN students s ON s.id=e.student_id JOIN users u ON u.id=s.user_id
                       JOIN users lu ON lu.id=m.lecturer_id WHERE m.department=%s AND r.status IN ('SUBMITTED','FORWARDED') ORDER BY (r.status='SUBMITTED') DESC, m.code, s.student_code""", (g.user["department"],))
    return render_template("hod/review.html", rows=rows)


@bp.route("/review/forward", methods=["POST"])
@HOD
def forward():
    try:
        n = wf.forward_results(g.user, request.form.getlist("ids"), request.form.get("verified") == "1", request.form.get("evidence")); audit("RESULTS_FORWARD", "results", None, f"{n} results"); flash(f"{n} result(s) forwarded to the Registrar and the Administrator.", "success")
    except (wf.WorkflowError, wf.WorkflowForbidden) as e:
        _fail(e)
    return redirect(url_for("hod.review"))


@bp.route("/review/return", methods=["POST"])
@HOD
def return_():
    try:
        n = wf.return_results(g.user, request.form.getlist("ids"), request.form.get("reason")); audit("RESULTS_RETURN", "results", None, f"{n}: {request.form.get('reason','')[:200]}"); flash(f"{n} result(s) returned to the lecturer for correction.", "success")
    except (wf.WorkflowError, wf.WorkflowForbidden) as e:
        _fail(e)
    return redirect(url_for("hod.review"))


@bp.route("/students")
@HOD
def students():
    rows = db.query("""SELECT s.student_code, u.full_name, s.level, s.academic_year, (SELECT COUNT(*) FROM enrollments e WHERE e.student_id=s.id) modules,
                       (SELECT COUNT(*) FROM enrollments e JOIN results r ON r.enrollment_id=e.id WHERE e.student_id=s.id AND r.status='FORWARDED') forwarded
                       FROM students s JOIN users u ON u.id=s.user_id WHERE s.programme=%s ORDER BY s.student_code""", (g.user["department"],))
    return render_template("hod/students.html", rows=rows)
