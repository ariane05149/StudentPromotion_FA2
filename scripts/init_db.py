"""Create / migrate the DEPLOYMENT database (never the training database) and optionally load demo data.

    python scripts/init_db.py                 # create schema + restricted app user (safe to re-run, non-destructive)
    python scripts/init_db.py --seed-demo     # also load SYNTHETIC demo users/modules/students (only if the DB has no users)
    python scripts/init_db.py --reset         # DANGEROUS: drops the deployment DB first (asks you to type DELETE)
"""
import argparse, json, os, random, re, sys
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pymysql
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

HOST, PORT = os.getenv("DB_HOST", "127.0.0.1"), int(os.getenv("DB_PORT", "3306"))
ADMIN, ADMIN_PW = os.getenv("DB_ADMIN_USER", "root"), os.getenv("DB_ADMIN_PASSWORD", "")
DB = os.getenv("DEPLOY_DB_NAME", "student_promotion_deployment")
APP_USER, APP_PW = os.getenv("APP_DB_USER", "promo_app"), os.getenv("APP_DB_PASSWORD", "")
TRAIN_DB = os.getenv("TRAIN_DB_NAME", "student_promotion_lo2_lab")
DEMO_PASSWORD = "Demo@2026!"


def admin_conn(db=None):
    return pymysql.connect(host=HOST, port=PORT, user=ADMIN, password=ADMIN_PW, database=db, charset="utf8mb4", autocommit=True)


def run_schema():
    sql = (ROOT / "sql" / "01_deployment_schema.sql").read_text(encoding="utf-8")
    sql = sql.replace("student_promotion_deployment", DB)     # lets the test-suite use its own throw-away schema
    sql = "\n".join(re.sub(r"\s--.*$", "", l) for l in sql.splitlines() if not l.strip().startswith("--"))
    with admin_conn() as c, c.cursor() as cur:
        for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
            cur.execute(stmt)
    print("✔ schema applied (CREATE ... IF NOT EXISTS – nothing was dropped)")


def create_app_user():
    if not APP_PW:
        sys.exit("APP_DB_PASSWORD is empty in .env – set a password for the restricted application account.")
    with admin_conn() as c, c.cursor() as cur:
        for host in ("localhost", "127.0.0.1"):
            cur.execute(f"CREATE USER IF NOT EXISTS '{APP_USER}'@'{host}' IDENTIFIED BY %s", (APP_PW,))
            cur.execute(f"ALTER USER '{APP_USER}'@'{host}' IDENTIFIED BY %s", (APP_PW,))
            cur.execute(f"GRANT SELECT, INSERT, UPDATE ON `{DB}`.* TO '{APP_USER}'@'{host}'")
        cur.execute("FLUSH PRIVILEGES")
    print(f"✔ restricted account '{APP_USER}' has SELECT/INSERT/UPDATE only on {DB} (no DELETE, no DDL, no access to {TRAIN_DB})")


def seed_demo():
    from werkzeug.security import generate_password_hash
    c = admin_conn(DB); cur = c.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    if cur.fetchone()[0]:
        print("• users already exist – demo data NOT loaded (existing data is never overwritten)"); return False
    rnd = random.Random(2026); ph = generate_password_hash(DEMO_PASSWORD); now = datetime.now().replace(microsecond=0)
    IT, SE, YEAR = "Information Technology", "Software Engineering", os.getenv("ACADEMIC_YEAR", "2025/2026")
    def user(username, name, role, dept=None):
        cur.execute("INSERT INTO users (username,full_name,email,role,department,password_hash,must_change_password) VALUES (%s,%s,%s,%s,%s,%s,0)", (username, name, f"{username}@demo.rp.ac.rw", role, dept, ph)); return cur.lastrowid
    admin = user("admin", "Alice Administrator", "ADMIN"); reg = user("registrar", "Robert Registrar", "REGISTRAR")
    hod_it = user("hod_it", "Hélène Head-IT", "HOD", IT); hod_se = user("hod_se", "Samuel Head-SE", "HOD", SE)
    lec = [user("lecturer1", "Lucie Lecturer", "LECTURER", IT), user("lecturer2", "Leon Lecturer", "LECTURER", IT), user("lecturer3", "Laura Lecturer", "LECTURER", IT), user("lecturer4", "Luc Lecturer", "LECTURER", SE)]
    IT_MODS = [("ITLDB701", "Database Management", 1, 0), ("ITLML801", "Machine Learning", 1, 0), ("ITLMA701", "Mobile Application Development", 0, 0), ("ITLNW601", "Computer Networks", 0, 0),
               ("ITLSE601", "Software Engineering Principles", 0, 1), ("ITLWD601", "Web Development", 0, 1), ("ITLOS601", "Operating Systems", 0, 1), ("ITLSC701", "Information Security", 0, 2),
               ("ITLPM601", "Project Management", 0, 2), ("ITLRM601", "Research Methods", 0, 2)]
    SE_MODS = [("SELAD601", "Algorithms and Data Structures", 1), ("SELOO601", "Object-Oriented Programming", 1), ("SELRE601", "Requirements Engineering", 0), ("SELTE601", "Software Testing", 0), ("SELDV601", "DevOps Fundamentals", 0),
               ("SELAR701", "Software Architecture", 1), ("SELDB601", "Database Systems", 0), ("SELUX601", "User Experience Design", 0), ("SELPM601", "Software Project Management", 0), ("SELRS601", "Research Skills", 0)]
    mods = {}
    for code, title, core, li in IT_MODS:
        cur.execute("INSERT INTO modules (code,title,credits,level,academic_year,department,is_core,is_compulsory,lecturer_id,created_by) VALUES (%s,%s,12,6,%s,%s,%s,1,%s,%s)", (code, title, YEAR, IT, core, lec[li], hod_it)); mods[code] = cur.lastrowid
    for code, title, core in SE_MODS:
        cur.execute("INSERT INTO modules (code,title,credits,level,academic_year,department,is_core,is_compulsory,lecturer_id,created_by) VALUES (%s,%s,12,6,%s,%s,%s,1,%s,%s)", (code, title, YEAR, SE, core, lec[3], hod_se)); mods[code] = cur.lastrowid
    # (student number, name, programme, mean mark, state)   state: ready | no_attendance | pending_hod | partial_reg | drafts | new
    S = [(1, "Dativa Mukamana", IT, 80, "ready"), (2, "Eric Habimana", IT, 38, "ready"), (3, "Claudine Uwase", IT, 70, "ready"), (4, "Jean Bosco Niyonzima", IT, 56, "ready"),
         (5, "Aline Ingabire", IT, 68, "no_attendance"), (6, "Patrick Nsengimana", IT, 62, "pending_hod"), (7, "Solange Iradukunda", IT, 64, "partial_reg"), (8, "Emmanuel Kayitare", IT, 59, "drafts"),
         (9, "Grace Mutoni", IT, 84, "ready"), (10, "Olivier Ndayisaba", IT, 0, "new"),
         (11, "Marie Uwimana", SE, 76, "ready"), (12, "Innocent Mugabo", SE, 47, "ready"), (13, "Chantal Umutesi", SE, 66, "no_attendance"), (14, "Théogène Bizimana", SE, 0, "new")]
    sid_of = {}
    for n, name, prog, mean, state in S:
        code = f"26RP{n:05d}"; uid = user(code.lower(), name, "STUDENT")
        cur.execute("INSERT INTO students (student_code,user_id,programme,level,academic_year,admission_date,created_by) VALUES (%s,%s,%s,6,%s,%s,%s)", (code, uid, prog, YEAR, f"2024-0{rnd.randint(2,9)}-{rnd.randint(10,28)}", reg)); sid = cur.lastrowid; sid_of[n] = sid
        if state == "new": continue
        codes = [m[0] for m in (IT_MODS if prog == IT else SE_MODS)]
        take = codes[:6] if state == "partial_reg" else codes
        for k, mc in enumerate(take):
            cur.execute("INSERT INTO enrollments (student_id,module_id) VALUES (%s,%s)", (sid, mods[mc])); eid = cur.lastrowid
            final = max(5, min(98, rnd.gauss(mean, 7))); 
            if mean < 45 and k < 4: final = rnd.uniform(25, 47)
            cat = max(0, min(40, round(final * 0.4 + rnd.uniform(-2, 2), 1))); sa = max(0, min(60, round(final - cat, 1))); fin = round(cat + sa, 1)
            status = "FORWARDED"
            if state == "pending_hod" and k < 2: status = "SUBMITTED"
            if state == "drafts" and k < 3: status = "DRAFT"
            if state == "drafts" and k == 3: continue
            cur.execute("INSERT INTO results (enrollment_id,cat,sa,final_score,status,updated_by,updated_at,submitted_by,submitted_at,forwarded_by,forwarded_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (eid, cat, sa, fin, status, lec[0 if prog == IT else 3], now, lec[0] if status != "DRAFT" else None, now if status != "DRAFT" else None, (hod_it if prog == IT else hod_se) if status == "FORWARDED" else None, now if status == "FORWARDED" else None))
            cur.execute("INSERT INTO result_history (result_id,changed_by,change_type,new_cat,new_sa,new_status) VALUES (%s,%s,'SEED',%s,%s,%s)", (cur.lastrowid, lec[0], cat, sa, status))
        s1, s2 = round(max(5, min(99, mean + rnd.uniform(-5, 5))), 1), round(max(5, min(99, mean + rnd.uniform(-5, 5))), 1)
        att = None if state == "no_attendance" else round(max(35, min(99, 40 + mean * 0.6 + rnd.uniform(-4, 4))), 1)
        cur.execute("INSERT INTO semester_summaries (student_id,academic_year,semester_1_avg,semester_2_avg,attendance,reassessment_modules,previous_repeats,updated_by,updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (sid, YEAR, s1, s2, att, 0 if mean > 65 else (3 if mean < 45 else 1), 1 if mean < 45 else 0, reg, now))
    cur.execute("INSERT INTO audit_logs (username,action,entity,detail) VALUES ('system','SEED_DEMO','database',%s)", (f"synthetic demo data loaded into {DB}",))
    c.close()
    # Governance demo states through the REAL workflow code
    from app import create_app, db as appdb, workflow as wf
    app = create_app({"DB_USER": ADMIN, "DB_PASSWORD": ADMIN_PW})
    with app.app_context():
        svc = app.extensions["model"]
        if svc.ready:
            adm = appdb.query("SELECT * FROM users WHERE username='admin'", one=True); rg = appdb.query("SELECT * FROM users WHERE username='registrar'", one=True)
            p1, _ = wf.run_prediction(rg, sid_of[1], svc); wf.confirm_prediction(rg, p1, "Marks verified against the official mark sheets; credits checked.")          # waiting for Administrator
            p2, _ = wf.run_prediction(adm, sid_of[2], svc)                                                                                                         # waiting for Registrar
            p3, _ = wf.run_prediction(rg, sid_of[3], svc); wf.confirm_prediction(rg, p3, "Marks and credits verified."); wf.approve_prediction(adm, p3, wf.CLASSES[0] if appdb.query("SELECT predicted_label l FROM predictions WHERE id=%s", (p3,), one=True)["l"] == "PROMOTED" else appdb.query("SELECT predicted_label l FROM predictions WHERE id=%s", (p3,), one=True)["l"], "Approved in line with the progression regulations (demo data).")
        else:
            print("! model not available – predictions were not seeded:", svc.error)
    print(f"✔ demo data loaded. Every demo account uses the password: {DEMO_PASSWORD}  (synthetic data only)")
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--seed-demo", action="store_true"); ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()
    if DB == TRAIN_DB: sys.exit("The deployment database must be DIFFERENT from the training database.")
    if a.reset:
        if input(f"This will DROP {DB} and all its data. Type DELETE to continue: ").strip() != "DELETE": sys.exit("cancelled")
        with admin_conn() as c, c.cursor() as cur: cur.execute(f"DROP DATABASE IF EXISTS `{DB}`")
    run_schema(); create_app_user()
    if a.seed_demo: seed_demo()
    print("Done. Start the app with:  python run.py")
