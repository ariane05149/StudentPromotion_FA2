# Technical report – FA2 Student Automatic Promotion (ML & Deployment)

**Student:** Rwanda Polytechnic Huye College, ICT (Option IT) · **Date:** December 2026

## 1. Purpose and scope
A decision-support system for the Academic Registrar. A model trained on the supplied historical dataset estimates a promotion label (PROMOTED / REPEAT / REVIEW). The estimate is **advisory**: marks are verified by the HoD, the Registrar confirms the recommendation, and the Administrator approves and publishes the official decision. The labels are synthetic historical labels, not institutional regulations.

## 2. Architecture
Two separate MySQL databases:

| Training DB `student_promotion_lo2_lab` | Deployment DB `student_promotion_deployment` |
|---|---|
| Supplied raw tables (untouched) + documented outputs (`clean_student_year`, `clean_module_result`, `quarantine_records`, `issue_register`, `data_quality_before_after`, `analysis_ready_feature_matrix`) | `users, students, modules, enrollments, results, result_history, semester_summaries, predictions, reviews, audit_logs` |
| Read by the notebook for experiments | Read/written by the Flask app through a restricted account (SELECT/INSERT/UPDATE only) |
| Contains deliberately dirty rows – never used for live data | Contains no dirty training rows; live missing values are never imputed |

Flow: notebook → `models/promotion_model.joblib` (+ metadata) → `ml/service.py` (hash check, schema check, smoke test) → Flask routes → MySQL deployment DB. See `docs/ERD_deployment_database.png`.

## 3. Data-quality decisions (section 2.1–2.3, 11–12 of the brief)
* Raw: 364 student-year rows and 1,083 module rows, all stored as text (so the dirty values were preserved).
* Parser understands decimal commas, `%`, `RWF`, thousands separators; placeholders (`N/A`, `?`, blank) and free text (`seventy`) become NaN and are logged – **never guessed**.
* **Repaired only with evidence:** annual average recomputed from the two semesters (holds in ~96 % of rows); `final = CAT + exam`; leading-zero student ID; spelling/case of programme, level, academic year, module name; credits from the module's other records.
* **Quarantined (35 rows in total – 15 student-year, 20 module rows):** orphan module records, ambiguous/missing labels (`Promote`, `PASS`, `UNKNOWN`, blank), invalid identifiers, contradictory module/credit totals, grade contradicting marks, conflicting duplicates, impossible timelines (decision before assessments, future admission date).
* **Not invented:** a missing or conflicting target is excluded from supervised learning; contradictory counts are never forced to PROMOTED.
* Before → after (same audit function): averages outside 0–100 3→0, attendance outside 0–100 2→0, annual ≠ mean 13→0, count contradictions 1→0, credit inconsistencies 4→0, duplicate keys 4→0, non-standard year/programme/level 4/5/3→0, invalid target 5→0. Rows 364 → 346.
* 13 NaN cells remain in imputable fields (semester averages, attendance…). They are imputed **only inside the training folds**, and each estimated cell is flagged in `docs/exports/analysis_ready_feature_matrix_with_imputation_flags.csv`. The final matrix is asserted to have **0 NaN and 0 Inf**.

## 4. Feature engineering
Ten engineered indicators, each justified in the notebook: pass rate, fail rate, credit-completion rate, credit gap, semester change (temporal trend), weakest semester, core-fail flag, reassessment rate, repeat flag, low-attendance flag. **Excluded:** names, IDs, gender, age, fees balance (sensitive/arbitrary), the label, and post-decision fields (`decision_recorded_at`, `ingestion_batch`, `notes`, `source_system`).

## 5. Models, tuning and evaluation
* Split: 5-fold `StratifiedGroupKFold` on `student_id`; one fold (≈20 % of students, 69 rows) is the **untouched hold-out**; all rows of a student stay together. A temporal split was not feasible (only 15 rows belong to 2024/2025) – documented.
* Compared: two baselines + Logistic Regression, Random Forest, Extra Trees, HistGradientBoosting and SVM (RBF); GridSearchCV / RandomizedSearchCV with the same grouped CV; metric = macro-F1.
* CV macro-F1: SVM 0.931, Extra Trees 0.931, Random Forest 0.931, HistGB 0.925, Logistic Regression 0.661, baselines 0.30–0.33. Over-fitting gap (train − CV): ET −0.001, SVM 0.013, HistGB 0.075, LR 0.135.
* Selection rule fixed in advance: top CV tier, then smallest over-fitting gap → **Extra Trees** (`max_depth=2, min_samples_leaf=3, n_estimators=200`).
* Hold-out (evaluated once): accuracy = balanced accuracy = macro-F1 = 1.00 on 58 PROMOTED / 4 REPEAT / 7 REVIEW. **This must be read carefully** (see `MODEL_RISK_AND_LIMITATIONS.md`): the historical labels are synthetic and rule-like, and there are only 11 minority cases.
* New students: 8 scored, 2 NOT_SCORED (NEW003 missing semester 2/annual average; NEW010 passed + failed ≠ registered). NEW004 is scored with a warning (programme not in training data).

## 6. Deployment design and regulatory safeguards
* Workflow enforced in the backend (not only in HTML): Lecturer DRAFT → SUBMITTED (read-only) → HoD FORWARDED (to both Registrar and Administrator) → Registrar/Admin run model **only on complete HoD-forwarded records** → Registrar CONFIRMED → Administrator APPROVED + published. A database CHECK makes it impossible to store an approval without a confirmation.
* The model never fills official values: missing semester average, attendance, marks or credits → prediction blocked with a precise reason (also for batches).
* Every prediction stores input snapshot, SHA-256 hash, features, scores, model version, run time, reviewer notes and publication status. Marks, registrations or summaries changing marks earlier predictions **STALE**; confirmation/approval re-checks the hash.
* Students see only a holding message until publication, and then only their own marks and decision.

## 7. Security
Password hashing (scrypt/PBKDF2), account lock-out, forced password change for new accounts, session rotation on login, idle timeout, CSRF protection, role checks on every route (403 + audit), restricted DB account, parameterised SQL, security headers (CSP, no framing), secrets in `.env`, append-only audit log written on its own connection so denials survive rollbacks, mark-change history table.

## 8. Limitations
Synthetic labels; small minority classes; one dominant academic year; imputation of 13 cells; scores not calibrated; no real SSO/email; demo-grade HTTPS handling (set `COOKIE_SECURE=1` behind HTTPS). Details in `MODEL_RISK_AND_LIMITATIONS.md`.
