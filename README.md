# FA2 – Student Automatic Promotion: Machine Learning & Deployment

Rwanda Polytechnic · Huye College · ICT (Option IT) · individual assignment FA2 (December 2026)

An end-to-end decision-support system: **MySQL training database → cleaned data → 5 tuned models → saved joblib pipeline → five-role Flask web platform on a separate MySQL database.**
The model gives an **advisory** recommendation only. People verify (HoD), confirm (Registrar) and decide (Administrator).

```
StudentPromotion_FA2/
├── notebooks/01_LO2_student_promotion_pipeline.ipynb   ← executed notebook (cleaning, 5 models + 2 baselines, tuning, hold-out test, new samples, save/reload)
├── notebooks/src/part1-3.py                            ← readable source of the notebook (rebuilt by scripts/build_notebook.py)
├── ml/features.py, ml/service.py                       ← feature engineering + validation + safe model loader (shared by notebook AND web app)
├── models/promotion_model.joblib + promotion_model_metadata.json
├── app/                                                ← Flask web application (routes, templates, static)
├── sql/01_deployment_schema.sql                        ← separate deployment database schema
├── scripts/init_db.py                                  ← create schema + restricted DB user (+ synthetic demo data)
├── scripts/build_notebook.py, scripts/export_model.py  ← reproducible (offline) model export / retraining
├── tests/                                              ← 40 automated acceptance tests (pytest)
├── docs/                                               ← ERD, technical report, model risk report, test evidence, demo script, screenshots, figures, exports
├── .env.example  requirements.txt  run.py
```

## 1. Prerequisites (Windows + XAMPP)
* **XAMPP**: start **MySQL** in the XAMPP Control Panel (default user `root`, empty password, port 3306). *(XAMPP 3.3.0 ships MariaDB 10.4 – the SQL here works on it and on MySQL 8+.)*
* **Python 3.11 or 3.12** (3.12 recommended) and **VS Code** with the *Python* and *Jupyter* extensions.

## 2. Setup (PowerShell, inside the project folder)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1                 # (if blocked: Set-ExecutionPolicy -Scope Process Bypass)
pip install -r requirements.txt            # ML packages are pinned to the versions the model was exported with
copy .env.example .env                       # then edit .env: set SECRET_KEY and APP_DB_PASSWORD (never commit .env)
```
Create a long random `SECRET_KEY`, for example: `python -c "import secrets; print(secrets.token_hex(32))"`.

## 3. Import the supplied TRAINING database (do not edit it)
```powershell
cmd /c "C:\xampp\mysql\bin\mysql.exe -u root < sql\student_promotion_LO2_mysql_localhost.sql"
```
(PowerShell does not support the `<` operator by itself, so the command is wrapped in `cmd /c`. Or use phpMyAdmin → Import → choose the file. This creates `student_promotion_lo2_lab` exactly as supplied. **The raw tables are never modified.**

## 4. Run the notebook in VS Code
1. Open `notebooks/01_LO2_student_promotion_pipeline.ipynb`.
2. **Select Kernel → Python Environments → `.venv`**.
3. *Run All*. It connects to MySQL on localhost (`.env`), validates the schema, cleans, trains, evaluates **once** on the hold-out set, and (re)exports `models/promotion_model.joblib` + metadata.
The notebook that is submitted already contains the executed outputs.

## 5. Create the DEPLOYMENT database and start the web app
```powershell
python scripts/init_db.py --seed-demo        # creates student_promotion_deployment + restricted user + synthetic demo data
python run.py                                # open http://127.0.0.1:5000
```
* `init_db.py` is **non-destructive** (CREATE … IF NOT EXISTS, never drops). `--reset` (asks you to type DELETE) is the only way to wipe it.
* The app connects with the restricted account `promo_app` (SELECT/INSERT/UPDATE only on the deployment DB; it cannot see the training DB).
* At start-up the app verifies the model file (SHA-256 vs metadata, feature schema, smoke test). If the model is missing/tampered the app still runs but **blocks predictions with a clear message** (Admin → *Model & monitoring*).

Administrator extras: *Users & roles* → create staff, change role, deactivate, **reset password** (forces a new password at next sign-in).

### Demo accounts (synthetic data only) – password for all: `Demo@2026!`
| Role | Username | Role | Username |
|---|---|---|---|
| Administrator | `admin` | Lecturer | `lecturer1` (IT), `lecturer4` (SE) |
| Registrar | `registrar` | Student | `26rp00001` (waiting), `26rp00003` (published), `26rp00010` (new, no modules) |
| Head of Department | `hod_it`, `hod_se` | | |

## 6. Role-by-role verification (what the examiner should see)
1. **Lecturer** (`lecturer1`) → *My modules* → `ITLDB701` → type CAT > 40 (red, live validation) → enter valid marks (final calculated live) → **Save draft** → **Submit to HoD** (rows become read-only).
2. **HoD** (`hod_it`) → *Review marks* (shows the rows waiting for review) → select rows → tick **“I verified against the official mark sheets”** (+ optional evidence reference) → **Forward** (to Registrar *and* Administrator; who/when is logged) or **Return** with a reason. Forwarding a DRAFT or another department's marks is refused. In *Modules* the HoD creates, **edits** (title/credits/core/compulsory) and reassigns lecturers.
3. **Student** (`26rp00010`) → *Register modules* → **Register all compulsory** (duplicates and other-programme modules are refused).
4. **Registrar** (`registrar`) → *Students* → create a student; open a student → enter the **semester summary**; open *Predictions & review* → **Select all READY → Run selected** (live progress; blocked students show the exact reason).
5. Open a prediction → **Confirm** (with evidence) or **Return** (with reason). The Registrar has no publish button.
6. **Administrator** (`admin`) → *Predictions & approval* → open a **CONFIRMED** prediction → **Approve & publish** with a justification. Try approving an unconfirmed one: refused even if the Admin ran it.
7. **Student** (`26rp00003`) → sees the published status and own module marks. `26rp00001` sees only the holding message until approval.
8. **Negative tests**: sign in as a student and open `/admin/` → **403 Access denied** (and an `ACCESS_DENIED` row appears in *Audit logs*).
9. **Stale predictions**: HoD returns a mark of a student with a CONFIRMED prediction → that prediction turns **STALE** and cannot be approved.

## 7. Automated tests (evidence)
```powershell
pytest -v            # builds a throw-away DB "student_promotion_test", never touches your real one
```
40 tests cover: database separation and restricted account, constraints, password hashing, CSRF, 403 role isolation, lecturer/HoD rules, blocked predictions, governance chain, student privacy, stale invalidation, missing/tampered model, NOT_SCORED cases, every page rendering.
Output of the last run: `docs/TEST_EVIDENCE_pytest_output.txt`. Screenshots of every role: `docs/screenshots/`.

## 8. Retraining procedure (offline, never in production)
`python scripts/export_model.py` → review `models/promotion_model_metadata.json` → bump `model_version` if accepted → restart the web app.

## 9. Safety notes
* Only **synthetic** data is used. No names/gender/fees/age are used as predictors. Passwords are hashed; `.env` is git-ignored; CSRF on every POST; audit log on every state change and every denied attempt.
* Never load untrusted `.joblib` files: the loader checks the file hash against the metadata first.
