from datetime import datetime, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, g, current_app
from app import db, security
from app.security import login_required, audit

bp = Blueprint("auth", __name__)


@bp.route("/")
def index():
    if g.user: return redirect(url_for(security.ROLE_HOME[g.user["role"]]))
    return redirect(url_for("auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user: return redirect(url_for(security.ROLE_HOME[g.user["role"]]))
    if request.method == "POST":
        username, pw = (request.form.get("username") or "").strip().lower(), request.form.get("password") or ""
        u = db.query("SELECT * FROM users WHERE username=%s", (username,), one=True)
        cfg = current_app.config
        if u and u["locked_until"] and u["locked_until"] > datetime.now():
            audit("LOGIN_LOCKED", "user", u["id"], f"{username} tried while locked", False)
            flash("This account is temporarily locked after too many failed attempts. Try again later.", "danger")
        elif u and u["is_active"] and security.verify_password(u["password_hash"], pw):
            with db.transaction():
                db.execute("UPDATE users SET failed_logins=0, locked_until=NULL, last_login_at=%s WHERE id=%s", (datetime.now(), u["id"]))
            session.clear(); session.permanent = True            # new session on login (prevents session fixation)
            session["uid"] = u["id"]; session["last"] = datetime.now().timestamp()
            audit("LOGIN", "user", u["id"], "signed in", user=u)
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("auth.index"))
        else:
            if u:
                fails = u["failed_logins"] + 1
                lock = datetime.now() + timedelta(minutes=cfg["LOCK_MINUTES"]) if fails >= cfg["MAX_LOGIN_ATTEMPTS"] else None
                with db.transaction():
                    db.execute("UPDATE users SET failed_logins=%s, locked_until=%s WHERE id=%s", (0 if lock else fails, lock, u["id"]))
            audit("LOGIN_FAILED", "user", u["id"] if u else None, f"username={username[:40]}", False)
            flash("Incorrect username or password, or the account is inactive.", "danger")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    audit("LOGOUT", "user", g.user["id"])
    session.clear(); flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        cur, new, new2 = request.form.get("current") or "", request.form.get("new") or "", request.form.get("new2") or ""
        row = db.query("SELECT password_hash FROM users WHERE id=%s", (g.user["id"],), one=True)
        probs = security.password_problems(new)
        if not security.verify_password(row["password_hash"], cur): flash("Current password is incorrect.", "danger")
        elif new != new2: flash("The two new passwords do not match.", "danger")
        elif probs: flash("New password needs " + ", ".join(probs) + ".", "danger")
        elif cur == new: flash("Choose a password different from the current one.", "danger")
        else:
            with db.transaction():
                db.execute("UPDATE users SET password_hash=%s, must_change_password=0 WHERE id=%s", (security.hash_password(new), g.user["id"]))
            audit("PASSWORD_CHANGED", "user", g.user["id"])
            flash("Password updated.", "success")
            return redirect(url_for("auth.index"))
    return render_template("change_password.html")
