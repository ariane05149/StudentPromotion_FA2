# %% [markdown]
# ## 4. Data transformation and feature engineering (rubric: transformation, feature engineering)
# ### 4.1 What is allowed as a model input – and what is not
# Names, IDs, gender, age, fees balance (sensitive / arbitrary), the **label**, and **post-decision** fields
# (`decision_recorded_at`, `ingestion_batch`, `notes`, `source_system`) are **excluded** from the predictors.

# %%
import inspect
from ml import features as F
from ml.features import (INPUT_COLUMNS, NUMERIC_INPUTS, CATEGORICAL_INPUTS, ENGINEERED_COLUMNS, MODEL_NUMERIC, MODEL_CATEGORICAL,
                         EXCLUDED_FROM_MODEL, engineer_features, validate_input)
print("Model inputs (original):", INPUT_COLUMNS)
print("Engineered:", ENGINEERED_COLUMNS)
print("EXCLUDED from prediction inputs:", EXCLUDED_FROM_MODEL)
assert not (set(EXCLUDED_FROM_MODEL) & set(INPUT_COLUMNS + ENGINEERED_COLUMNS)), "leakage / sensitive column found in the inputs!"
print(inspect.getsource(F.engineer_features))

# %% [markdown]
# ### 4.2 Why each engineered feature exists (justification)

# %%
justification = pd.DataFrame([
 ("pass_rate", "passed ÷ registered modules", "Share of modules passed – scale-free, comparable between students."),
 ("fail_rate", "failed ÷ registered modules", "Direct signal of academic difficulty (more failures → higher repeat risk)."),
 ("credit_completion_rate", "earned ÷ registered credits", "Credit-based progress; regulations are usually written in credits."),
 ("credit_gap", "registered − earned credits", "Number of credits still missing (carry-over burden)."),
 ("semester_change", "semester 2 − semester 1 average", "Temporal trend: improving or declining during the year."),
 ("semester_min", "min(semester 1, semester 2)", "Weakest semester; one very bad semester can matter even if the mean is fine."),
 ("core_fail_flag", "1 if any core module failed", "Core modules are usually compulsory for progression."),
 ("reassessment_rate", "reassessment modules ÷ registered", "How often the student needed a second attempt."),
 ("repeat_flag", "1 if previous repeats > 0", "History of repeating a year."),
 ("low_attendance_flag", "1 if attendance < 75 %", "Common attendance threshold; simple, auditable cut-off."),
], columns=["feature", "formula", "justification"])
display(justification)

# %% [markdown]
# ### 4.3 Analysis table, leakage audit and visual summaries

# %%
X_all = clean_sy[INPUT_COLUMNS].copy(); y_all = clean_sy.promotion_decision.copy(); g_all = clean_sy.student_id.copy()
E_all = engineer_features(X_all)
print("Class distribution (clean):", y_all.value_counts().to_dict(), "| students:", g_all.nunique(), "| rows:", len(y_all))
from sklearn.feature_selection import mutual_info_classif
mi = pd.Series(mutual_info_classif(E_all[MODEL_NUMERIC].fillna(E_all[MODEL_NUMERIC].median()), y_all, random_state=0), index=MODEL_NUMERIC).sort_values(ascending=False)
fig, ax = plt.subplots(1, 2, figsize=(13, 4.4))
ax[0].barh(mi.index[::-1], mi.values[::-1], color=NAVY); ax[0].set_title("Leakage audit: information each input shares with the label")
sns.heatmap(E_all[MODEL_NUMERIC].corr(), ax=ax[1], cmap=sns.diverging_palette(250, 85, as_cmap=True), center=0, cbar_kws={"shrink": .7}, xticklabels=True, yticklabels=False)
ax[1].set_title("Correlation between inputs")
savefig("03_leakage_and_correlation")
print("No single feature is a copy of the label (see MI values above); `decision_recorded_at` and the label itself are excluded.")
fig, axs = plt.subplots(2, 4, figsize=(15, 6))
for a, col in zip(axs.ravel(), ["annual_avg", "attendance", "pass_rate", "credit_completion_rate", "semester_change", "failed_modules", "reassessment_modules", "previous_repeats"]):
    sns.boxplot(data=pd.concat([E_all[col], y_all], axis=1), x="promotion_decision", y=col, ax=a, palette=[GOLD, NAVY, SLATE], order=["PROMOTED", "REVIEW", "REPEAT"]); a.set_xlabel("")
fig.suptitle("Key inputs by historical label", color=NAVY, fontweight="bold"); savefig("04_features_by_class")

# %% [markdown]
# ### 4.4 Transformation pipeline (impute → scale → encode) – fitted ONLY on training data
# * numeric: median imputer (fitted in the training fold only) → StandardScaler
# * categorical (`programme`): most-frequent imputer → one-hot (unknown categories ignored)
# * feature engineering is the first step *inside* the pipeline, so the saved model accepts the raw inputs.

# %%
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler, OneHotEncoder, FunctionTransformer
def make_preprocessor():
    num = Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())])
    cat = Pipeline([("impute", SimpleImputer(strategy="most_frequent")), ("onehot", OneHotEncoder(handle_unknown="ignore"))])
    return ColumnTransformer([("num", num, MODEL_NUMERIC), ("cat", cat, MODEL_CATEGORICAL)])
def make_pipeline(clf):
    return Pipeline([("engineer", FunctionTransformer(engineer_features, validate=False)), ("prep", make_preprocessor()), ("model", clf)])

# %% [markdown]
# ## 5. Training / validation / test strategy (rubric: reproducible, no leakage)
# * **Group-aware**: all rows of the same student stay in the same split (`StratifiedGroupKFold` on `student_id`).
# * 20 % of students are set aside as an **untouched hold-out test set**; it is used **once**, at the very end.
# * Model selection uses **5-fold cross-validation inside the training set** (also group-aware and stratified).
# * Temporal testing: only 15 of the clean rows belong to 2024/2025 (the rest are 2025/2026), so a temporal split would
#   give a meaningless test set. This limitation is documented; the group split is used instead.

# %%
from sklearn.model_selection import StratifiedGroupKFold
SEED = 42
outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
tr_idx, te_idx = next(outer.split(X_all, y_all, g_all))
X_tr, X_te = X_all.iloc[tr_idx], X_all.iloc[te_idx]; y_tr, y_te = y_all.iloc[tr_idx], y_all.iloc[te_idx]; g_tr, g_te = g_all.iloc[tr_idx], g_all.iloc[te_idx]
assert set(g_tr).isdisjoint(set(g_te)), "same student in train and test!"
split_tbl = pd.DataFrame({"train": y_tr.value_counts(), "hold-out test": y_te.value_counts()}).fillna(0).astype(int)
split_tbl.loc["TOTAL"] = split_tbl.sum(); display(split_tbl)
print("Students: train", g_tr.nunique(), "| test", g_te.nunique(), "→ no overlap ✔")

# %% [markdown]
# ### 5.1 Analysis-ready feature matrix: zero NaN / Inf + per-record imputation flags
# The imputer is **fitted on the training rows only**, then applied to both parts. Every estimated cell is flagged and exported.

# %%
E_tr, E_te = engineer_features(X_tr), engineer_features(X_te)
imputer = SimpleImputer(strategy="median").fit(E_tr[MODEL_NUMERIC])
def complete(E):
    flags = E[MODEL_NUMERIC].isna().add_suffix("__estimated").astype(int)
    filled = pd.DataFrame(imputer.transform(E[MODEL_NUMERIC]), columns=MODEL_NUMERIC, index=E.index)
    return filled, flags
F_tr, fl_tr = complete(E_tr); F_te, fl_te = complete(E_te)
matrix = pd.concat([
    pd.concat([clean_sy.loc[tr_idx, ["raw_id", "student_id"]].assign(split="train"), clean_sy.loc[tr_idx, "programme"].rename("programme"), F_tr, fl_tr, y_tr.rename("label")], axis=1),
    pd.concat([clean_sy.loc[te_idx, ["raw_id", "student_id"]].assign(split="test"), clean_sy.loc[te_idx, "programme"].rename("programme"), F_te, fl_te, y_te.rename("label")], axis=1)])
num_matrix = matrix[MODEL_NUMERIC]
assert num_matrix.notna().all().all() and np.isfinite(num_matrix.to_numpy(float)).all(), "NaN/Inf in the analysis-ready matrix"
print(f"✔ Analysis-ready feature matrix: {matrix.shape[0]} rows × {len(MODEL_NUMERIC)} numeric features – NaN cells: {int(num_matrix.isna().sum().sum())}, Inf cells: {int(np.isinf(num_matrix.to_numpy(float)).sum())}")
est = matrix.filter(like="__estimated").sum(); est = est[est > 0]
print("Estimated (imputed) cells by feature:"); display(est.rename("cells").to_frame())
EXPORT = ROOT / "docs" / "exports"; EXPORT.mkdir(parents=True, exist_ok=True)
matrix.to_csv(EXPORT / "analysis_ready_feature_matrix_with_imputation_flags.csv", index=False)
matrix.to_sql("analysis_ready_feature_matrix", engine, if_exists="replace", index=False)

# %% [markdown]
# ## 6. Model development: baselines, 5 classifiers, cross-validation and tuning (rubric: models, tuning, over/under-fitting)
# Compared: **two baselines** (most-frequent, stratified-random) and **five** classifiers –
# Logistic Regression, Random Forest, Extra Trees, HistGradientBoosting, SVM (RBF).
# Selection metric = **macro-F1** (the data is imbalanced: PROMOTED ≫ REVIEW/REPEAT, so accuracy alone would be misleading).
# Overfitting is controlled with regularization (`C`, `l2_regularization`), tree depth, minimum leaf size.

# %%
import time
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.svm import SVC
from sklearn.model_selection import GridSearchCV, RandomizedSearchCV, cross_validate
cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=7)
SPECS = {
 "Logistic Regression": (LogisticRegression(max_iter=3000, class_weight="balanced"), {"model__C": [0.01, 0.1, 1, 10, 100]}, "grid"),
 "Random Forest": (RandomForestClassifier(class_weight="balanced_subsample", random_state=SEED, n_jobs=-1),
                   {"model__n_estimators": [100, 200, 300], "model__max_depth": [2, 3, 5, 8, None], "model__min_samples_leaf": [1, 3, 5, 10], "model__max_features": ["sqrt", 0.5]}, "random"),
 "Extra Trees": (ExtraTreesClassifier(class_weight="balanced_subsample", random_state=SEED, n_jobs=-1),
                 {"model__n_estimators": [100, 200, 300], "model__max_depth": [2, 3, 5, 8, None], "model__min_samples_leaf": [1, 3, 5, 10], "model__max_features": ["sqrt", 0.5]}, "random"),
 "HistGradientBoosting": (HistGradientBoostingClassifier(class_weight="balanced", random_state=SEED),
                          {"model__learning_rate": [0.03, 0.1, 0.2], "model__max_depth": [2, 3, 5], "model__min_samples_leaf": [5, 10, 20], "model__l2_regularization": [0, 1, 10], "model__max_iter": [60, 120, 200]}, "random"),
 "SVM (RBF)": (SVC(class_weight="balanced", probability=True, random_state=SEED), {"model__C": [0.3, 1, 3, 10], "model__gamma": ["scale", 0.01, 0.1]}, "grid"),
}
rows, fitted = [], {}
# baselines (cross-validated the same way)
for name, strat in [("Baseline: most frequent", "most_frequent"), ("Baseline: stratified random", "stratified")]:
    r = cross_validate(make_pipeline(DummyClassifier(strategy=strat, random_state=SEED)), X_tr, y_tr, groups=g_tr, cv=cv, scoring=["f1_macro", "balanced_accuracy"], return_train_score=True)
    rows.append(dict(model=name, best_params="-", train_macroF1=r["train_f1_macro"].mean(), cv_macroF1=r["test_f1_macro"].mean(), cv_macroF1_std=r["test_f1_macro"].std(), cv_balanced_acc=r["test_balanced_accuracy"].mean(), fit_seconds=0))
for name, (clf, grid, kind) in SPECS.items():
    t0 = time.time()
    Search = GridSearchCV if kind == "grid" else RandomizedSearchCV
    kw = {} if kind == "grid" else {"n_iter": 14, "random_state": SEED}
    s = Search(make_pipeline(clf), grid, scoring={"f1_macro": "f1_macro", "bal": "balanced_accuracy"}, refit="f1_macro", cv=cv, return_train_score=True, n_jobs=-1, **kw)
    s.fit(X_tr, y_tr, groups=g_tr); fitted[name] = s; i = s.best_index_
    rows.append(dict(model=name, best_params={k.replace("model__", ""): v for k, v in s.best_params_.items()}, train_macroF1=s.cv_results_["mean_train_f1_macro"][i],
                     cv_macroF1=s.cv_results_["mean_test_f1_macro"][i], cv_macroF1_std=s.cv_results_["std_test_f1_macro"][i], cv_balanced_acc=s.cv_results_["mean_test_bal"][i], fit_seconds=round(time.time() - t0, 1)))
    print(f"{name:22s} CV macro-F1 = {rows[-1]['cv_macroF1']:.3f} ± {rows[-1]['cv_macroF1_std']:.3f}   ({rows[-1]['fit_seconds']} s)")
comparison = pd.DataFrame(rows); comparison["overfit_gap (train − CV)"] = comparison.train_macroF1 - comparison.cv_macroF1
comparison = comparison.sort_values("cv_macroF1", ascending=False).reset_index(drop=True); display(comparison.round(3))

# %% [markdown]
# ### 6.1 Comparison plot and over/under-fitting diagnosis
# *Training score far above CV score → overfitting. Both low → underfitting. Baselines show what “no skill” looks like.*

# %%
fig, ax = plt.subplots(1, 2, figsize=(14, 4.6))
c2 = comparison.iloc[::-1]; y = np.arange(len(c2))
ax[0].barh(y + .2, c2.train_macroF1, .38, color=GOLD, label="training macro-F1"); ax[0].barh(y - .2, c2.cv_macroF1, .38, xerr=c2.cv_macroF1_std, color=NAVY, label="CV macro-F1")
ax[0].set_yticks(y); ax[0].set_yticklabels(c2.model); ax[0].set_xlim(0, 1.05); ax[0].legend(loc="lower right"); ax[0].set_title("Model comparison (training set, 5-fold grouped CV)")
ax[1].barh(c2.model, c2["overfit_gap (train − CV)"], color=[RED if v > .15 else TEAL for v in c2["overfit_gap (train − CV)"]]); ax[1].set_title("Overfitting gap (train − CV macro-F1)"); ax[1].axvline(0.15, color=SLATE, ls="--")
savefig("05_model_comparison")
# Selection rule (decided BEFORE looking at the test set): highest CV macro-F1; if models are within 0.005 of each other,
# prefer the smallest train-minus-CV gap (least overfitting), then the lowest CV standard deviation.
tuned = comparison[~comparison.model.str.startswith("Baseline")].copy()
tuned["tier"] = (tuned.cv_macroF1.max() - tuned.cv_macroF1 > 0.005).astype(int)
tuned = tuned.sort_values(["tier", "overfit_gap (train − CV)", "cv_macroF1_std"]).reset_index(drop=True)
best_name = tuned.iloc[0].model; print("Selected model:", best_name, "(top CV macro-F1 tier, smallest overfitting gap)")

# %%
# Learning curves of the selected model and of Logistic Regression + validation curve over tree depth
from sklearn.model_selection import learning_curve, validation_curve
fig, ax = plt.subplots(1, 3, figsize=(16, 4.3))
for a, nm in zip(ax[:2], [best_name, "Logistic Regression"] if best_name != "Logistic Regression" else [best_name, "Random Forest"]):
    sizes, trs, vas = learning_curve(fitted[nm].best_estimator_, X_tr, y_tr, groups=g_tr, cv=cv, scoring="f1_macro", train_sizes=np.linspace(.25, 1, 5), n_jobs=-1)
    a.plot(sizes, trs.mean(1), "o-", color=GOLD, label="training"); a.plot(sizes, vas.mean(1), "o-", color=NAVY, label="validation")
    a.fill_between(sizes, vas.mean(1) - vas.std(1), vas.mean(1) + vas.std(1), color=NAVY, alpha=.12); a.set_title(f"Learning curve – {nm}"); a.set_xlabel("training rows"); a.set_ylabel("macro-F1"); a.legend()
depths = [1, 2, 3, 5, 8, 12]
rf_best = fitted["Random Forest"].best_estimator_
tr_s, va_s = validation_curve(rf_best, X_tr, y_tr, param_name="model__max_depth", param_range=depths, groups=g_tr, cv=cv, scoring="f1_macro", n_jobs=-1)
ax[2].plot(depths, tr_s.mean(1), "o-", color=GOLD, label="training"); ax[2].plot(depths, va_s.mean(1), "o-", color=NAVY, label="validation"); ax[2].set_title("Random Forest: depth vs macro-F1"); ax[2].set_xlabel("max_depth (1 = underfit, large = overfit risk)"); ax[2].legend()
savefig("06_learning_and_validation_curves")

# %% [markdown]
# **Reading the curves.** Where the training and validation lines meet at a high level the model has enough data and is not memorising;
# a wide gap means overfitting; two low lines mean underfitting. The depth curve shows the same for the Random Forest: very shallow trees are weaker (underfit),
# very deep ones add nothing on validation data while the training score keeps rising (overfit).

# %% [markdown]
# ## 7. One-time evaluation on the untouched hold-out set (rubric: held-out evaluation, error analysis)
# The model selected above is evaluated **exactly once** on the 20 % hold-out students.

# %%
from sklearn.metrics import confusion_matrix, classification_report, f1_score, balanced_accuracy_score, accuracy_score
final_model = fitted[best_name].best_estimator_
CLASSES = list(final_model.classes_)
_test_evaluations = 0
def evaluate_once():
    global _test_evaluations
    assert _test_evaluations == 0, "The hold-out set may only be used ONCE"
    _test_evaluations += 1
    return final_model.predict(X_te), final_model.predict_proba(X_te)
y_pred, y_proba = evaluate_once()
cm = confusion_matrix(y_te, y_pred, labels=CLASSES)
rep = pd.DataFrame(classification_report(y_te, y_pred, labels=CLASSES, output_dict=True, zero_division=0)).T
metrics = {"accuracy": accuracy_score(y_te, y_pred), "balanced_accuracy": balanced_accuracy_score(y_te, y_pred), "macro_f1": f1_score(y_te, y_pred, average="macro", labels=CLASSES),
           "weighted_f1": f1_score(y_te, y_pred, average="weighted"), "n_test": int(len(y_te)), "support": {c: int((y_te == c).sum()) for c in CLASSES}}
print(f"Selected model: {best_name}\n"); print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in metrics.items()}); display(rep.round(3))
fig, ax = plt.subplots(1, 2, figsize=(12, 4.4))
sns.heatmap(cm, annot=True, fmt="d", cmap=sns.light_palette(NAVY, as_cmap=True), xticklabels=CLASSES, yticklabels=CLASSES, ax=ax[0], cbar=False); ax[0].set_xlabel("predicted"); ax[0].set_ylabel("actual (historical label)"); ax[0].set_title("Confusion matrix – hold-out test")
pc = rep.loc[CLASSES, ["precision", "recall", "f1-score"]]; pc.plot.bar(ax=ax[1], color=[NAVY, GOLD, SLATE], rot=0); ax[1].set_ylim(0, 1.18); ax[1].legend(loc="upper center", ncol=3, frameon=False); ax[1].set_title("Per-class precision / recall / F1")
savefig("07_final_test_report")

# %%
# Uncertainty: the test set is small, so we bootstrap the macro-F1 (1000 resamples of the test students)
rng = np.random.default_rng(SEED); yt = y_te.to_numpy(); yp = np.asarray(y_pred)
boots = [f1_score(yt[idx], yp[idx], average="macro", labels=CLASSES) for idx in (rng.integers(0, len(yt), len(yt)) for _ in range(1000))]
lo, hi = np.percentile(boots, [2.5, 97.5]); metrics["macro_f1_ci95"] = [round(lo, 3), round(hi, 3)]
print(f"Macro-F1 {metrics['macro_f1']:.3f}  (95 % bootstrap interval {lo:.3f} – {hi:.3f})  → with this few minority cases, treat single numbers with care.")
errors = X_te.assign(actual=y_te, predicted=y_pred, student_id=g_te)[y_te.to_numpy() != np.asarray(y_pred)]
print(f"Misclassified hold-out records: {len(errors)} of {len(y_te)}"); display(errors)

# %% [markdown]
# > **Be careful with a perfect score.** A hold-out macro-F1 close to 1.0 on only a handful of REPEAT/REVIEW students is **not proof the model is safe**.
# > The historical labels are *synthetic* and look rule-driven (failed modules, annual average, credits), so several different models learn the same rule easily –
# > that is why Random Forest, Extra Trees, SVM and HistGradientBoosting all score alike in cross-validation, while the baselines and the linear model do not.
# > The bootstrap interval below, the tiny test support (4 REPEAT, 7 REVIEW) and the monitoring plan are the honest way to read this result.

# %% [markdown]
# ### 7.1 Error analysis, fairness, leakage and limitations
# * **Minority classes.** Look at the REPEAT and REVIEW recall above: these classes have the fewest examples, so each mistake moves the score a lot.
#   A REVIEW record that is predicted PROMOTED would be the most harmful error – which is why every prediction needs human confirmation.
# * **Fairness audit.** Gender, age and fees are **not** model inputs. We still check whether accuracy differs between groups (gender read from the raw table for *audit only*).
# * **Leakage.** No label, ID, name, post-decision timestamp or fee field is used; group-aware splits keep a student out of both train and test.
# * **Limits.** Labels are synthetic historical labels (not regulations); the data has 2 academic years of which one is tiny; the model is advisory.

# %%
aud = X_te.assign(actual=y_te, pred=y_pred, correct=(y_te.to_numpy() == np.asarray(y_pred)), raw_id=clean_sy.loc[te_idx, "raw_id"].values)
gender_map = raw_sy.set_index("raw_id").gender.astype(str).str.strip().str.upper().str[0].replace({"N": "?", "U": "?"})
aud["gender (audit only)"] = aud.raw_id.map(gender_map)
fair_g = aud.groupby("gender (audit only)").agg(n=("correct", "size"), accuracy=("correct", "mean")).round(3)
fair_p = aud.groupby("programme").agg(n=("correct", "size"), accuracy=("correct", "mean")).round(3)
display(fair_g); display(fair_p)
print("Groups with very small n are not statistically meaningful – differences must be interpreted with care and monitored after deployment.")

# %%
from sklearn.inspection import permutation_importance
pi = permutation_importance(final_model, X_tr, y_tr, scoring="f1_macro", n_repeats=8, random_state=SEED, n_jobs=-1)
imp = pd.Series(pi.importances_mean, index=INPUT_COLUMNS).sort_values()
fig, ax = plt.subplots(figsize=(7, 4.2)); ax.barh(imp.index, imp.values, color=NAVY); ax.set_title("What drives the model? (permutation importance, training data)")
savefig("08_permutation_importance")

# %% [markdown]
# ## 8. Predictions for completely new, unlabeled students (rubric: new samples)
# 4 students come from `student_prediction_samples` in MySQL; 6 more synthetic students were added for this notebook.
# Mandatory inputs are **never imputed** for new cases: if anything is missing or inconsistent the result is **NOT_SCORED** with a reason.
# **Scores are model scores, not calibrated probabilities** – the output is advisory only.

# %%
from ml.service import ModelService
extra = pd.DataFrame([
 ("NEW005", "Mechanical Engineering", 7, 58, 55, 56.5, 10, 7, 3, 120, 84, 70, 1, 2, 0),
 ("NEW006", "Electrical Engineering", 5, 71, 74, 72.5, 10, 10, 0, 120, 120, 88, 0, 0, 0),
 ("NEW007", "Information Technology", 6, 50, 48, 49, 10, 6, 4, 120, 72, 66, 2, 3, 1),
 ("NEW008", "Civil Engineering", 6, 68, 65, 66.5, 10, 8, 2, 120, 96, 79, 0, 1, 0),
 ("NEW009", "Software Engineering", 7, 62, 60, 61, 10, 7, 3, 120, 84, 55, 1, 2, 1),
 ("NEW010", "Mechanical Engineering", 6, 66, 64, 65, 10, 7, 4, 120, 84, 80, 0, 1, 0),   # inconsistent: 7 + 4 ≠ 10 → must be blocked
], columns=samples_raw.columns)
new_students = pd.concat([samples_raw, extra], ignore_index=True)
display(new_students)

# %%
# --- save the fitted pipeline + metadata (section 9) happens next; first we need the service, so we save first
MODELS = ROOT / "models"; MODELS.mkdir(exist_ok=True)
MODEL_FILE, META_FILE = MODELS / "promotion_model.joblib", MODELS / "promotion_model_metadata.json"
joblib.dump(final_model, MODEL_FILE, compress=3)
digest = hashlib.sha256(MODEL_FILE.read_bytes()).hexdigest()
ref_row = X_tr.iloc[[int(np.argmax((y_tr == "PROMOTED").to_numpy()))]].iloc[0].to_dict()
ref_row = {k: (v.item() if hasattr(v, "item") else v) for k, v in ref_row.items()}
reference_stats = {c: {"mean": round(float(E_all[c].mean()), 4), "std": round(float(E_all[c].std()), 4), "min": round(float(E_all[c].min()), 4), "max": round(float(E_all[c].max()), 4)} for c in ["semester_1_avg", "semester_2_avg", "annual_avg", "attendance", "pass_rate", "credit_completion_rate", "failed_modules", "previous_repeats"]}
meta = {
  "model_version": "1.0.0", "algorithm": best_name, "estimator": repr(final_model.named_steps["model"]), "best_params": comparison[comparison.model == best_name].best_params.iloc[0],
  "trained_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "evaluation_date": dt.date.today().isoformat(),
  "scikit_learn": sklearn.__version__, "python": platform.python_version(), "random_seed": SEED,
  "feature_schema": {"input_columns": INPUT_COLUMNS, "numeric_inputs": NUMERIC_INPUTS, "categorical_inputs": CATEGORICAL_INPUTS, "engineered": ENGINEERED_COLUMNS, "excluded": EXCLUDED_FROM_MODEL},
  "classes": CLASSES, "training_rows": int(len(X_tr)), "test_rows": int(len(X_te)), "label_distribution_train": y_tr.value_counts().to_dict(),
  "test_metrics": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in metrics.items()},
  "per_class_test": {c: {k: round(float(rep.loc[c, k]), 4) for k in ["precision", "recall", "f1-score"]} | {"support": int(rep.loc[c, "support"])} for c in CLASSES},
  "cv_macro_f1": round(float(comparison[comparison.model == best_name].cv_macroF1.iloc[0]), 4),
  "reference_statistics": reference_stats, "artifact_file": MODEL_FILE.name, "artifact_sha256": digest,
  "smoke_test": {"input": ref_row, "expected_label": str(final_model.predict(pd.DataFrame([ref_row])[INPUT_COLUMNS])[0])},
  "advisory_notice": "Scores are model scores, not calibrated probabilities. Labels are synthetic historical labels, not institutional regulations. Human verification is mandatory.",
}
META_FILE.write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
print("Saved:", MODEL_FILE.name, f"({MODEL_FILE.stat().st_size/1024:.0f} KB)", "| sha256", digest[:16], "…"); print("Saved:", META_FILE.name)

# %% [markdown]
# ## 9. Reload the saved pipeline and reproduce the predictions (rubric: save / reload)
# The service verifies the file's SHA-256 against its metadata before loading (never load untrusted model files),
# checks the feature schema, and runs a start-up smoke test.

# %%
svc = ModelService(MODEL_FILE, META_FILE); assert svc.ready, svc.error
print("Reloaded model:", svc.version, "|", svc.meta["algorithm"])
re_pred = svc.pipeline.predict(X_te); re_proba = svc.pipeline.predict_proba(X_te)
assert (re_pred == np.asarray(y_pred)).all() and np.allclose(re_proba, y_proba), "reloaded model differs!"
print("✔ Reloaded pipeline reproduces the hold-out predictions and scores exactly.")
Xt = svc.pipeline[:-1].transform(X_te); Xt = Xt.toarray() if hasattr(Xt, "toarray") else np.asarray(Xt)
assert np.isfinite(Xt).all(); print(f"✔ Transformed hold-out matrix {Xt.shape}: no NaN/Inf after reload.")

# %%
results = svc.predict_records(new_students.drop(columns="student_id").to_dict("records"))
rows = []
for sid, r in zip(new_students.student_id, results):
    row = {"student_id": sid, **r["inputs"], **r["engineered"], "status": r["status"], "predicted_label": r["predicted_label"]}
    row |= {f"score_{c}": r["scores"].get(c) for c in CLASSES}
    row |= {"reason / warning": r["reason"] or "; ".join(r["warnings"]), "action": r["action"]}; rows.append(row)
pred_table = pd.DataFrame(rows)
pd.set_option("display.max_columns", None, "display.width", 250, "display.max_colwidth", 70)
display(pred_table)
pred_table.to_csv(EXPORT / "new_student_predictions.csv", index=False)
print("Scored:", int(pred_table.status.str.startswith("SCORED").sum()), "| NOT_SCORED:", int((pred_table.status == "NOT_SCORED").sum()))
assert int(pred_table.status.str.startswith("SCORED").sum()) >= 5
fig, ax = plt.subplots(figsize=(9.5, 4.5)); sc = pred_table[pred_table.status.str.startswith("SCORED")].set_index("student_id")[[f"score_{c}" for c in CLASSES]]
sc.columns = CLASSES; sc.plot.barh(stacked=True, ax=ax, color={"PROMOTED": NAVY, "REPEAT": RED, "REVIEW": GOLD}); ax.set_xlim(0, 1); ax.set_title("Model scores per new student (advisory; not calibrated probabilities)"); ax.invert_yaxis()
savefig("09_new_student_scores")

# %% [markdown]
# **Reading the table.** `SCORED` rows show every original input, all engineered ratios, the three class scores, the leaning class and the review action.
# `NOT_SCORED` rows (NEW003: semester 2 and annual average are missing; NEW010: passed + failed ≠ registered) are **blocked** – no recommendation is issued and no value is invented.
# NEW004 has a programme that was not in the training data, so it is scored **with a warning**.
#
# ## 10. Model monitoring and retraining procedure (ML operations)
# * **Monitoring:** the web app compares live inputs with the training statistics stored in the metadata (`reference_statistics`) and flags drift.
# * **Retraining:** done **offline** (never inside the production app): re-run this notebook (or `python scripts/export_model.py`) on newly approved data,
#   review the metrics, bump `model_version`, copy the new `.joblib` + metadata into `models/`, restart the app (start-up validation checks hash, schema and a smoke test).
# * **Stale predictions:** if marks or registrations change, earlier predictions are marked STALE in the web app and must be re-run and re-reviewed.
#
# ## 11. Summary of results

# %%
summary = pd.DataFrame({"item": ["Clean student-year rows", "Quarantined records (both tables)", "Selected model", "CV macro-F1 (training)", "Hold-out macro-F1", "Hold-out balanced accuracy", "Hold-out accuracy", "New students scored / blocked", "Saved artifact"],
    "value": [len(clean_sy), len(quarantine_df), best_name, meta["cv_macro_f1"], round(metrics["macro_f1"], 3), round(metrics["balanced_accuracy"], 3), round(metrics["accuracy"], 3),
              f"{int(pred_table.status.str.startswith('SCORED').sum())} / {int((pred_table.status == 'NOT_SCORED').sum())}", f"{MODEL_FILE.name} (sha256 {digest[:12]}…)"]})
display(summary)
