"""Pages/endpoints used by more than one role: prediction detail + governance actions + the run-prediction API."""
import json
from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort, jsonify, current_app
from app import db, workflow as wf
from app.security import role_required, audit

bp = Blueprint("shared", __name__)


def svc():
    return current_app.extensions["model"]


def _pred_or_404(pid):
    p = db.query("""SELECT p.*, s.student_code, s.programme, s.level, u.full_name student_name, ru.full_name run_by_name, cu.full_name confirmed_by_name, au.full_name approved_by_name
                    FROM predictions p JOIN students s ON s.id=p.student_id JOIN users u ON u.id=s.user_id JOIN users ru ON ru.id=p.run_by
                    LEFT JOIN users cu ON cu.id=p.confirmed_by LEFT JOIN users au ON au.id=p.approved_by WHERE p.id=%s""", (pid,), one=True)
    if not p: abort(404)
    return p


@bp.route("/prediction/<int:pid>")
@role_required("ADMIN", "REGISTRAR")
def prediction(pid):
    p = _pred_or_404(pid)
    for k in ("input_snapshot", "features", "scores"):
        if isinstance(p[k], str): p[k] = json.loads(p[k])
    timeline = db.query("SELECT r.*, u.full_name, u.role FROM reviews r JOIN users u ON u.id=r.reviewer_id WHERE r.prediction_id=%s ORDER BY r.id", (pid,))
    return render_template("shared/prediction.html", p=p, timeline=timeline, classes=wf.CLASSES, meta=svc().meta or {})


def _act(fn, *args, ok="Done.", back=None):
    try:
        fn(*args); flash(ok, "success")
    except wf.WorkflowError as e:
        flash(str(e), "danger"); audit("ACTION_REJECTED", detail=str(e)[:300], success=False)
    except wf.WorkflowForbidden as e:
        audit("ACCESS_DENIED", detail=str(e), success=False); abort(403)
    return redirect(back or url_for("shared.prediction", pid=args[1]))


@bp.route("/prediction/<int:pid>/confirm", methods=["POST"])
@role_required("REGISTRAR")
def confirm(pid):
    r = _act(wf.confirm_prediction, g.user, pid, request.form.get("note"), ok="Prediction confirmed. The Administrator can now approve and publish it.")
    audit("PREDICTION_CONFIRM", "prediction", pid); return r


@bp.route("/prediction/<int:pid>/return", methods=["POST"])
@role_required("REGISTRAR", "ADMIN")
def return_(pid):
    r = _act(wf.return_prediction, g.user, pid, request.form.get("reason"), ok="Prediction returned with your reason.")
    audit("PREDICTION_RETURN", "prediction", pid, request.form.get("reason", "")[:200]); return r


@bp.route("/prediction/<int:pid>/approve", methods=["POST"])
@role_required("ADMIN")
def approve(pid):
    r = _act(wf.approve_prediction, g.user, pid, request.form.get("decision"), request.form.get("note"), ok="Decision approved and published to the student.")
    audit("PREDICTION_APPROVE", "prediction", pid, request.form.get("decision", "")); return r


@bp.route("/api/predictions/run", methods=["POST"])
@role_required("REGISTRAR", "ADMIN")
def api_run():
    data = request.get_json(silent=True) or {}
    try: sid = int(data.get("student_id"))
    except (TypeError, ValueError): return jsonify(ok=False, message="student_id is required"), 400
    st = db.query("SELECT s.student_code, u.full_name FROM students s JOIN users u ON u.id=s.user_id WHERE s.id=%s", (sid,), one=True)
    if not st: return jsonify(ok=False, message="Student not found"), 404
    try:
        pid, res = wf.run_prediction(g.user, sid, svc())
        audit("PREDICTION_RUN", "prediction", pid, f"{st['student_code']} -> {res['predicted_label']}")
        return jsonify(ok=True, student_id=sid, code=st["student_code"], name=st["full_name"], prediction_id=pid, label=res["predicted_label"], scores=res["scores"], message="; ".join(res["warnings"]) or "OK", url=url_for("shared.prediction", pid=pid))
    except wf.WorkflowError as e:
        audit("PREDICTION_BLOCKED", "student", sid, str(e)[:500], False)
        return jsonify(ok=False, student_id=sid, code=st["student_code"], name=st["full_name"], message=str(e))


def prediction_overview():
    """Students with their readiness + latest prediction – used by Registrar and Admin prediction pages."""
    students = db.query("""SELECT s.id, s.student_code, s.programme, s.level, u.full_name FROM students s JOIN users u ON u.id=s.user_id ORDER BY s.student_code""")
    rows = []
    for s in students:
        rd = wf.student_readiness(s["id"])
        last = db.query("SELECT id, status, predicted_label, decision, published FROM predictions WHERE student_id=%s ORDER BY id DESC LIMIT 1", (s["id"],), one=True)
        rows.append({**s, "ready": rd["ok"], "reasons": rd["reasons"], "last": last,
                     "state": ("PUBLISHED" if last and last["published"] else ("READY" if rd["ok"] else "BLOCKED"))})
    return rows
