import os, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["DEPLOY_DB_NAME"] = "student_promotion_test"            # tests NEVER touch the real deployment database
import pytest
import pymysql
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")


@pytest.fixture(scope="session")
def built_db():
    import importlib
    init = importlib.import_module("scripts.init_db") if (ROOT / "scripts" / "__init__.py").exists() else None
    if init is None:
        (ROOT / "scripts" / "__init__.py").write_text("")
        init = importlib.import_module("scripts.init_db")
    with init.admin_conn() as c, c.cursor() as cur:
        cur.execute("DROP DATABASE IF EXISTS student_promotion_test")
    init.run_schema(); init.create_app_user(); init.seed_demo()
    return init


@pytest.fixture()
def app(built_db):
    from app import create_app
    a = create_app({"TESTING": True})
    return a


class Browser:
    def __init__(self, app):
        self.app, self.c = app, app.test_client()

    def token(self, html):
        return re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)

    def login(self, username, password="Demo@2026!"):
        r = self.c.get("/login"); t = self.token(r.get_data(as_text=True))
        return self.c.post("/login", data={"username": username, "password": password, "csrf_token": t}, follow_redirects=False)

    def get(self, url, **k):
        return self.c.get(url, **k)

    def csrf_token(self):
        logged_in = "uid" in self._session()
        r = self.c.get("/change-password" if logged_in else "/login")          # both pages render the layout with the token
        return self.token(r.get_data(as_text=True))

    def post(self, url, data=None, json=None):
        t = self.csrf_token()
        if json is not None:
            return self.c.post(url, json=json, headers={"X-CSRFToken": t})
        d = dict(data or {}); d["csrf_token"] = t
        return self.c.post(url, data=d)

    def _session(self):
        with self.c.session_transaction() as s: return dict(s)


def make(app, username=None):
    b = Browser(app)
    if username: assert b.login(username).status_code == 302
    return b


@pytest.fixture()
def mk(app):
    return lambda u=None: make(app, u)


def q(app, sql, args=()):
    with app.app_context():
        from app import db
        rows = db.query(sql, args)
        db.get_db().commit()
        return rows
