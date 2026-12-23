-- MySQL DDL / 설계 검토용
-- 사업장 범위, 기간 중복, 잔여 연차, 승인 동시성은 서비스 트랜잭션에서도 검증 필요.

CREATE TABLE users (
  id BIGINT NOT NULL AUTO_INCREMENT,
  username VARCHAR(150) NOT NULL,
  email VARCHAR(254) NOT NULL,
  password VARCHAR(128) NOT NULL,
  is_active BOOLEAN NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (username)
) COMMENT='사용자';

CREATE TABLE workplace (
  id BIGINT NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  industry VARCHAR(30) NOT NULL,
  headcount INTEGER NOT NULL,
  work_system VARCHAR(30) NOT NULL,
  revision INTEGER NOT NULL,
  PRIMARY KEY (id),
  CHECK (headcount >= 0),
  CHECK (revision >= 0)
) COMMENT='사업장';

CREATE TABLE membership (
  id BIGINT NOT NULL AUTO_INCREMENT,
  user_id BIGINT NOT NULL,
  workplace_id BIGINT NOT NULL,
  role VARCHAR(20) NOT NULL,
  is_active BOOLEAN NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (user_id,workplace_id),
  FOREIGN KEY (user_id) REFERENCES users (id),
  FOREIGN KEY (workplace_id) REFERENCES workplace (id)
) COMMENT='사업장 소속';

CREATE TABLE dataset (
  id BIGINT NOT NULL AUTO_INCREMENT,
  title VARCHAR(150) NOT NULL,
  source_url VARCHAR(500) NOT NULL,
  license VARCHAR(50) NOT NULL,
  version VARCHAR(30) NOT NULL,
  file_hash VARCHAR(64) NOT NULL,
  PRIMARY KEY (id)
) COMMENT='외부 데이터셋';

CREATE TABLE source_scenario (
  id BIGINT NOT NULL AUTO_INCREMENT,
  dataset_id BIGINT NOT NULL,
  source_key VARCHAR(80) NOT NULL,
  country VARCHAR(30) NOT NULL,
  original_data JSON NOT NULL,
  record_count INTEGER NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (dataset_id,source_key),
  FOREIGN KEY (dataset_id) REFERENCES dataset (id)
) COMMENT='외부 원본 시나리오';

CREATE TABLE employee (
  id BIGINT NOT NULL AUTO_INCREMENT,
  workplace_id BIGINT NOT NULL,
  membership_id BIGINT NULL,
  source_scenario_id BIGINT NULL,
  employee_code VARCHAR(30) NOT NULL,
  name VARCHAR(50) NOT NULL,
  skill_codes JSON NOT NULL,
  is_active BOOLEAN NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (workplace_id,employee_code),
  UNIQUE (membership_id),
  FOREIGN KEY (workplace_id) REFERENCES workplace (id),
  FOREIGN KEY (membership_id) REFERENCES membership (id),
  FOREIGN KEY (source_scenario_id) REFERENCES source_scenario (id)
) COMMENT='직원';

CREATE TABLE employment_contract (
  id BIGINT NOT NULL AUTO_INCREMENT,
  employee_id BIGINT NOT NULL,
  weekly_minutes INTEGER NOT NULL,
  employment_type VARCHAR(20) NOT NULL,
  effective_from DATE NOT NULL,
  effective_to DATE NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (employee_id) REFERENCES employee (id),
  CHECK (weekly_minutes >= 0),
  CHECK (effective_to IS NULL OR effective_to >= effective_from)
) COMMENT='근로계약';

CREATE TABLE law_version (
  id BIGINT NOT NULL AUTO_INCREMENT,
  external_law_id VARCHAR(50) NOT NULL,
  law_name VARCHAR(100) NOT NULL,
  article_number VARCHAR(30) NOT NULL,
  content TEXT NOT NULL,
  effective_date DATE NOT NULL,
  source_url VARCHAR(500) NOT NULL,
  fetched_at DATETIME NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (external_law_id,article_number,effective_date)
) COMMENT='법령 조문 버전';

CREATE TABLE company_policy (
  id BIGINT NOT NULL AUTO_INCREMENT,
  workplace_id BIGINT NOT NULL,
  title VARCHAR(100) NOT NULL,
  version INTEGER NOT NULL,
  content TEXT NOT NULL,
  effective_date DATE NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (workplace_id,title,version),
  FOREIGN KEY (workplace_id) REFERENCES workplace (id)
) COMMENT='회사 규정 버전';

CREATE TABLE constraint_rule (
  id BIGINT NOT NULL AUTO_INCREMENT,
  workplace_id BIGINT NOT NULL,
  law_version_id BIGINT NULL,
  company_policy_id BIGINT NULL,
  approved_by_id BIGINT NULL,
  rule_type VARCHAR(50) NOT NULL,
  parameters JSON NOT NULL,
  priority VARCHAR(20) NOT NULL,
  relaxable BOOLEAN NOT NULL,
  status VARCHAR(20) NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (workplace_id) REFERENCES workplace (id),
  FOREIGN KEY (law_version_id) REFERENCES law_version (id),
  FOREIGN KEY (company_policy_id) REFERENCES company_policy (id),
  FOREIGN KEY (approved_by_id) REFERENCES users (id),
  CHECK (NOT (law_version_id IS NOT NULL AND relaxable = TRUE))
) COMMENT='실행 제약 조건';

CREATE TABLE shift_type (
  id BIGINT NOT NULL AUTO_INCREMENT,
  workplace_id BIGINT NOT NULL,
  code VARCHAR(20) NOT NULL,
  start_time TIME NOT NULL,
  end_time TIME NOT NULL,
  break_minutes INTEGER NOT NULL,
  break_start TIME NULL,
  cross_midnight BOOLEAN NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (workplace_id,code),
  FOREIGN KEY (workplace_id) REFERENCES workplace (id),
  CHECK (break_minutes >= 0)
) COMMENT='교대 유형';

CREATE TABLE staffing_demand (
  id BIGINT NOT NULL AUTO_INCREMENT,
  workplace_id BIGINT NOT NULL,
  shift_id BIGINT NOT NULL,
  work_date DATE NOT NULL,
  minimum_staff INTEGER NOT NULL,
  target_staff INTEGER NOT NULL,
  skill_requirements JSON NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (workplace_id,shift_id,work_date),
  FOREIGN KEY (workplace_id) REFERENCES workplace (id),
  FOREIGN KEY (shift_id) REFERENCES shift_type (id),
  CHECK (minimum_staff >= 0),
  CHECK (target_staff >= minimum_staff)
) COMMENT='인력 수요';

CREATE TABLE work_preference (
  id BIGINT NOT NULL AUTO_INCREMENT,
  employee_id BIGINT NOT NULL,
  shift_id BIGINT NULL,
  work_date DATE NOT NULL,
  request_type VARCHAR(30) NOT NULL,
  weight INTEGER NOT NULL,
  relaxable BOOLEAN NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (employee_id) REFERENCES employee (id),
  FOREIGN KEY (shift_id) REFERENCES shift_type (id),
  CHECK (weight >= 0)
) COMMENT='근무 요청';

CREATE TABLE leave_grant (
  id BIGINT NOT NULL AUTO_INCREMENT,
  employee_id BIGINT NOT NULL,
  granted_minutes INTEGER NOT NULL,
  granted_date DATE NOT NULL,
  expiry_date DATE NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (employee_id) REFERENCES employee (id),
  CHECK (granted_minutes >= 0),
  CHECK (expiry_date >= granted_date)
) COMMENT='연차 부여';

CREATE TABLE leave_request (
  id BIGINT NOT NULL AUTO_INCREMENT,
  employee_id BIGINT NOT NULL,
  start_at DATETIME NOT NULL,
  end_at DATETIME NOT NULL,
  requested_minutes INTEGER NOT NULL,
  leave_type VARCHAR(30) NOT NULL,
  status VARCHAR(30) NOT NULL,
  created_at DATETIME NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (employee_id) REFERENCES employee (id),
  CHECK (end_at > start_at),
  CHECK (requested_minutes > 0)
) COMMENT='연차 신청';

CREATE TABLE leave_transaction (
  id BIGINT NOT NULL AUTO_INCREMENT,
  grant_id BIGINT NOT NULL,
  request_id BIGINT NOT NULL,
  amount_minutes INTEGER NOT NULL,
  transaction_type VARCHAR(20) NOT NULL,
  created_at DATETIME NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (grant_id) REFERENCES leave_grant (id),
  FOREIGN KEY (request_id) REFERENCES leave_request (id)
) COMMENT='연차 사용 기록';

CREATE TABLE leave_review (
  id BIGINT NOT NULL AUTO_INCREMENT,
  request_id BIGINT NOT NULL,
  reviewer_id BIGINT NULL,
  stage VARCHAR(20) NOT NULL,
  recommendation VARCHAR(40) NOT NULL,
  reason TEXT NOT NULL,
  analysis_result JSON NOT NULL,
  input_revision INTEGER NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (request_id) REFERENCES leave_request (id),
  FOREIGN KEY (reviewer_id) REFERENCES users (id)
) COMMENT='연차 검토';

CREATE TABLE schedule (
  id BIGINT NOT NULL AUTO_INCREMENT,
  workplace_id BIGINT NOT NULL,
  start_date DATE NOT NULL,
  end_date DATE NOT NULL,
  status VARCHAR(20) NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (workplace_id) REFERENCES workplace (id),
  CHECK (end_date >= start_date)
) COMMENT='근무표';

CREATE TABLE schedule_version (
  id BIGINT NOT NULL AUTO_INCREMENT,
  schedule_id BIGINT NOT NULL,
  parent_version_id BIGINT NULL,
  version_number INTEGER NOT NULL,
  status VARCHAR(20) NOT NULL,
  solver_status VARCHAR(20) NOT NULL,
  input_snapshot JSON NOT NULL,
  metrics JSON NOT NULL,
  applied_rule_snapshot JSON NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (schedule_id,version_number),
  FOREIGN KEY (schedule_id) REFERENCES schedule (id),
  FOREIGN KEY (parent_version_id) REFERENCES schedule_version (id)
) COMMENT='근무표 버전';

CREATE TABLE shift_assignment (
  id BIGINT NOT NULL AUTO_INCREMENT,
  version_id BIGINT NOT NULL,
  employee_id BIGINT NOT NULL,
  shift_id BIGINT NOT NULL,
  work_date DATE NOT NULL,
  is_locked BOOLEAN NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (version_id,employee_id,work_date),
  FOREIGN KEY (version_id) REFERENCES schedule_version (id),
  FOREIGN KEY (employee_id) REFERENCES employee (id),
  FOREIGN KEY (shift_id) REFERENCES shift_type (id)
) COMMENT='근무 배정';

CREATE TABLE adjustment_request (
  id BIGINT NOT NULL AUTO_INCREMENT,
  base_version_id BIGINT NOT NULL,
  leave_request_id BIGINT NULL,
  created_by_id BIGINT NOT NULL,
  event_type VARCHAR(30) NOT NULL,
  event_parameters JSON NOT NULL,
  user_request TEXT NOT NULL,
  status VARCHAR(20) NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (base_version_id) REFERENCES schedule_version (id),
  FOREIGN KEY (leave_request_id) REFERENCES leave_request (id),
  FOREIGN KEY (created_by_id) REFERENCES users (id)
) COMMENT='조율 요청';

CREATE TABLE adjustment_proposal (
  id BIGINT NOT NULL AUTO_INCREMENT,
  request_id BIGINT NOT NULL,
  option_number INTEGER NOT NULL,
  changed_assignments INTEGER NOT NULL,
  additional_minutes INTEGER NOT NULL,
  solver_status VARCHAR(20) NOT NULL,
  validation_result JSON NOT NULL,
  metrics JSON NOT NULL,
  explanation TEXT NOT NULL,
  status VARCHAR(20) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (request_id,option_number),
  FOREIGN KEY (request_id) REFERENCES adjustment_request (id)
) COMMENT='조율 대안';

CREATE TABLE assignment_change (
  id BIGINT NOT NULL AUTO_INCREMENT,
  proposal_id BIGINT NOT NULL,
  employee_id BIGINT NOT NULL,
  old_shift_id BIGINT NULL,
  new_shift_id BIGINT NULL,
  work_date DATE NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (proposal_id,employee_id,work_date),
  FOREIGN KEY (proposal_id) REFERENCES adjustment_proposal (id),
  FOREIGN KEY (employee_id) REFERENCES employee (id),
  FOREIGN KEY (old_shift_id) REFERENCES shift_type (id),
  FOREIGN KEY (new_shift_id) REFERENCES shift_type (id),
  CHECK (old_shift_id IS NOT NULL OR new_shift_id IS NOT NULL)
) COMMENT='배정 변경';

CREATE TABLE employee_consent (
  id BIGINT NOT NULL AUTO_INCREMENT,
  proposal_id BIGINT NOT NULL,
  employee_id BIGINT NOT NULL,
  status VARCHAR(20) NOT NULL,
  responded_at DATETIME NULL,
  confirmed_by_id BIGINT NULL,
  PRIMARY KEY (id),
  UNIQUE (proposal_id,employee_id),
  FOREIGN KEY (proposal_id) REFERENCES adjustment_proposal (id),
  FOREIGN KEY (employee_id) REFERENCES employee (id),
  FOREIGN KEY (confirmed_by_id) REFERENCES users (id)
) COMMENT='직원 동의';

CREATE TABLE post (
  id BIGINT NOT NULL AUTO_INCREMENT,
  author_id BIGINT NOT NULL,
  title VARCHAR(150) NOT NULL,
  content TEXT NOT NULL,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (author_id) REFERENCES users (id)
) COMMENT='게시글';

CREATE TABLE comment (
  id BIGINT NOT NULL AUTO_INCREMENT,
  post_id BIGINT NOT NULL,
  author_id BIGINT NOT NULL,
  content TEXT NOT NULL,
  created_at DATETIME NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (post_id) REFERENCES post (id),
  FOREIGN KEY (author_id) REFERENCES users (id)
) COMMENT='댓글';
