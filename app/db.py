"""MySQL access (PyMySQL). Parameterised queries only – never string-formatted SQL with user input."""
from contextlib import contextmanager
import pymysql
from flask import g, current_app


def connect(autocommit=False):
    c = current_app.config
    return pymysql.connect(host=c["DB_HOST"], port=c["DB_PORT"], user=c["DB_USER"], password=c["DB_PASSWORD"], database=c["DB_NAME"],
                           charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor, autocommit=autocommit)


def get_db():
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        try:
            db.rollback()
        finally:
            db.close()


def query(sql, args=(), one=False):
    with get_db().cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    with get_db().cursor() as cur:
        cur.execute(sql, args)
        return cur.lastrowid


@contextmanager
def transaction():
    """All changes inside the block are committed together or rolled back together."""
    db = get_db()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
