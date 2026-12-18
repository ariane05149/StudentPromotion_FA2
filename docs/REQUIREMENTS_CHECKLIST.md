# Requirement checklist (rubric → where it is satisfied)

| Rubric (marks) | Requirement | Where |
|---|---|---|
| MySQL setup, two schemas, reproducibility (10) | Import supplied SQL unchanged; distinct deployment DB; no SQLite/CSV; README with exact steps | README §3–5, `sql/01_deployment_schema.sql`, `scripts/init_db.py` |
| Preprocessing/cleaning/quarantine (15) | Profile, issue register, visuals, cleaning rules, quarantine, pre/post counts, zero NaN/Inf | Notebook §2–3, tables `issue_register`, `quarantine_records`, `data_quality_before_after` |
| Transformation & feature engineering (10) | Types, encoding, scaling, in-fold imputers, flags, justified features, exclusions | Notebook §4, `ml/features.py`, `docs/exports/*flags.csv` |
| 4+ models, baseline, CV/tuning, over/under-fit (15) | 5 models + 2 baselines, GridSearch/RandomizedSearch, learning & validation curves | Notebook §5–6 |
| Held-out evaluation, error analysis, new samples, save/reload (15) | One-time test; confusion matrix; per-class P/R/F1; macro-F1; balanced accuracy; fairness; 8 scored + 2 NOT_SCORED samples; joblib + metadata; reload check | Notebook §7–9, `models/` |
| Five-role dashboards + complete workflow (20) | Working actions for all roles; module registration; batch prediction | `app/`, README §6 |
| Security, authorisation, audit, integrity, governance (10) | Hashing, CSRF, RBAC 403, audit, constraints, transactions, stale logic, model governance | `app/security.py`, `app/workflow.py`, schema, tests |
| Documentation, demo, code organisation (5) | README, ERD, technical report, risk report, tests, demo script | `docs/` |

## Section 11–14 special rules
* No silent imputation of official records in live system → `student_readiness()` blocks with reasons.
* Missing/conflicting labels excluded → quarantine reasons.
* Imputers fitted in training folds only → pipeline inside `StratifiedGroupKFold` search; export flags.
* New students: all columns shown; NOT_SCORED with reason → notebook §8 table.
* Stale predictions; roster ownership in backend; unique registration; compulsory-module completeness check → `workflow.py`.
* Section 14 supersedes: lecturers cannot create modules (403), HoD creates & assigns, students register, Registrar/Admin single + batch.
