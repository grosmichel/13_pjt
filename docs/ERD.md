# 업무 데이터 관계

아래 목록은 원본 26개 업무 테이블과 43개 외래키를 기준으로 정리했다. 인증 프레임워크의 내부 관계는 제외했다. 물리 제약은 migration과 [DB 검증](DB.md)에서 확인한다.

원본의 26개 업무 테이블·43개 외래키는 `06_ERD.sql`의 기준이다. 현재 `planner`는 같은 26개 테이블에 44개 외래키를 둔다. 추가된 `post.workplace_id`는 nullable, 인덱스가 있는 보호 FK로 사업장 1곳에 게시글 여러 개를 연결한다. `post.category`는 VARCHAR(12)이며 기본 앱 값은 `discussion`이다. 기존 게시글은 사업장 미지정 상태의 공개 게시판에 남는다. 기존 `comment.post_id` 및 작성자 관계는 그대로 사용한다. `lawreview`의 별도 2개 테이블도 기존과 같다. [마이그레이션](../backend/planner/migrations/0002_workplace_community.py)

원본 업무 ERD에 더해 Django는 법령 수집과 검토를 기록하는 `lawreview_lawrun`, `lawreview_lawreview`를 사용한다. 검토는 수집 작업·이전 검토·검토 사용자에 각각 보호 외래키를 둔다. 버전 삭제는 기존 `schedule_version.status`에 `discarded`를 기록하며 배정·휴가·조율의 참조 구조를 그대로 사용한다. 개인 달력은 확정 버전과 직원 계약·휴가를 조회한다.

## 소속과 원본 연결

현재 모델의 `company_policy.end_date`는 선택 항목이며 마지막 적용일을 기록한다. 마이그레이션 0003에서 종료일이 시행일보다 이른 값을 막는다. 원본 ERD와 기존 V4에는 이 열이 없으므로 이전 데이터는 종료일 미정으로 복원한다.

통합 마이그레이션 0004는 `availability_pattern`을 추가한다. 직원 1명에 반복 가능 시간 여러 건이 연결되며 요일, 시작·종료 시각, 적용 기간을 기록한다. 현재 planner 업무 테이블은 27개이며 팀장 fixture는 새 테이블을 포함한다. 원본 V4의 테이블 검증은 원본 스키마를 기준으로 한다.

| 테이블 | 외래키 → 대상 | 그 외 업무 열 |
|---|---|---|
| users | — | password, username, is_active, id, email |
| workplace | — | id, name, industry, headcount, work_system, revision |
| membership | user_id → users<br>workplace_id → workplace | id, role, is_active |
| employee | workplace_id → workplace<br>membership_id? → membership<br>source_scenario_id? → source_scenario | id, employee_code, name, skill_codes, is_active |
| employment_contract | employee_id → employee | id, weekly_minutes, employment_type, effective_from, effective_to? |
| dataset | — | id, title, source_url, license, version, file_hash |
| source_scenario | dataset_id → dataset | id, source_key, country, original_data, record_count |

## 정책과 교대 조건

| 테이블 | 외래키 → 대상 | 그 외 업무 열 |
|---|---|---|
| law_version | — | id, external_law_id, law_name, article_number, content, effective_date, source_url, fetched_at |
| company_policy | workplace_id → workplace | id, title, version, content, effective_date |
| constraint_rule | workplace_id → workplace<br>law_version_id? → law_version<br>company_policy_id? → company_policy<br>approved_by_id? → users | id, rule_type, parameters, priority, relaxable, status |
| shift_type | workplace_id → workplace | id, code, start_time, end_time, break_minutes, break_start?, cross_midnight |
| staffing_demand | workplace_id → workplace<br>shift_id → shift_type | id, work_date, minimum_staff, target_staff, skill_requirements |
| work_preference | employee_id → employee<br>shift_id? → shift_type | id, work_date, request_type, weight, relaxable |

## 휴가 장부

| 테이블 | 외래키 → 대상 | 그 외 업무 열 |
|---|---|---|
| leave_grant | employee_id → employee | id, granted_minutes, granted_date, expiry_date |
| leave_request | employee_id → employee | id, start_at, end_at, requested_minutes, leave_type, status, created_at |
| leave_transaction | grant_id → leave_grant<br>request_id → leave_request | id, amount_minutes, transaction_type, created_at |
| leave_review | request_id → leave_request<br>reviewer_id? → users | id, stage, recommendation, reason, analysis_result, input_revision |

## 근무표와 조율

| 테이블 | 외래키 → 대상 | 그 외 업무 열 |
|---|---|---|
| schedule | workplace_id → workplace | id, start_date, end_date, status |
| schedule_version | schedule_id → schedule<br>parent_version_id? → schedule_version | id, version_number, status, solver_status, input_snapshot, metrics, applied_rule_snapshot |
| shift_assignment | version_id → schedule_version<br>employee_id → employee<br>shift_id → shift_type | id, work_date, is_locked |
| adjustment_request | base_version_id → schedule_version<br>leave_request_id? → leave_request<br>created_by_id → users | id, event_type, event_parameters, user_request, status |
| adjustment_proposal | request_id → adjustment_request | id, option_number, changed_assignments, additional_minutes, solver_status, validation_result, metrics, explanation, status |
| assignment_change | proposal_id → adjustment_proposal<br>employee_id → employee<br>old_shift_id? → shift_type<br>new_shift_id? → shift_type | id, work_date |
| employee_consent | proposal_id → adjustment_proposal<br>employee_id → employee<br>confirmed_by_id? → users | id, status, responded_at? |

## 커뮤니티

| 테이블 | 외래키 → 대상 | 그 외 업무 열 |
|---|---|---|
| post | author_id → users | id, title, content, created_at, updated_at |
| comment | post_id → post<br>author_id → users | id, content, created_at |

물음표는 NULL 허용 열이다. post를 삭제하면 해당 comment가 함께 삭제되고 나머지 업무 FK는 PROTECT다.

## 확정 이력과 동의 관계

```mermaid
flowchart TD
S["근무표"] --> V["버전"]
V --> A["배정"]
V --> R["조율 요청"]
L["승인 휴가"] --> R
R --> P["대안"]
P --> D["배정 변경"]
P --> C["직원 동의"]
E["직원"] --> C
E --> A
E --> D
V -->|부모 버전| V
```
