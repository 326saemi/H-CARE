
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS institution (
  inst_id INTEGER PRIMARY KEY AUTOINCREMENT,
  inst_name TEXT NOT NULL,
  inst_type TEXT NOT NULL CHECK(inst_type IN ('ACUTE','NURSING','HOMECARE','VISITING_NURSE')),
  phone TEXT, address TEXT
);
CREATE TABLE IF NOT EXISTS patient (
  patient_id INTEGER PRIMARY KEY AUTOINCREMENT,
  patient_name TEXT NOT NULL,
  birth_date TEXT NOT NULL,
  phone TEXT,
  sex TEXT CHECK(sex IN ('M','F','OTHER'))
);
CREATE TABLE IF NOT EXISTS guardian (
  guardian_id INTEGER PRIMARY KEY AUTOINCREMENT,
  guardian_name TEXT NOT NULL,
  guardian_phone TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fee_code (
  fee_code TEXT PRIMARY KEY,
  fee_name TEXT NOT NULL,
  default_amount INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS staff (
  staff_id INTEGER PRIMARY KEY AUTOINCREMENT,
  inst_id INTEGER NOT NULL REFERENCES institution(inst_id),
  staff_name TEXT NOT NULL,
  job_title TEXT NOT NULL,
  license_no TEXT UNIQUE,
  phone TEXT
);
CREATE TABLE IF NOT EXISTS care_transition (
  transition_id INTEGER PRIMARY KEY AUTOINCREMENT,
  patient_id INTEGER NOT NULL REFERENCES patient(patient_id),
  from_inst_id INTEGER NOT NULL REFERENCES institution(inst_id),
  to_inst_id INTEGER NOT NULL REFERENCES institution(inst_id),
  discharge_at TEXT NOT NULL,
  consent_at TEXT,
  prev_transition_id INTEGER REFERENCES care_transition(transition_id),
  note TEXT
);
CREATE TABLE IF NOT EXISTS vital_sign (
  vital_id INTEGER PRIMARY KEY AUTOINCREMENT,
  patient_id INTEGER NOT NULL REFERENCES patient(patient_id),
  measured_by INTEGER REFERENCES staff(staff_id),
  measured_at TEXT NOT NULL,
  route TEXT,
  temperature REAL, spo2 INTEGER, pulse INTEGER, respiration INTEGER,
  systolic INTEGER, diastolic INTEGER, consciousness TEXT,
  oxygen_support INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sbar_report (
  report_id INTEGER PRIMARY KEY AUTOINCREMENT,
  transition_id INTEGER NOT NULL REFERENCES care_transition(transition_id),
  direction TEXT NOT NULL CHECK(direction IN ('HOSPITAL_TO_CARE','CARE_TO_HOSPITAL')),
  s_text TEXT NOT NULL, b_text TEXT NOT NULL, a_objective TEXT NOT NULL,
  a_clinical TEXT, r_text TEXT,
  news2_at_creation INTEGER NOT NULL CHECK(news2_at_creation BETWEEN 0 AND 20),
  ai_model_ver TEXT NOT NULL DEFAULT 'H-CARE-demo-1.0',
  status TEXT NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','REVIEW','APPROVED','REJECTED')),
  created_at TEXT NOT NULL,
  approved_by INTEGER REFERENCES staff(staff_id),
  approved_at TEXT,
  received_at TEXT,
  CHECK(status <> 'APPROVED' OR (approved_by IS NOT NULL AND approved_at IS NOT NULL AND a_clinical IS NOT NULL AND r_text IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS pending_item (
  report_id INTEGER NOT NULL REFERENCES sbar_report(report_id) ON DELETE CASCADE,
  item_no INTEGER NOT NULL,
  item_text TEXT NOT NULL,
  due_at TEXT,
  completed_at TEXT,
  PRIMARY KEY(report_id, item_no)
);
CREATE TABLE IF NOT EXISTS audit_log (
  log_id INTEGER PRIMARY KEY AUTOINCREMENT,
  report_id INTEGER NOT NULL REFERENCES sbar_report(report_id),
  staff_id INTEGER REFERENCES staff(staff_id),
  action TEXT NOT NULL,
  action_at TEXT NOT NULL,
  before_value TEXT,
  after_value TEXT
);
CREATE TABLE IF NOT EXISTS fee_claim (
  claim_id INTEGER PRIMARY KEY AUTOINCREMENT,
  transition_id INTEGER NOT NULL REFERENCES care_transition(transition_id),
  fee_code TEXT NOT NULL REFERENCES fee_code(fee_code),
  amount_at_claim INTEGER NOT NULL,
  claim_status TEXT NOT NULL DEFAULT 'PREPARED',
  claimed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS patient_guardian (
  patient_id INTEGER NOT NULL REFERENCES patient(patient_id),
  guardian_id INTEGER NOT NULL REFERENCES guardian(guardian_id),
  relationship TEXT NOT NULL,
  consent_at TEXT,
  PRIMARY KEY(patient_id, guardian_id)
);
CREATE TABLE IF NOT EXISTS report_share (
  report_id INTEGER NOT NULL REFERENCES sbar_report(report_id),
  guardian_id INTEGER NOT NULL REFERENCES guardian(guardian_id),
  sent_at TEXT NOT NULL,
  channel TEXT DEFAULT 'APP',
  PRIMARY KEY(report_id, guardian_id)
);
CREATE TABLE IF NOT EXISTS subscription (
  sub_id INTEGER PRIMARY KEY AUTOINCREMENT,
  inst_id INTEGER REFERENCES institution(inst_id),
  guardian_id INTEGER REFERENCES guardian(guardian_id),
  plan_name TEXT NOT NULL,
  monthly_amount INTEGER NOT NULL DEFAULT 0,
  start_date TEXT NOT NULL,
  end_date TEXT,
  CHECK((inst_id IS NOT NULL AND guardian_id IS NULL) OR (inst_id IS NULL AND guardian_id IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS idx_vital_patient_time ON vital_sign(patient_id, measured_at);
CREATE INDEX IF NOT EXISTS idx_report_transition ON sbar_report(transition_id);
CREATE INDEX IF NOT EXISTS idx_report_status_news ON sbar_report(status, news2_at_creation);
