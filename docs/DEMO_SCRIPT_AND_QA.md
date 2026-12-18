# Demo script (19 December) + questions to prepare

Order required by the brief (section 10). Say the **bold** lines in your own words; keep it simple.

## Before you start (5 min)
XAMPP MySQL running · `.venv` active · `python scripts/init_db.py --reset` then `--seed-demo` (fresh demo data) · `python run.py` · VS Code with the notebook open · browser tabs ready (use separate browser profiles or private windows for different roles).

## 1. Training database and raw errors (2 min)
* Open phpMyAdmin / MySQL: **“This is the supplied training database `student_promotion_lo2_lab`. The raw tables are untouched – the data is text on purpose, so you can see the errors.”**
* Show a few dirty rows: `88,5`, `N/A`, `75,0%`, duplicate IDs, `Promote`/`PASS` labels, `2026/2025`.

## 2. Notebook (6 min) – *Run All* or scroll the executed one
* §1 connection + schema validation · §2–3 issue register, **quarantine** table, before/after chart (“364 → 346 rows; every issue count goes to 0; 35 rows quarantined, never guessed”).
* §4 features: “ten engineered features, each with a reason; names, IDs, gender, fees, label and post-decision dates are excluded.”
* §5–6 splits kept per student; 5 models + 2 baselines; tuning; learning curves; over-fitting gap table.
* §7 **evaluated once** on the hold-out; confusion matrix; **say clearly:** “the result is perfect because the synthetic labels are rule-like and the test set has only 11 minority cases – so I trust the cross-validation (0.93) more and I keep a human in the loop.”
* §8 new students: 8 scored, 2 **NOT_SCORED** (missing semester 2; passed + failed ≠ registered).
* §9 **reload the joblib** → identical predictions, no NaN/Inf.

## 3. Web platform – full workflow (12 min)
1. **HoD (`hod_it`)**: create a module, assign `lecturer2` (“only the HoD creates modules; a lecturer’s request is rejected with 403”).
2. **Student (`26rp00010`)**: register → *Register all compulsory*. Try duplicate → refused. (Optionally: Registrar creates a *new* student first.)
3. **Lecturer (`lecturer1`)**: open a module, type CAT 45 (red) → fix → live final → **Save draft** → **Submit** → fields read-only.
4. **HoD**: *Review marks* → select → tick “verified against official mark sheets” → **Forward** (forwarding a DRAFT is refused). Show **Return with reason**.
   *Tip – fastest full flow:* register `26rp00010` for all modules (step 2), then enter marks as `lecturer1` (4 modules), `lecturer2` (3) and `lecturer3` (3), then forward as `hod_it`, add the semester summary as Registrar, and run the prediction. If time is short, show the first module live and use the pre-loaded students (`26rp00009`, `26rp00004`) for the prediction/approval part.
5. **Registrar**: student page → semester summary → *Predictions & review* → **Select all READY → Run selected** (show a BLOCKED student with exact reason, e.g. attendance missing).
6. Open prediction → show inputs, engineered features, scores (“not calibrated probabilities”), timeline → **Confirm** with evidence.
7. **Administrator**: try to approve an **unconfirmed** prediction → refused (“even if I ran it”). Approve the confirmed one with a justification → **published**.
8. **Student (`26rp00003` or the one you just published)**: sees marks and status; another student only sees the holding message.
9. **Unauthorized attempt**: signed in as student, open `/admin/` → **403**; show the denied row in **Audit logs**.
10. **Stale demo**: HoD returns a mark for a student with a CONFIRMED prediction → status STALE → approval refused.
11. Close: “A model recommendation cannot replace the academic regulations: it is trained on synthetic labels, it can be wrong, scores are not probabilities, and the college’s rules and people decide. That is why the Registrar must confirm and the Administrator must justify.”

## Likely questions – short answers
* **Why two databases?** The training DB contains deliberately dirty data and must never hold live marks or passwords; the deployment DB has constraints, a restricted account and audit logs.
* **How do you avoid leakage?** Student-grouped splits; imputers fitted only in training folds; label, IDs, names, post-decision fields excluded; test set used once.
* **Why is test accuracy 100 %?** Small test set (69 rows, 11 minority) + rule-like synthetic labels. CV macro-F1 is 0.93 ± 0.03; I report both and do not claim the model is perfect.
* **Why Extra Trees?** Selection rule decided in advance: best CV tier, then the smallest train–CV gap; SVM/RF/ET tie at 0.931, ET had gap −0.001.
* **What if marks change after a prediction?** All unapproved predictions become STALE; confirmation/approval re-check the input hash.
* **What if the model file is missing or modified?** Start-up check (SHA-256, schema, smoke test) fails → app runs but predictions are blocked with a clear message.
* **How do you handle missing data live?** Never imputed; the Registrar/Admin get a specific missing-field message and no recommendation is issued.
* **Who can see what?** Role checks in every backend route (403); students only see their own published data.
* **Fairness?** Gender/age/fees not used; accuracy by group is audited; groups are tiny so no firm claim; programme is monitored.
* **Retraining?** Offline with `python scripts/export_model.py`, review metrics, bump version, redeploy; never inside the app.
* **How do you detect drift?** *Model & monitoring* compares live feature means with training means (z-score).
* **Why Flask / MySQL (not SQLite)?** Brief requires MySQL; Flask keeps the code small and testable; PyMySQL with parameterised queries.
* **Passwords and sessions?** Hashed (scrypt/PBKDF2), lock-out after 5 failures, forced change for new accounts, session rotation, idle timeout, CSRF tokens.
