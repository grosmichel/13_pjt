# 웹 API

## 사업장 게시판

기존 `posts/`의 조회·작성·상세·댓글은 공개 게시판을 대상으로 한다. 동일 구조를 `workplaces/{wid}/posts/`에 추가했다. 소속 검사는 목록·게시글·댓글 요청에 모두 적용한다. `category` 기본값은 `discussion`이며 `notice` 작성과 변경에는 현재 사업장 관리자 자격이 필요하다. 수정·삭제는 기존 작성자 제한을 따른다. 본문에 사업장이나 작성자 ID가 들어와도 URL에서 확인한 사업장과 세션 작성자를 사용한다.

모든 경로의 시작은 `/api/v1/`이며 마지막 슬래시를 포함한다. 로그인 세션과 JSON 객체를 사용한다. GET auth/csrf/에서 쿠키를 받고 쓰기 요청에는 현재 csrftoken 값을 X-CSRFToken 헤더로 보낸다. 로그인 시 토큰이 회전한다. 브라우저에서 본인 계정 번호는 헤더의 사용자 이름으로 확인한다.

목록은 별도 표시가 없으면 count, next, previous, results 형태다. page는 1부터, page_size는 기본 20, 최대 100이다. 오류는 code, message, details로 반환한다. 입력 400, 세션·CSRF·역할 403, 범위 밖 404, 잘못된 메서드 405, 상태·입력 변경 409, 내부 응답 오류 502, 연결 실패 503, 시간 초과 504를 구분한다. 실패 후 최신 상태를 확인하고 같은 명령을 재전송할 때는 기존 request_id와 입력을 유지한다.

## 공통 경로

| 메서드 | 경로 | 입력과 반환 |
|---|---|---|
| GET | auth/csrf/ | 익명 허용, csrfToken |
| POST | auth/signup/ | username, email, password, password_confirm, account_type. `employee`는 이메일 초대용 계정이며 `manager` 또는 기존 클라이언트의 생략은 사업장 생성 가능. 201과 세션 |
| POST | auth/login/ | username, password. 200과 세션 |
| POST | auth/logout/ | 204. 세션 비교 목록 초기화. 개인 작업공간 사본 유지 |
| GET, PATCH | auth/me/ | id, username, email, mode, mock. PATCH는 email만 수정 |
| POST | auth/password/ | current_password, password, password_confirm. 성공 204와 현재 세션 갱신, 다른 세션은 만료 |
| POST | auth/deactivate/ | current_password. 성공 204와 로그아웃, 활성 관리자 소속이 있으면 409 |
| POST | auth/invitations/accept/ | 로그인 후 이메일 링크의 token 제출. 일치하는 이메일이면 직원 소속과 직원 연결을 생성. 최초 201, 이미 연결된 같은 소속 200 |
| GET, POST | workplaces/ | 소속 목록 또는 name, industry, headcount, work_system으로 생성. 최초 사용자가 관리자 |
| GET, PATCH | workplaces/{wid}/ | 소속 조회, 관리자만 expected_revision과 변경 필드 전송 |
| GET | workplaces/{wid}/schedules/{sid}/planning-history/ | 관리자만 사용. 시작 전 7일 범위와 해당 사업장 확정표의 직원·날짜, 직접 보완 가능 여부 |
| GET | workplaces/{wid}/employees/{eid}/availability/ | 관리자만 사용. start_date, end_date로 최대 31일 조회. 등록 계약·교대 수요·근무 요청·승인 휴가·확정 배정에 따른 날짜별 교대 후보 |
| POST | workplaces/{wid}/invitations/ | 관리자만 사용. employee_id, email. SMTP 전송 요청 성공 202, 메일 설정 또는 전송 실패 503 |
| GET | workplaces/{wid}/data/ | 관리자용 건수, 변경 번호, 현재 계약 누락, 최근 휴가 신청 시각, 교대별 집계 |
| POST | workplaces/{wid}/data/employees/preview/ | 관리자만 사용. csv 문자열을 검사하고 정규화한 rows와 revision 반환 |
| POST | workplaces/{wid}/data/employees/import/ | csv와 미리보기 expected_revision. 성공 201, 변경 번호 불일치 409 |
| GET | workplaces/{wid}/data/export/{kind}/ | 관리자만 사용. employee-template, employees, contracts, schedules, leaves, adjustments UTF-8 CSV |
| GET | law-versions/ 및 law-versions/{id}/ | 조문, 시행일, 출처와 수집 시각. law_name과 effective_date로 검색. 지정일까지의 기록이며 최신성은 별도 검토 |
| GET | datasets/ | 제목, 이용조건, 출처, 버전, 사례 수 |
| GET | datasets/{id}/scenarios/ | q는 사례키 부분 검색. country, job_code 선택 |
| GET | datasets/scenarios/{id}/ | 개인·기관 연결 키와 내부 행 번호를 뺀 상세 |
| GET | datasets/recommendations/ | dataset_id, working_minutes 1~1440, 선택 job_code, limit 1~20. 전체 후보 수와 상위 결과 |
| GET, POST, DELETE, PUT | datasets/references/ | 세션 비교 배열. 추가 시 scenario_id와 working_minutes, 제외 시 scenario_id. PUT은 `{"items":[{"scenario_id":1,"working_minutes":420}]}` 형식의 전체 교체. 최대 20건 |
| GET, POST, PATCH, DELETE | datasets/workspace/ | 계정별 서버 사본 배열. POST는 scenario_id와 working_minutes, 선택 note. PATCH는 id, version, working_minutes, note. DELETE는 id와 version. 최대 20건, 1~1440분, 메모 300자. 중복·이전 버전 409, 타 사용자 사본 404, 저장 실패 503 |
| GET, POST | posts/ | q 본문 검색. 생성 시 title, content |
| GET, PATCH, DELETE | posts/{id}/ | 상세. 작성자만 수정·삭제. 삭제 시 댓글도 삭제 |
| GET, POST | posts/{id}/comments/ | 목록 또는 content 등록 |
| GET, PATCH, DELETE | posts/{id}/comments/{cid}/ | 댓글 상세. 작성자만 수정·삭제 |

## 사업장 경로

아래 경로는 `workplaces/{wid}/` 뒤에 붙인다. [소속·직원·계약·교대·수요·선호·규정·규칙](CRUD.md)과 [연차·검토·복구](Leaves.md)는 별도 문서에 필드와 예외를 정리했다. 계산 입력을 바꾸는 요청에는 사업장 상세에서 받은 expected_revision 정수가 필요하다. R은 expected_revision, T는 R과 request_id, H는 proposal_hash를 뜻한다.

| 메서드 | 상대 경로 | 동작 |
|---|---|---|
| GET, PATCH | environment/ | 관리자. revision, shifts와 demands 배열. PATCH는 R과 변경 배열을 받으며 id가 있으면 수정하고 없으면 추가한다. 한 행이라도 오류가 나면 전부 롤백 |
| POST | rules/{id}/approve/ | 관리자 R. 승인자 서버 기록. 실험 규칙은 demo_only |
| GET | planning-summary/ | 관리자. 활성 계약 보유 직원 수와 법령 조문, 승인 규칙 개수. 선택 기간 충족 여부는 별도 검증 |
| GET | schedule-options/ | 관리자. 배정을 제외한 기준 버전 ID, 상태, 기간과 확정 가능 여부 |
| GET, POST | schedules/ | 관리자. 시작·종료일과 R로 기간 생성 |
| GET, DELETE | schedules/{sid}/ | 관리자. DELETE는 R, 버전 없는 draft 한정 |
| GET | schedules/{sid}/versions/ | 관리자. 최신순 버전, 부모, 배정, 검증 지표, 모의 여부, 확정 가능 여부 |
| POST | schedules/{sid}/generate/ | 관리자 T. 선택 historical_assignments 배열. 성공과 계산 실패 버전 모두 201, 같은 요청 재조회는 200 |
| POST | schedules/{sid}/versions/{vid}/confirm/ | 관리자 T. 입력과 결과 재검증 후 실험 확정. 모의 응답 금지 |
| GET | my-schedule/ | 직원 본인의 확정 배정만 표시. leave_conflict, needs_repair 확인 |
| GET, POST | adjustments/ | 관리자. R, base_version_id, event_type, event_parameters, user_request, 선택 leave_request_id. GET에 summary=1 사용 시 대안 수와 상태만 요약하고 개인별 변경은 생략 |
| GET | adjustments/{aid}/ | 관리자. 기준 버전과 대안·동의 상태 |
| POST | adjustments/{aid}/calculate/ | 관리자 T. 대안별 전체 배정을 검증해 제안 저장 |
| POST | adjustments/{aid}/proposals/{pid}/select/ | 관리자 R. 영향 직원의 대기 동의 생성 |
| GET | my-consents/ | 본인 변경과 선택 선호, 본인 후보 배정, H |
| POST | adjustments/{aid}/proposals/{pid}/consent/ | 본인 H와 decision을 accepted 또는 rejected로 지정 |
| POST | adjustments/{aid}/proposals/{pid}/finalize/ | 관리자 T와 H. 전원 동의, 재계산, 변경 시 재동의. 모의 결과는 미리보기만 |

historical_assignments의 각 행은 employee_id, shift_id, work_date다. 기간 직전 7일에 한해 등록 교대에 맞는 이력을 입력한다. 다른 확정표와 직원·날짜가 겹치면 거부한다. 조회한 이력과 입력 이력을 합쳐 버전 스냅샷에 저장한다. 새 최초 계산은 독립 입력이므로 필요한 이력을 다시 제출한다. 기존 버전에서 출발한 조율은 기준 버전의 수동 이력을 계승한다.

event_type은 initial, absence, leave, repair다. absence의 event_parameters에는 employee_id와 work_date를 넣는다. initial과 repair는 빈 객체다. leave는 기본적으로 승인된 leave_request_id와 빈 객체를 사용한다. 승인 전 검토는 대기 중인 leave_request_id와 `event_parameters={"review_pending":true}`를 보낸다. 초안에서는 비교만 가능하다. 확정표에서 해당 대안을 최종 선택하고 동의를 받았다면 finalize에 `approve_leave=true`를 명시한다. user_request는 관리자 기록으로 저장하며 원문을 외부로 자동 전송하지 않는다.

## 조율 조회 시 휴가 상태

휴가 조율의 목록·요약·상세에는 연결된 실제 신청 상태 leave_status와 계산이 막힌 경우의 안내 calculation_blocked_reason이 포함된다. 승인 전 조율 표시가 없는 기존 요청에 대기 휴가가 연결돼 있으면 신청 확인 링크를 표시한다. 같은 사업장의 상태가 맞지 않는 요청은 외부 호출 전에 409를 반환한다. 다른 사업장의 신청은 조회 범위에 포함하지 않는다. 명시적인 review_pending 경로는 기존의 대기 휴가 검사를 유지한다.
# 근무표 버전과 개인 달력

- `DELETE /api/v1/workplaces/{wid}/schedules/{sid}/versions/{vid}/`는 같은 사업장 관리자가 JSON `expected_revision`을 보낼 때 사용할 수 있다. 삭제 가능한 초안·실패 버전은 목록에서 제외하고 204를 반환한다. 확정·이전 확정·시연 원본·휴가 또는 조율에서 참조하는 버전은 409로 보호한다. 기존 계산 요청 식별자로 폐기 버전을 다시 받을 수 없다.
- `GET /api/v1/workplaces/{wid}/my-calendar/?month=2027-01-01`은 서울 시간 기준의 월 시작일을 받는다. 현재 계정과 연결된 활성 직원에 대해 확정 배정, 적용 기간, 본인 승인·대기 휴가, 해당 배정의 교대 정보를 반환한다. 개인 응답 캐시는 금지한다.

# 회사 규정·규칙 변경

관리자는 참조와 계산 이력이 없는 회사 규정 버전을 PATCH 또는 DELETE할 수 있다. 제목 변경은 새 버전 등록을 사용한다. `POST /api/v1/workplaces/{wid}/company-policies/{id}/end/`는 `expected_revision`과 `end_date`를 받아 마지막 적용일을 저장한다. 승인된 법령 연결 규칙의 근거에 해당하는 규정은 종료할 수 없다.

관리자는 검토 대기 규칙만 상세 API에서 PATCH 또는 DELETE할 수 있다. 기존 승인·계산 이력의 식별자와 입력 스냅샷은 보존한다. 기간 중 규정이 종료되는 근무표 요청은 기간을 나눌 수 있도록 충돌 응답을 반환한다.

## 실제 엔진 근무표 검토

`POST /api/v1/workplaces/{wid}/schedules/{sid}/versions/{vid}/review/`는 빈 JSON 객체를 받는다. 현재 사업장의 관리자만 실제 엔진의 배정 또는 생성 실패 버전에 저장된 해결안을 검토할 수 있다. Django는 배정 해시와 버전을 다시 확인한 뒤 검토 의견을 해당 버전에 저장한다. 배정의 확정 상태는 그대로 유지한다.

