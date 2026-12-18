-- =====================================================================================
-- Deployment database: student_promotion_deployment   (MySQL 8+ / MariaDB 10.4+ (XAMPP))
-- Separate from the training database student_promotion_lo2_lab. No synthetic "dirty"
-- training rows are ever loaded here. Safe to re-run: CREATE ... IF NOT EXISTS (no drops).
-- =====================================================================================
CREATE DATABASE IF NOT EXISTS `student_promotion_deployment` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `student_promotion_deployment`;

CREATE TABLE IF NOT EXISTS schema_version (
  version INT PRIMARY KEY, description VARCHAR(200) NOT NULL, applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(40) NOT NULL UNIQUE,
  full_name VARCHAR(100) NOT NULL,
  email VARCHAR(120) NOT NULL UNIQUE,
  role ENUM('ADMIN','REGISTRAR','LECTURER','HOD','STUDENT') NOT NULL,
  department VARCHAR(70) NULL,                       -- HoD / Lecturer department (= programme name)
  password_hash VARCHAR(255) NOT NULL,
  must_change_password TINYINT(1) NOT NULL DEFAULT 0,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  failed_logins INT NOT NULL DEFAULT 0,
  locked_until DATETIME NULL,
  last_login_at DATETIME NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  created_by INT NULL,
  CONSTRAINT fk_users_creator FOREIGN KEY (created_by) REFERENCES users(id),
  CONSTRAINT ck_users_dept CHECK (role NOT IN ('HOD','LECTURER') OR department IS NOT NULL)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS students (
  id INT AUTO_INCREMENT PRIMARY KEY,
  student_code VARCHAR(20) NOT NULL UNIQUE,          -- e.g. 26RP00765 (unique identifier)
  user_id INT NOT NULL UNIQUE,
  programme VARCHAR(70) NOT NULL,
  level TINYINT NOT NULL,
  academic_year VARCHAR(9) NOT NULL,
  admission_date DATE NULL,
  created_by INT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_students_user FOREIGN KEY (user_id) REFERENCES users(id),
  CONSTRAINT fk_students_creator FOREIGN KEY (created_by) REFERENCES users(id),
  CONSTRAINT ck_students_level CHECK (level IN (5,6,7)),
  INDEX ix_students_prog (programme, level, academic_year)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS modules (
  id INT AUTO_INCREMENT PRIMARY KEY,
  code VARCHAR(20) NOT NULL,
  title VARCHAR(120) NOT NULL,
  credits TINYINT NOT NULL,
  level TINYINT NOT NULL,
  academic_year VARCHAR(9) NOT NULL,
  department VARCHAR(70) NOT NULL,                   -- = programme name
  is_core TINYINT(1) NOT NULL DEFAULT 0,
  is_compulsory TINYINT(1) NOT NULL DEFAULT 1,       -- part of the approved curriculum
  lecturer_id INT NOT NULL,                          -- assigned by the HoD (module ownership)
  created_by INT NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_module_year (code, academic_year, department),
  CONSTRAINT fk_modules_lecturer FOREIGN KEY (lecturer_id) REFERENCES users(id),
  CONSTRAINT fk_modules_creator FOREIGN KEY (created_by) REFERENCES users(id),
  CONSTRAINT ck_modules_credits CHECK (credits > 0 AND credits <= 30),
  CONSTRAINT ck_modules_level CHECK (level IN (5,6,7)),
  INDEX ix_modules_dept (department, level, academic_year)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS enrollments (
  id INT AUTO_INCREMENT PRIMARY KEY,
  student_id INT NOT NULL,
  module_id INT NOT NULL,
  registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_student_module (student_id, module_id),          -- register once per module
  CONSTRAINT fk_enr_student FOREIGN KEY (student_id) REFERENCES students(id),
  CONSTRAINT fk_enr_module FOREIGN KEY (module_id) REFERENCES modules(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS results (
  id INT AUTO_INCREMENT PRIMARY KEY,
  enrollment_id INT NOT NULL UNIQUE,                 -- result belongs to a registered student-module pair
  cat DECIMAL(5,2) NULL,
  sa DECIMAL(5,2) NULL,                              -- summative assessment (exam)
  final_score DECIMAL(5,2) NULL,                     -- = cat + sa, calculated by the server
  status ENUM('DRAFT','SUBMITTED','FORWARDED') NOT NULL DEFAULT 'DRAFT',
  return_reason VARCHAR(500) NULL,
  updated_by INT NULL, updated_at DATETIME NULL,
  submitted_by INT NULL, submitted_at DATETIME NULL,
  forwarded_by INT NULL, forwarded_at DATETIME NULL,
  CONSTRAINT fk_res_enr FOREIGN KEY (enrollment_id) REFERENCES enrollments(id),
  CONSTRAINT ck_res_cat CHECK (cat IS NULL OR (cat >= 0 AND cat <= 40)),
  CONSTRAINT ck_res_sa CHECK (sa IS NULL OR (sa >= 0 AND sa <= 60)),
  CONSTRAINT ck_res_final CHECK (final_score IS NULL OR (final_score >= 0 AND final_score <= 100)),
  CONSTRAINT ck_res_complete CHECK (status = 'DRAFT' OR (cat IS NOT NULL AND sa IS NOT NULL AND final_score IS NOT NULL))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS result_history (            -- logged mark changes and state transitions
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  result_id INT NOT NULL,
  changed_by INT NOT NULL,
  change_type VARCHAR(30) NOT NULL,                    -- SAVE_DRAFT / SUBMIT / FORWARD / RETURN
  old_cat DECIMAL(5,2) NULL, new_cat DECIMAL(5,2) NULL,
  old_sa DECIMAL(5,2) NULL, new_sa DECIMAL(5,2) NULL,
  old_status VARCHAR(12) NULL, new_status VARCHAR(12) NULL,
  note VARCHAR(500) NULL,
  changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_hist_res FOREIGN KEY (result_id) REFERENCES results(id),
  CONSTRAINT fk_hist_user FOREIGN KEY (changed_by) REFERENCES users(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS semester_summaries (        -- validated by the Registrar; NEVER auto-filled
  id INT AUTO_INCREMENT PRIMARY KEY,
  student_id INT NOT NULL,
  academic_year VARCHAR(9) NOT NULL,
  semester_1_avg DECIMAL(5,2) NULL,
  semester_2_avg DECIMAL(5,2) NULL,
  attendance DECIMAL(5,2) NULL,
  reassessment_modules TINYINT NULL,
  previous_repeats TINYINT NULL,
  updated_by INT NULL, updated_at DATETIME NULL,
  UNIQUE KEY uq_summary (student_id, academic_year),
  CONSTRAINT fk_sum_student FOREIGN KEY (student_id) REFERENCES students(id),
  CONSTRAINT ck_sum_s1 CHECK (semester_1_avg IS NULL OR (semester_1_avg BETWEEN 0 AND 100)),
  CONSTRAINT ck_sum_s2 CHECK (semester_2_avg IS NULL OR (semester_2_avg BETWEEN 0 AND 100)),
  CONSTRAINT ck_sum_att CHECK (attendance IS NULL OR (attendance BETWEEN 0 AND 100)),
  CONSTRAINT ck_sum_re CHECK (reassessment_modules IS NULL OR reassessment_modules >= 0),
  CONSTRAINT ck_sum_rep CHECK (previous_repeats IS NULL OR previous_repeats >= 0)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS predictions (               -- advisory model output + governance trail
  id INT AUTO_INCREMENT PRIMARY KEY,
  student_id INT NOT NULL,
  academic_year VARCHAR(9) NOT NULL,
  status ENUM('PREDICTED','CONFIRMED','RETURNED','APPROVED','STALE') NOT NULL DEFAULT 'PREDICTED',
  input_snapshot JSON NOT NULL,                        -- exact inputs + marks used
  input_hash CHAR(64) NOT NULL,                        -- SHA-256 of the snapshot
  features JSON NOT NULL,                              -- engineered features
  model_version VARCHAR(20) NOT NULL,
  predicted_label ENUM('PROMOTED','REPEAT','REVIEW') NOT NULL,
  scores JSON NOT NULL,                                -- per-class model scores (not calibrated probabilities)
  run_by INT NOT NULL, run_at DATETIME NOT NULL,
  confirmed_by INT NULL, confirmed_at DATETIME NULL, confirm_note VARCHAR(500) NULL,
  returned_by INT NULL, returned_at DATETIME NULL, return_reason VARCHAR(500) NULL,
  decision ENUM('PROMOTED','REPEAT','REVIEW') NULL,    -- OFFICIAL decision (set only by the Administrator)
  decision_note VARCHAR(500) NULL,
  approved_by INT NULL, approved_at DATETIME NULL,
  published TINYINT(1) NOT NULL DEFAULT 0,
  stale_reason VARCHAR(200) NULL, stale_at DATETIME NULL,
  CONSTRAINT fk_pred_student FOREIGN KEY (student_id) REFERENCES students(id),
  CONSTRAINT fk_pred_runby FOREIGN KEY (run_by) REFERENCES users(id),
  CONSTRAINT fk_pred_conf FOREIGN KEY (confirmed_by) REFERENCES users(id),
  CONSTRAINT fk_pred_appr FOREIGN KEY (approved_by) REFERENCES users(id),
  CONSTRAINT ck_pred_approval CHECK (approved_by IS NULL OR confirmed_by IS NOT NULL),   -- Admin can never bypass the Registrar
  CONSTRAINT ck_pred_publish CHECK (published = 0 OR (approved_by IS NOT NULL AND decision IS NOT NULL)),
  INDEX ix_pred_student (student_id, academic_year, status)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS reviews (                   -- every review event on a prediction
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  prediction_id INT NOT NULL,
  reviewer_id INT NOT NULL,
  action VARCHAR(20) NOT NULL,                         -- RUN / CONFIRM / RETURN / APPROVE / ADMIN_RETURN / STALE
  note VARCHAR(500) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_rev_pred FOREIGN KEY (prediction_id) REFERENCES predictions(id),
  CONSTRAINT fk_rev_user FOREIGN KEY (reviewer_id) REFERENCES users(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS audit_logs (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NULL, username VARCHAR(40) NULL,
  action VARCHAR(40) NOT NULL, entity VARCHAR(30) NULL, entity_id VARCHAR(30) NULL,
  detail VARCHAR(1000) NULL, ip VARCHAR(45) NULL, success TINYINT(1) NOT NULL DEFAULT 1,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX ix_audit_time (created_at), INDEX ix_audit_user (user_id), INDEX ix_audit_action (action)
) ENGINE=InnoDB;

INSERT IGNORE INTO schema_version (version, description) VALUES (1, 'initial deployment schema');
