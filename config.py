"""Application configuration. Secrets come from environment variables / .env (never committed)."""
import os, secrets
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)   # set SECRET_KEY in .env to keep sessions across restarts
    SECRET_KEY_FROM_ENV = bool(os.getenv("SECRET_KEY"))
    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_NAME = os.getenv("DEPLOY_DB_NAME", "student_promotion_deployment")
    DB_USER = os.getenv("APP_DB_USER", "promo_app")              # restricted account (SELECT/INSERT/UPDATE only)
    DB_PASSWORD = os.getenv("APP_DB_PASSWORD", "")
    MODEL_PATH = ROOT / "models" / "promotion_model.joblib"
    META_PATH = ROOT / "models" / "promotion_model_metadata.json"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"   # set to 1 behind HTTPS
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=int(os.getenv("SESSION_MINUTES", "30")))
    WTF_CSRF_TIME_LIMIT = None
    MAX_LOGIN_ATTEMPTS = 5
    LOCK_MINUTES = 10
    PASS_MARK = 50.0
    DEFAULT_YEAR = os.getenv("ACADEMIC_YEAR", "2025/2026")
    MAX_CONTENT_LENGTH = 1024 * 1024
