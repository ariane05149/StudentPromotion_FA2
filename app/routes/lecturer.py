from flask import Blueprint, render_template, request, jsonify, g, abort
from app import db, workflow as wf
from app.security import role_required, audit

bp = Blueprint("lecturer", __name__, url_prefix="/lecturer")
LEC = role_required("LECTURER")


@bp.route("/")
@LEC
def dashboard():
    mods = db.query("""SELECT m.*, (SELECT COUNT(*) FROM enrollments e WHERE e.module_id=m.id) enrolled,
                       (SELECT COUNT(*) FROM enrollments e JOIN results r ON r.enrollment_id=e.id WHERE e.module_id=m.id AND r.status='DRAFT') drafts,
                       (SELECT COUNT(*) FROM enrollments e JOIN results r ON r.enrollment_id=e.id WHERE e.module_id=m.id AND r.status='SUBMITTED') submitted,
                       (SELECT COUNT(*) FROM enrollments e JOIN results r ON r.enrollment_id=e.id WHERE e.module_id=m.id AND r.status='FORWARDED') forwarded,
                       (SELECT COUNT(*) FROM enrollments e JOIN results r ON r.enrollment_id=e.id WHERE e.module_id=m.id AND r.return_reason IS NOT NULL AND r.status='DRAFT') returned
                       FROM modules m WHERE m.lecturer_id=%s ORDER BY m.academic_year DESC, m.code""", (g.user["id"],))
    return render_template("lecturer/dashboard.html", mods=mods)


def _module_or_403(mid):
    m = db.query("SELECT * FROM modules WHERE id=%s", (mid,), one=True)
    if not m: abort(404)
    if m["lecturer_id"] != g.user["id"]:
        audit("ACCESS_DENIED", "module", mid, "lecturer opened a module that is not assigned to them", False); abort(403)
    return m


@bp.route("/module/<int:mid>")
@LEC
def module(mid):
    m = _module_or_403(mid)
    return render_template("lecturer/module.html", m=m, rows=wf.roster(mid))


@bp.route("/module/<int:mid>/save", methods=["POST"])
@LEC
def save(mid):
    _module_or_403(mid)
    data = request.get_json(silent=True) or {}
    try:
        n = wf.save_marks(g.user, mid, data.get("entries") or []); audit("MARKS_SAVE", "module", mid, f"{n} rows saved as DRAFT")
        return jsonify(ok=True, saved=n, message=f"{n} mark row(s) saved as DRAFT.")
    except wf.WorkflowError as e:
        return jsonify(ok=False, message=str(e)), 422
    except wf.WorkflowForbidden as e:
        audit("ACCESS_DENIED", "module", mid, str(e), False); abort(403)


@bp.route("/module/<int:mid>/submit", methods=["POST"])
@LEC
def submit(mid):
    _module_or_403(mid)
    try:
        n, skipped = wf.submit_marks(g.user, mid); audit("MARKS_SUBMIT", "module", mid, f"{n} submitted, {len(skipped)} incomplete")
        msg = f"{n} result(s) submitted to the HoD and are now read-only."
        if skipped: msg += f" Not submitted (incomplete): {', '.join(skipped)}."
        return jsonify(ok=True, submitted=n, message=msg)
    except wf.WorkflowError as e:
        return jsonify(ok=False, message=str(e)), 422
