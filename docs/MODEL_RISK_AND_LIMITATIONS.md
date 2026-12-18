# Model risk and limitations report

## What the model is (and is not)
* A classifier trained on **synthetic historical labels** (PROMOTED / REPEAT / REVIEW). It is **not** a statement of academic regulations and **never enacts** a decision.
* Output = three **model scores** that sum to 1. They are *not calibrated probabilities*; a score of 0.8 does not mean an 80 % chance.
* Human controls are mandatory: HoD verifies marks → Registrar confirms → Administrator approves with a written justification. The Administrator may publish a different outcome than the model suggests, but must justify it.

## Key risks and how the system handles them
| Risk | Evidence / reason | Mitigation in the system |
|---|---|---|
| **Over-optimistic metrics** | Hold-out macro-F1 = 1.00, but the test set has only 4 REPEAT and 7 REVIEW cases; the bootstrap interval is degenerate [1, 1]; four different models reach ≈0.93 CV macro-F1, which suggests the synthetic labels follow a simple rule (failed modules, averages, credits) | Reported honestly; CV (0.931 ± 0.031) is the better estimate; drift monitoring; mandatory human review |
| **Minority-class errors** | REVIEW/REPEAT are rare; a REVIEW student predicted as PROMOTED would be the most harmful error | `class_weight="balanced"`; macro-F1 as selection metric; Registrar must check every case; “low separation” warning if max score < 0.6 |
| **Leakage** | `decision_recorded_at`, `notes`, `ingestion_batch`, IDs, names, label | Explicitly excluded (asserted in the notebook); student-grouped splits; imputers fitted in training folds only |
| **Fairness / privacy** | Gender, age and fees balance are sensitive and unnecessary | Not used as predictors; gender read from the raw table **only** for an audit of accuracy by group (tiny groups → no firm conclusion); programme *is* a predictor and is monitored per programme |
| **Imputation of academic data** | 13 NaN cells in training inputs | Imputed in training folds only, flagged per record. In the **live** system missing official values are never imputed – the prediction is blocked |
| **Unseen programme / new curriculum** | Model knows 5 programmes | New programmes are scored with a warning (or not at all in the web app, which restricts programmes) |
| **Distribution drift** | Cohorts change | Admin → *Model & monitoring* compares live inputs with training statistics (z-score of the mean, |z| > 3 flags) |
| **Tampered / missing model file** | Pickle-based files can run code when loaded | SHA-256 verified against metadata before loading, schema check, smoke test; missing file → predictions blocked with a clear error |
| **Stale recommendations** | Marks or registrations may change after a run | Predictions become STALE and cannot be confirmed/approved; hash re-checked at confirmation and approval |
| **Automation bias** | Staff may trust the number | UI wording: “advisory”, no “auto-promotion” text; Registrar must record evidence; Administrator must justify the final decision |

## Limitations
1. Two academic years only; one is tiny (15 rows), so temporal validation was impossible.
2. 346 clean rows; 69-row hold-out; confidence intervals are wide in reality.
3. Labels are synthetic; real regulations may use rules the data does not show.
4. The deployed feature set requires 10-module annual loads (credits 12 each) to resemble the training data; different curricula need re-validation before use.
5. Student appeals/corrections are a **process** the college must provide (Registrar office); the system tells students they may request a correction.
6. Retention: the live audit and prediction history should follow the college's retention policy (e.g. keep for the legal academic-record period, then archive/anonymise).

## Retraining and change control
Offline only (`python scripts/export_model.py`): review metrics → bump `model_version` → deploy file + metadata together → restart (start-up validation). Old predictions keep the model version they were produced with.
