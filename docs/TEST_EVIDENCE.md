# Test evidence (maps the brief's acceptance tests to proof)

Automated run: `docs/TEST_EVIDENCE_pytest_output.txt` – **40 passed**. Screenshots: `docs/screenshots/`.

| Brief test (Section 7 / 13 / 14) | Proof (automated test) | Screenshot / evidence |
|---|---|---|
| Database separation | `test_two_distinct_schemas_and_restricted_app_account` – two schemas; the app account cannot even *see* the training DB and cannot DELETE | ERD; README §5 |
| Cleaning & transformation, before/after, no leakage | Notebook sections 3–5 (executed outputs), `quarantine_records`, `data_quality_before_after`, `docs/figures/02_quality_before_after.png` | notebook |
| Model comparison (4+ models, tuning, CV, final report) | Notebook section 6–7: 5 models + 2 baselines, grouped CV, learning/validation curves, one-time hold-out | `docs/figures/05–07*.png` |
| Saved model reload | Notebook section 9 (assert identical predictions/scores, no NaN/Inf after reload); `test_missing_and_tampered_model_are_handled` | `models/` |
| Role isolation (403) | `test_role_isolation_returns_403[…]` (5 roles × 4 other roles), `test_unauthenticated_users_are_redirected` | `42_student_forbidden_403.png` |
| Lecturer workflow & mark limits | `test_lecturer_mark_limits_and_read_only_after_submit`, `test_database_constraints_block_bad_marks`, `test_lecturer_sees_only_assigned_modules_and_cannot_create_modules` | `31_`, `32_lecturer_marks_*.png` |
| End-to-end authorisation (DRAFT→SUBMITTED→FORWARDED→predict→confirm→approve) | `test_full_flow_and_student_visibility` | `13_`, `14_`, `03_` screenshots |
| HoD cannot forward DRAFT / other departments | `test_hod_cannot_forward_draft_or_foreign_department`, `test_hod_must_give_reason_when_returning` | `22_hod_review.png` |
| Registrar prediction rejected while DRAFT/SUBMITTED; incomplete data blocked | `test_prediction_rejected_while_any_mark_is_draft`, `test_prediction_blocked_for_incomplete_records` (missing attendance, SUBMITTED marks, partial registration, no registration) | `11_registrar_student_blocked.png` |
| Admin approval rejected before Registrar confirmation (even if Admin ran it) | `test_admin_cannot_approve_before_registrar_confirmation`, `test_registrar_cannot_approve_or_publish` | `03_admin_prediction_approval.png` |
| Student privacy | `test_full_flow_and_student_visibility` (hidden after run and after Registrar confirmation; visible only after approval; other roles' pages 403) | `40_`, `43_`, `44_` |
| Invalidation & robustness | `test_marks_returned_makes_prediction_stale_and_blocks_approval`, `test_invalid_summary_values_rejected`, `test_model_blocks_invalid_new_cases_and_never_returns_nan` | `/prediction/<id>` shows STALE |
| Batch prediction with per-student reason | `test_registrar_and_admin_can_run_single_and_batch` + browser run | `13_registrar_batch_run.png` |
| Registration rules (once only, eligible modules only) | `test_student_registration_rules` | `41_student_modules.png` |
| Only HoD creates modules | `test_lecturer_sees_only_assigned_modules…` (lecturer POST → 403) and `test_hod_creates_module_and_registrar_creates_student` | `21_hod_modules.png` |
| Security (hashing, CSRF, audit) | `test_passwords_are_hashed`, `test_csrf_token_required`, `test_audit_log_records_denials_and_transitions` | `04_admin_audit.png` |
| HoD verification tick + evidence logged; module edit rules; admin password reset | `test_hod_forward_requires_verification_and_logs_evidence`, `test_hod_edit_module_rules`, `test_admin_reset_password_forces_change_and_unlocks` | `22_hod_review.png`, `21_hod_modules.png` |
| Every page renders for every role | `test_all_pages_render[…]`, `test_404_and_login_pages` | all screenshots |

## Screenshot index
`00_login` · Admin: `01_dashboard`, `02_users`, `03_prediction_approval`, `04_audit`, `05_model`, `06_predictions` · Registrar: `10_dashboard`, `11_student_blocked`, `12_student_ready`, `13_batch_run`, `14_prediction_review` · HoD: `20_dashboard`, `21_modules`, `22_review` · Lecturer: `30_dashboard`, `31_marks_invalid`, `32_marks_live_final` · Student: `40_holding`, `41_modules`, `42_forbidden_403`, `43_published`, `44_results` · Phone view: `50_mobile_lecturer_marks`, `51_mobile_admin_dashboard`, `52_mobile_menu_open`, `53_mobile_student_results`.
