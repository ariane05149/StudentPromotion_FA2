import json, logging
from datetime import datetime
from flask import Flask, render_template, request, jsonify, g
from flask_wtf.csrf import CSRFProtect, CSRFError
from markupsafe import Markup
from config import Config
from app import db, security

csrf = CSRFProtect()

STATUS_CLASS = {"DRAFT": "muted", "SUBMITTED": "info", "FORWARDED": "ok", "PREDICTED": "info", "CONFIRMED": "gold", "APPROVED": "ok",
                "RETURNED": "warn", "STALE": "danger", "PROMOTED": "ok", "REPEAT": "danger", "REVIEW": "gold", "NOT_SCORED": "danger"}


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config: app.config.update(test_config)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not app.config["SECRET_KEY_FROM_ENV"]:
        app.logger.warning("SECRET_KEY is not set in .env – a temporary key is used (sessions end when the server restarts).")
    csrf.init_app(app)
    app.teardown_appcontext(db.close_db)
    app.before_request(security.load_user)

    # ---- ML service: validated at start-up (hash, schema, smoke test). The app still starts if it fails – predictions are then blocked with a clear message.
    from ml.service import ModelService
    app.extensions["model"] = ModelService(app.config["MODEL_PATH"], app.config["META_PATH"])

    from app.routes import auth, admin, registrar, hod, lecturer, student, shared
    for bp in (auth.bp, shared.bp, admin.bp, registrar.bp, hod.bp, lecturer.bp, student.bp):
        app.register_blueprint(bp)

    @app.template_filter("dt")
    def _dt(v, fmt="%d %b %Y, %H:%M"):
        return v.strftime(fmt) if isinstance(v, datetime) else (v or "—")

    @app.template_filter("badge")
    def _badge(status):
        return Markup(f'<span class="badge {STATUS_CLASS.get(status, "muted")}">{status}</span>')

    @app.template_filter("pct")
    def _pct(v):
        return f"{float(v) * 100:.0f}%" if v is not None else "—"

    @app.template_filter("jsonattr")
    def _jsonattr(v):
        return json.dumps(v, default=str)

    @app.context_processor
    def inject():
        svc = app.extensions["model"]
        return {"ROLE_LABEL": security.ROLE_LABEL, "model_ready": svc.ready, "model_version": svc.version}

    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'"
        if request.endpoint != "static": resp.headers["Cache-Control"] = "no-store"
        return resp

    def wants_json():
        return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"

    @app.errorhandler(403)
    def e403(e):
        if wants_json(): return jsonify(ok=False, error="403 Forbidden – your role is not allowed to do this."), 403
        return render_template("errors/error.html", code=403, title="Access denied", msg="Your role is not allowed to open this page or perform this action. The attempt has been logged."), 403

    @app.errorhandler(404)
    def e404(e):
        if wants_json(): return jsonify(ok=False, error="Not found"), 404
        return render_template("errors/error.html", code=404, title="Page not found", msg="The page you asked for does not exist."), 404

    @app.errorhandler(CSRFError)
    def ecsrf(e):
        security.audit("CSRF_REJECTED", detail=str(e.description), success=False)
        if wants_json(): return jsonify(ok=False, error="Security token missing or expired. Reload the page."), 400
        return render_template("errors/error.html", code=400, title="Security check failed", msg="Your form security token is missing or expired. Go back, reload the page and try again."), 400

    @app.errorhandler(500)
    def e500(e):
        app.logger.exception("Unhandled error")
        if wants_json(): return jsonify(ok=False, error="Unexpected server error"), 500
        return render_template("errors/error.html", code=500, title="Something went wrong", msg="An unexpected error occurred. It was logged; please try again or contact the administrator."), 500

    return app
