import re
from functools import wraps
from datetime import datetime
from flask import g, session, request, redirect, url_for, abort, flash, current_app
from werkzeug.security import generate_password_hash, check_password_hash
from app import db

ROLE_HOME = {"ADMIN": "admin.dashboard", "REGISTRAR": "registrar.dashboard", "HOD": "hod.dashboard",
             "LECTURER": "lecturer.dashboard", "STUDENT": "student.dashboard"}
ROLE_LABEL = {"ADMIN": "System Administrator", "REGISTRAR": "Registrar / Academic Officer", "HOD": "Head of Department",
              "LECTURER": "Lecturer / Module Trainer", "STUDENT": "Student"}


def hash_password(pw):
    return generate_password_hash(pw)


def verify_password(h, pw):
    return check_password_hash(h, pw)


def password_problems(pw):
    p = []
    if len(pw or "") < 8: p.append("at least 8 characters")
    if not re.search(r"[a-z]", pw or ""): p.append("a lowercase letter")
    if not re.search(r"[A-Z]", pw or ""): p.append("an uppercase letter")
    if not re.search(r"\d", pw or ""): p.append("a digit")
    return p


def audit(action, entity=None, entity_id=None, detail=None, success=True, user=None):
    """Audit entries are written on their OWN connection (autocommit) so they survive a rolled-back transaction."""
    u = user or getattr(g, "user", None)
    try:
        conn = db.connect(autocommit=True)
        with conn.cursor() as cur:
            cur.execute("INSERT INTO audit_logs (user_id, username, action, entity, entity_id, detail, ip, success) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                        (u["id"] if u else None, u["username"] if u else None, action, entity, str(entity_id) if entity_id is not None else None,
                         (detail or "")[:1000], request.remote_addr if request else None, 1 if success else 0))
        conn.close()
    except Exception as e:  # never break the request because logging failed
        current_app.logger.error("audit failed: %s", e)


def load_user():
    g.user = None
    uid = session.get("uid")
    if uid is None:
        return
    last = session.get("last")
    if last and (datetime.now().timestamp() - last) > current_app.config["PERMANENT_SESSION_LIFETIME"].total_seconds():
        session.clear(); flash("Your session expired. Please sign in again.", "warning"); return
    u = db.query("SELECT id, username, full_name, email, role, department, is_active, must_change_password FROM users WHERE id=%s", (uid,), one=True)
    if not u or not u["is_active"]:
        session.clear(); return
    session["last"] = datetime.now().timestamp()
    g.user = u
    if u["role"] == "STUDENT":
        g.student = db.query("SELECT * FROM students WHERE user_id=%s", (u["id"],), one=True)


def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not g.user:
            return redirect(url_for("auth.login", next=request.path))
        if g.user["must_change_password"] and request.endpoint not in ("auth.change_password", "auth.logout"):
            return redirect(url_for("auth.change_password"))
        return f(*a, **k)
    return w


def role_required(*roles):
    def deco(f):
        @wraps(f)
        @login_required
        def w(*a, **k):
            if g.user["role"] not in roles:
                audit("ACCESS_DENIED", detail=f"{request.method} {request.path} requires {','.join(roles)}", success=False)
                abort(403)
            return f(*a, **k)
        return w
    return deco
