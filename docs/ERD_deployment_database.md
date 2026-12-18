# ERD – deployment database (`student_promotion_deployment`)

![ERD](ERD_deployment_database.png)

```mermaid
erDiagram
  users ||--o| students : "user_id (1:1)"
  users ||--o{ modules : "lecturer_id (assigned by HoD)"
  students ||--o{ enrollments : "registers"
  modules ||--o{ enrollments : "has roster"
  enrollments ||--o| results : "student-module pair"
  results ||--o{ result_history : "mark changes logged"
  students ||--o{ semester_summaries : "validated by Registrar"
  students ||--o{ predictions : "advisory outputs"
  predictions ||--o{ reviews : "governance trail"
  users ||--o{ predictions : "run_by / confirmed_by / approved_by"
  users ||--o{ audit_logs : "who did what"
```

Key integrity rules enforced **in the database**: unique `student_code`, unique `(student_id, module_id)` registration, `CAT 0–40`, `SA 0–60`, `final 0–100`,
`credits > 0`, a SUBMITTED/FORWARDED result must have complete marks, and a prediction can only carry an approver if it also has a confirmer
(`CHECK approved_by IS NULL OR confirmed_by IS NOT NULL`) – so even a direct SQL attempt cannot let the Administrator bypass the Registrar.
