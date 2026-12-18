from flask import Blueprint, render_template, request, redirect, url_for, flash, g
from app import db, workflow as wf
from app.security import role_required, audit

bp = Blueprint("student", __name__, url_prefix="/student")
STU = role_required("STUDENT")


@bp.route("/")
@STU
def dashboard():
    p, marks = wf.published_result(g.student["id"])        # nothing but a holding message until the Administrator has approved
    regs = db.query("SELECT COUNT(*) n FROM enrollments WHERE student_id=%s", (g.student["id"],), one=True)["n"]
    return render_template("student/dashboard.html", p=p, marks=marks, regs=regs)


@bp.route("/modules", methods=["GET", "POST"])
@STU
def modules():
    if request.method == "POST":
        try:
            wf.register_module(g.student, request.form.get("module_id", type=int), g.user["id"]); audit("MODULE_REGISTER", "module", request.form.get("module_id"))
            flash("You are registered for this module.", "success")
        except wf.WorkflowError as e:
            flash(str(e), "danger"); audit("REGISTER_REJECTED", "module", request.form.get("module_id"), str(e)[:200], False)
        return redirect(url_for("student.modules"))
    return render_template("student/modules.html", mods=wf.eligible_modules(g.student))


@bp.route("/modules/register-all", methods=["POST"])
@STU
def register_all():
    n = 0
    for m in wf.eligible_modules(g.student):
        if m["is_compulsory"] and not m["registered"]:
            try: wf.register_module(g.student, m["id"], g.user["id"]); n += 1
            except wf.WorkflowError: pass
    audit("MODULE_REGISTER_ALL", "student", g.student["id"], f"{n} compulsory modules"); flash(f"Registered for {n} compulsory module(s).", "success")
    return redirect(url_for("student.modules"))


@bp.route("/results")
@STU
def results():
    p, marks = wf.published_result(g.student["id"])
    return render_template("student/results.html", p=p, marks=marks)
