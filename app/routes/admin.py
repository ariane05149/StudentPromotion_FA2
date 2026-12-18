import json
from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort, current_app
from app import db, security, workflow as wf
from app.security import role_required, audit
from app.routes.shared import prediction_overview, svc

bp = Blueprint("admin", __name__, url_prefix="/admin")
ADMIN = role_required("ADMIN")


@bp.route("/")
@ADMIN
def dashboard():
    roles = {r["role"]: r["n"] for r in db.query("SELECT role, COUNT(*) n FROM users WHERE is_active=1 GROUP BY role")}
    preds = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) n FROM predictions GROUP BY status")}
    res = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) n FROM results GROUP BY status")}
    queue = db.query("""SELECT p.id, p.predicted_label, p.confirmed_at, s.student_code, u.full_name, cu.full_name confirmed_by_name FROM predictions p JOIN students s ON s.id=p.student_id
                        JOIN users u ON u.id=s.user_id JOIN users cu ON cu.id=p.confirmed_by WHERE p.status='CONFIRMED' ORDER BY p.confirmed_at""")
    recent = db.query("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 8")
    labels = {r["predicted_label"]: r["n"] for r in db.query("SELECT predicted_label, COUNT(*) n FROM predictions WHERE status<>'STALE' GROUP BY predicted_label")}
    cards = {"users": sum(roles.values()), "students": roles.get("STUDENT", 0), "forwarded": res.get("FORWARDED", 0), "awaiting": len(queue), "published": preds.get("APPROVED", 0),
             "denied": db.query("SELECT COUNT(*) n FROM audit_logs WHERE success=0 AND created_at > NOW() - INTERVAL 7 DAY", one=True)["n"]}
    return render_template("admin/dashboard.html", roles=roles, preds=preds, res=res, queue=queue, recent=recent, cards=cards, labels=labels)


@bp.route("/users", methods=["GET", "POST"])
@ADMIN
def users():
    if request.method == "POST":
        f = request.form
        try:
            role = f.get("role")
            if role not in ("ADMIN", "REGISTRAR", "HOD", "LECTURER"): raise wf.WorkflowError("Students are created by the Registrar. Choose another role.")
            dept = (f.get("department") or "").strip() or None
            if role in ("HOD", "LECTURER") and dept not in wf.KNOWN_PROGRAMMES: raise wf.WorkflowError("HoD and Lecturer need a department from the list")
            if role not in ("HOD", "LECTURER"): dept = None
            username = wf.text(f.get("username"), "Username", 3, 40).lower()
            if not username.replace("_", "").replace(".", "").isalnum(): raise wf.WorkflowError("Username may contain letters, digits, '.' and '_' only")
            name, email = wf.text(f.get("full_name"), "Full name", 3, 100), wf.text(f.get("email"), "Email", 5, 120).lower()
            probs = security.password_problems(f.get("password"))
            if probs: raise wf.WorkflowError("Temporary password needs " + ", ".join(probs))
            if db.query("SELECT id FROM users WHERE username=%s OR email=%s", (username, email), one=True): raise wf.WorkflowError("Username or email already exists")
            with db.transaction():
                uid = db.execute("INSERT INTO users (username,full_name,email,role,department,password_hash,must_change_password,created_by) VALUES (%s,%s,%s,%s,%s,%s,1,%s)",
                                 (username, name, email, role, dept, security.hash_password(f["password"]), g.user["id"]))
            audit("USER_CREATE", "user", uid, f"{username} as {role}")
            flash(f"User {username} created as {role}. They must change the temporary password at first sign-in.", "success")
        except wf.WorkflowError as e:
            flash(str(e), "danger")
        return redirect(url_for("admin.users"))
    rows = db.query("SELECT id, username, full_name, email, role, department, is_active, last_login_at, created_at FROM users ORDER BY role, username")
    return render_template("admin/users.html", users=rows, programmes=wf.KNOWN_PROGRAMMES)


@bp.route("/users/<int:uid>/toggle", methods=["POST"])
@ADMIN
def toggle(uid):
    u = db.query("SELECT * FROM users WHERE id=%s", (uid,), one=True) or abort(404)
    if u["id"] == g.user["id"]: flash("You cannot deactivate your own account.", "danger")
    else:
        new = 0 if u["is_active"] else 1
        with db.transaction(): db.execute("UPDATE users SET is_active=%s WHERE id=%s", (new, uid))
        audit("USER_ACTIVATE" if new else "USER_DEACTIVATE", "user", uid, u["username"]); flash(f"{u['username']} is now {'active' if new else 'deactivated'}.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/reset-password", methods=["POST"])
@ADMIN
def reset_password(uid):
    u = db.query("SELECT * FROM users WHERE id=%s", (uid,), one=True) or abort(404)
    pw = request.form.get("password") or ""; probs = security.password_problems(pw)
    if u["id"] == g.user["id"]: flash("Use 'Change password' for your own account.", "danger")
    elif probs: flash("Temporary password needs " + ", ".join(probs) + ".", "danger")
    else:
        with db.transaction(): db.execute("UPDATE users SET password_hash=%s, must_change_password=1, failed_logins=0, locked_until=NULL WHERE id=%s", (security.hash_password(pw), uid))
        audit("PASSWORD_RESET", "user", uid, u["username"]); flash(f"Temporary password set for {u['username']}. They must change it at the next sign-in.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/role", methods=["POST"])
@ADMIN
def set_role(uid):
    u = db.query("SELECT * FROM users WHERE id=%s", (uid,), one=True) or abort(404)
    role, dept = request.form.get("role"), (request.form.get("department") or "").strip() or None
    if u["id"] == g.user["id"] or u["role"] == "STUDENT" or role not in ("ADMIN", "REGISTRAR", "HOD", "LECTURER"):
        flash("This role change is not allowed.", "danger")
    elif role in ("HOD", "LECTURER") and dept not in wf.KNOWN_PROGRAMMES:
        flash("HoD and Lecturer need a department.", "danger")
    else:
        with db.transaction(): db.execute("UPDATE users SET role=%s, department=%s WHERE id=%s", (role, dept if role in ("HOD", "LECTURER") else None, uid))
        audit("ROLE_CHANGE", "user", uid, f"{u['username']}: {u['role']} -> {role}"); flash(f"{u['username']} is now {role}.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/audit")
@ADMIN
def audit_log():
    q, action, ok, page = (request.args.get("q") or "").strip(), request.args.get("action") or "", request.args.get("ok") or "", max(int(request.args.get("page", 1) or 1), 1)
    where, args = ["1=1"], []
    if q: where.append("(username LIKE %s OR detail LIKE %s OR entity_id LIKE %s)"); args += [f"%{q}%"] * 3
    if action: where.append("action=%s"); args.append(action)
    if ok in ("0", "1"): where.append("success=%s"); args.append(int(ok))
    w = " AND ".join(where); per = 25
    total = db.query(f"SELECT COUNT(*) n FROM audit_logs WHERE {w}", tuple(args), one=True)["n"]
    rows = db.query(f"SELECT * FROM audit_logs WHERE {w} ORDER BY id DESC LIMIT %s OFFSET %s", tuple(args) + (per, (page - 1) * per))
    actions = [r["action"] for r in db.query("SELECT DISTINCT action FROM audit_logs ORDER BY action")]
    return render_template("admin/audit.html", rows=rows, total=total, page=page, pages=max((total + per - 1) // per, 1), q=q, action=action, ok=ok, actions=actions)


@bp.route("/marks")
@ADMIN
def marks():
    rows = db.query("""SELECT s.student_code, u.full_name, m.code, m.title, m.department, r.cat, r.sa, r.final_score, r.forwarded_at, fu.full_name forwarded_by
                       FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id JOIN students s ON s.id=e.student_id JOIN users u ON u.id=s.user_id
                       JOIN users fu ON fu.id=r.forwarded_by WHERE r.status='FORWARDED' ORDER BY r.forwarded_at DESC""")
    return render_template("admin/marks.html", rows=rows)


@bp.route("/predictions")
@ADMIN
def predictions():
    rows = prediction_overview()
    queue = db.query("""SELECT p.id, p.status, p.predicted_label, p.run_at, p.confirmed_at, s.student_code, u.full_name FROM predictions p JOIN students s ON s.id=p.student_id JOIN users u ON u.id=s.user_id
                        WHERE p.status IN ('CONFIRMED','PREDICTED','RETURNED','STALE') ORDER BY p.id DESC LIMIT 60""")
    return render_template("admin/predictions.html", rows=rows, queue=queue)


@bp.route("/model")
@ADMIN
def model():
    s = svc()
    return render_template("admin/model.html", meta=s.meta or {}, error=s.error, warning=s.warning, drift=wf.drift_report(s.meta))
