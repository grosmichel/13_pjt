# 사업장 구성과 입력 API

기준 경로는 `/api/v1/workplaces/{wid}/`다. 세션 로그인 후 쓰기 요청에 CSRF 헤더와 JSON 본문을 보낸다. DELETE도 본문에 `expected_revision` 정수가 필요하다. 사업장 상세를 GET하여 현재 `revision`을 읽는다. 변경 성공 시 사업장의 `revision`이 1 증가하며 검증 실패 시 증가도 롤백한다. 409를 받으면 입력과 최신 상태를 비교한 후 재요청한다. 과거 입력으로 계산한 후보는 확정할 수 없다.

목록 GET은 `count, next, previous, results`를 반환한다. `?page=1&page_size=20`이 기본이며 최대 100건이다. 모든 경로에 마지막 슬래시를 붙인다. 아래 목록 경로는 GET 및 POST를 지원한다. 상세 경로는 목록 뒤에 `{id}/`를 붙이며 GET 및 표에 적은 메서드를 지원한다. GET과 PATCH는 200, POST 생성은 201, 물리 삭제는 204, 비활성화는 200이다. 승인 POST는 200이다. 잘못된 입력은 400, 권한 부족은 403, 범위 밖 객체는 404, 미지원 변경은 405, 상태 충돌은 409다.

| 목록 경로 | POST 본문 필드 | 상세 변경 및 권한 |
|---|---|---|
| `memberships/` | user_id, role, is_active | 관리자만. PATCH, DELETE 비활성화. 마지막 활성 관리자는 유지한다. |
| `employees/` | employee_code, name, membership_id, skill_codes, is_active | 관리자 PATCH, DELETE 비활성화. 직원은 본인만 조회한다. q로 이름·사번을 검색한다. |
| `employees/{eid}/contracts/` | weekly_minutes, employment_type, effective_from, effective_to | 직원은 본인만 조회한다. 관리자는 PATCH로 종료일을 지정한 후 변경 계약을 별도로 추가한다. |
| `shifts/` | code, start_time, end_time, break_minutes, break_start, cross_midnight | 소속원 조회. 관리자는 참조되지 않은 교대만 PATCH 및 DELETE할 수 있다. 실근로분 working_minutes를 반환한다. |
| `demands/` | shift_id, work_date, minimum_staff, target_staff, skill_requirements | 관리자만. PATCH, DELETE. work_date, shift_id 필터를 제공한다. |
| `preferences/` | employee_id, shift_id, work_date, request_type, weight, relaxable | 관리자 전체, 직원 본인만. PATCH, DELETE. 직원은 employee_id를 생략한다. work_date, shift_id, employee_id 필터를 제공한다. |
| `company-policies/` | title, content, effective_date | 소속원 조회. 같은 제목으로 POST하면 새 버전을 만든다. 관리자는 참조·계산 이력이 없는 버전을 수정하거나 삭제할 수 있다. `include_ended=true`로 종료된 버전도 조회한다. |
| `rules/` | rule_type, parameters, priority, relaxable, law_version_id, company_policy_id | 소속원 조회. 관리자만 등록하고 승인한다. 직원에게 개인별 휴무일 매핑과 승인자 계정 번호를 공개하지 않는다. |
| `schedules/` | start_date, end_date | 관리자만. draft로 생성한다. 기존 기간과 겹치면 기존 표에서 별도 버전을 생성한다. |

## 초기 등록 순서

근무표 상세의 **기간·버전 삭제**는 초안 기간과 계산 버전을 한 요청으로 목록에서 숨긴다. 계산 및 배정 기록은 보관되며 같은 기간을 다시 등록할 수 있다. 확정 이력, 시연 원본 또는 조율·휴가 검토가 참조하는 기록이 포함되어 있으면 기간 전체를 보존한다.

반복 근무 가능 시간은 `availability/`에서 등록한다. `weekday`는 월요일 0부터 일요일 6이다. `start_time`, `end_time`, `effective_from`과 선택 항목 `effective_to`를 사용한다. 직원은 본인 항목만 관리하고, 관리자는 같은 사업장 직원의 항목을 관리한다. `00:00~00:00`은 24시간을 뜻한다. 외부 엔진은 등록된 반복 요일과 날짜별 불가 요청을 함께 반영한다.

규정 종료는 `company-policies/{id}/end/`에 `expected_revision`과 `end_date`를 POST한다. 종료일은 마지막 적용일이다. 승인된 법령 연결 규칙에 쓰이는 규정은 종료할 수 없다. `rules/{id}/`에서 검토 대기 규칙을 PATCH 또는 DELETE할 수 있다.

1. 직원이 계정을 만든 뒤 사용자 번호를 관리자에게 전달한다. 관리자가 `memberships/`에 `role`을 employee 또는 manager로 지정해 추가한다. 계정 번호와 소속 번호는 다르다.
2. `employees/`에 동일 사업장 소속 번호를 연결한다. 최초 미연결 상태는 null로 두고, 연결 후 다른 계정에 이력을 넘길 수 없다. 자격은 `["general","qualified"]`처럼 중복 없는 문자열 배열로 저장한다. 직원 비활성화는 배정 대상을 바꾼다. 사업장 접근 자체를 중지하려면 해당 소속도 비활성화한다.
3. 근로계약 기간은 양 끝 날짜를 포함한다. 종료일이 없으면 null로 둔다. 중복 기간은 금지한다.
4. 교대와 교대별 수요를 등록한다. 날짜는 YYYY-MM-DD, 시각은 한국 시각 HH:mm이다. 자정을 넘기는 교대는 cross_midnight를 true로 설정한다. 휴게가 없으면 break_minutes는 0, break_start는 null이다. 자격별 인원은 `{"qualified":1}`처럼 입력한다. 최소 인원은 목표 이하로 지정한다.
5. 선호 입력 형식은 팀 검토용 초안이다. prefer_shift, avoid_shift, unavailable_shift는 shift_id가 필요하다. prefer_off, unavailable_day에는 null을 보낸다. 근무 불가 요청은 relaxable을 false로 설정한다. 시간대별 반복 가용성은 별도 합의가 필요하다.
6. 관리자만 규정을 등록하며, 규칙은 pending으로 생성한다. `rules/{id}/approve/`에 expected_revision을 POST한다. 승인자는 서버에서 정한다. 실험 승인은 parameters.demo_only로 표시한다. 승인 이력은 유지한다. 승인과 법령 검증은 별개이며 운영 확정은 막혀 있다.
7. 근무표를 등록하고 새 버전을 요청한다. 생성 및 조율 계약은 contracts 디렉터리를 참고한다.

### 교대 생성 예시

`POST /api/v1/workplaces/1/shifts/`

```json
{
  "expected_revision": 4,
  "code": "D1",
  "start_time": "06:00",
  "end_time": "14:00",
  "break_minutes": 60,
  "break_start": "11:00",
  "cross_midnight": false
}
```

### 실행 규칙 등록 예시

`POST /api/v1/workplaces/1/rules/`

```json
{
  "expected_revision": 5,
  "rule_type": "DAILY_MAX",
  "parameters": {"minutes": 480},
  "priority": "hard",
  "relaxable": false,
  "law_version_id": null,
  "company_policy_id": 1
}
```

예시 수치는 실험용이다. 회사 규정이나 법령 참조는 선택 사항이며, 연결하는 경우 실제 ID가 필요하다. hard는 완화할 수 없다. soft는 선호 PREFERENCE와 형평성 FAIRNESS에 사용하며 법령 조문을 연결할 수 없다. 두 선택 규칙의 parameters는 빈 객체를 사용한다. 필수 규칙은 독립 검증기가 지원하는 키만 입력할 수 있다. 전체 키는 backend/planner/validators.py의 HARD_RULE_FIELDS를 참고한다. BREAK_COVERAGE의 shift_families는 사업장 교대 ID 문자열을 키로, 명시된 근무군 이름을 값으로 받는다. WEEKLY_REST의 paid_rest_weekday_by_employee는 직원 ID 문자열을 키로, 월요일 0부터 일요일 6까지 정수를 값으로 받는다.

## 검증

backend에서 `pytest -q planner/test_crud.py`를 실행한다. 인증이 완료된 상태의 APIClient로 소속과 역할, 마지막 관리자, 교차 사업장 FK, 본인 범위, 계약·근무표 중복, 자정과 휴게, 참조된 교대 변경 차단, 선호와 근무 불가, 규정 버전, 승인자, 개인정보 노출 및 실패 시 revision 롤백을 검증한다. 세션 통합 테스트는 CSRF 발급, 회원가입, 사업장 생성, 관리자 본인 직원 등록, 계약, 교대, 수요 등록과 근무표 생성을 순서대로 수행한다. 마지막 POST는 CSRF 헤더가 없을 때 거부되고 정상 헤더가 있을 때만 성공하는지 확인한다.
