# Django와 팀장 서버의 연동 초안

현재 어댑터는 실제 GENERATE 응답의 부족 슬롯을 요청의 날짜·교대·최소 수요와 대조해 저장한다. 엔진의 해제·추가 근무·휴게 수정 제안은 개수만 전달하므로 Django의 승인·동의 대상은 생성되지 않는다. [최신 ZIP 비교와 검증](../docs/TeamIntegration.md)

2026-12-22 로컬 HTTP 재검증에서 OpenAPI 200과 합성 GENERATE의 200·OPTIMAL·배정 33건을 확인했다. 같은 엔진이 REPAIR와 LEAVE_CHECK에는 501을 반환했다. 팀장 연동 항목은 내부 인증, 두 미지원 연산, 적용 법령과 규칙의 확인 응답이다. [법령 변수 계약](LAW_RULES.md) · [검증 기록](../docs/Verification.md)

역할별 화면 작업의 격리 Django→실제 엔진 재확인에서 하루 목표·최소 인원 각 1명인 합성 수요에 2배정이 돌아왔다. Django는 실제 실행 초안(201)으로 저장했고, 확정 요청은 409였다. 팀 확인 항목에는 목표 인원 초과 배정의 허용 여부와 요청·응답에서 이를 제어하는 필드를 추가한다.

## 팀장 ZIP의 최초 생성 연결

`README.zip`의 Django 쪽 입력·응답 매핑을 `planner/engine_adapter.py`에 반영했다. 동일 장비의 권한이 제한된 실험 환경에서 팀장 엔진을 기동한 뒤 Django `.env`에 `APP_MODE=demo`, `AI_MOCK=0`, `AI_CONTRACT=engine`, `AI_SERVER_URL=http://127.0.0.1:8001`을 설정한다. 엔진 경로는 기존 `POST /internal/v1/solve`다. 기본 모의 시연은 `AI_MOCK=1`로 유지되며 `AI_CONTRACT=draft`는 기존 웹 초안 계약이다.

실제 생성 실험에는 별도 사업장에 당일 종료 교대, 기간 전체에 유효한 직원별 계약 1건, 자격 조건 없이 최소·목표 인원이 같은 수요, 승인된 최소 휴식·최대 연속 근무일 규칙을 등록한다. 최대 31일, 종일 근무 불가와 승인된 휴가의 시간대를 근무 가능 조건에 반영한다. 야간·유급휴게·주휴·이전 근무 이력·REPAIR·LEAVE_CHECK 등 미지원 입력은 Django가 차단한다. 기존 v4 시연은 모의 모드를 사용한다.

이 엔진 버전은 응답에 웹 요청 식별자나 입력 해시를 포함하지 않는다. 어댑터는 같은 HTTP 요청의 응답을 웹 형식으로 변환하며 절차 식별자는 로컬에서 연결한다. 엔진 인증 지원 전까지 요청은 직접 루프백 연결로 제한한다. 저장 전에 기존 Django 배정·사업장·변경 번호 검증을 적용하며 엔진 생성 결과는 실험용 초안으로만 보관한다.

첨부 v4 api/README와 요청·응답 예시를 바탕으로 추가 필드를 제안한다. **합의 전 초안**이며 이 디렉터리의 두 JSON은 개인 정보가 없는 자체 합성 예시다. solve_response.json은 실패 흐름을 보이기 위한 모의 데이터다. 배정 불가능성을 증명하지 않는다.

## 복원본 FastAPI 실측

현재 실행 경로는 `backend/`이며 엔진 가상환경에서 `python -m uvicorn engine.api.main:app --host 127.0.0.1 --port 8001`을 실행한다. 원본 검수에서는 18001을 사용했다. `/docs`와 `/openapi.json`은 각각 200이고, 공개 스키마의 업무 경로는 `POST /internal/v1/solve` 하나다. 직접 예시 두 건의 응답은 200, `OPTIMAL` 배정 33건과 `INFEASIBLE` 배정 0건이다. 둘 다 `demo_only=true`였다.

| 구분 | 실측 및 코드 대조 | 연결 조건 |
|---|---|---|
| 인증과 상관관계 | FastAPI 라우트에 Bearer 검사가 없다. 응답에도 `request_id`, `revision`, `workplace_id`, `schema_version`, `input_hash`의 왕복과 `mock`·`solver_run`이 없다 | 팀장 측 내부 인증과 응답 식별자 구현, Django에서 일치 및 자료형 재검사 |
| 요청 | 웹 초안이 422를 반환했다. `horizon`, 단일 `law_version`, 직원 `emp_id`, 교대 `code`·분 단위 경계, 수요 `date`·`shift_code`·`required_count`가 다르다 | 사업장별 ID 왕복, 계약기간과 복수 자격 매핑, 누락 가용성 처리에 합의 |
| 제약 | 엔진은 당일 0~1440분을 지원하고 미제출 가용성을 근무 불가로 본다. 웹은 야간과 휴게 시작, 기간별 계약, 승인 휴가·이력, 최소 수요와 목표 수요를 구분한다 | 이력과 휴가·최소 수요의 의미가 유지되는 범위를 먼저 확정 |
| 응답 | 엔진 배정은 `date`, `emp_id`, `shift_code`, `worked_minutes`, `is_fixed`다. `conflicts`, `shortages`, 단일 `suggestion`은 웹의 `proposals` 및 독립 검증 계약과 다르다 | 계산 상태별 의미, 배정 ID 대응, 최대 두 대안, 동의·재계산 절차에 합의 |
| 조율·법령 | 지원되는 형식으로 보낸 LEAVE_CHECK·REPAIR는 501, 내부 법령 갱신 경로는 404다. 팀장 Django에 별도 법령 조회 경로 `/api/laws/`와 `/api/laws/labor-standards/`가 있다 | 법령 조회와 수집·시행일 검증을 연결할 정식 서비스 경계, 조율과 GMS 계약을 정의 |

현재 Django에서 운영에 연결 가능한 계산 기능은 없다. 독립 FastAPI 생성은 합성 예제로 재현할 수 있다. 실제 요청의 422를 Django가 502로 처리하고, 미실행 주소에서는 503을 반환했다. 격리 DB에서 이전 버전 5개와 배정 1,680건의 전체 행을 전후 대조했다. 변환에 필요한 의미가 합의되면 Django HTTP 연동 계층에서 명시적으로 변환하고 새 응답 계약을 회귀 검증한다. 기존 사업장 데이터의 스키마 변경은 현재 필요하지 않다.

FastAPI가 실행 중일 때 프로젝트 루트의 별도 Git Bash에서 아래를 실행한다. 포트를 바꿨다면 주소를 맞춘다.

```bash
curl -fsS http://127.0.0.1:8001/openapi.json
curl -sS -i -H 'Content-Type: application/json' \
  --data-binary @backend/engine/tests/sample_generate_request.json \
  http://127.0.0.1:8001/internal/v1/solve
curl -sS -i -H 'Content-Type: application/json' \
  --data-binary @contracts/solve_request.json \
  http://127.0.0.1:8001/internal/v1/solve
```

## 연결

1. 박종현 담당 서버에서 별도 환경에 GMS_API_KEY, GMS_BASE_URL, GMS_MODEL, LAW_API_OC와 내부 인증키를 둔다. 팀장 전체 원본은 프로젝트 밖 보관본에 있으며 실행에는 `backend/engine/`을 사용한다. 실제 키는 넣지 않았다.
2. Django backend/.env에서 APP_MODE=demo를 유지한다. 계약 합의 후 AI_SERVER_URL에 내부 서버의 기본 주소, AI_INTERNAL_TOKEN에 같은 인증키를 넣고 AI_MOCK=0으로 재시작한다. 기본 주소는 로컬 8001번이다. 다른 서버와 통신할 때는 HTTPS를 사용한다. Vite에는 토큰을 두지 않는다.
3. Django가 Authorization Bearer 인증으로 POST /internal/v1/solve를 호출한다. 연결 3초, 읽기 45초, 리디렉션 불허. 일반 Vue 요청은 60초, 두 진단을 실행하는 연차 분석은 110초다. 외부 호출 중 DB 잠금을 유지하지 않는다.
4. backend/planner/solver_payload.py의 payload, solve와 solver.py의 checked, finish가 교체 지점이다. 업무 DB의 쓰기 권한은 Django에만 있다. 로컬 HTTP 대역 검사는 `pytest -q planner/test_contract_http.py`로 실행한다.

## 계산 계약

- 모든 호출은 schema_version, request_id, workplace_id, revision, input_hash를 같은 타입과 값으로 회신한다. 스키마 초안은 1-draft다. request_id와 input_hash를 뺀 요청에 대해 키 정렬, UTF-8, ensure_ascii=False, 공백 없는 구분자로 SHA-256을 계산한다. ORM 목록은 ID 순, 배정은 직원 ID와 근무일 순이다. 시간대 Asia/Seoul, 기간 양 끝 포함, 시간 구간은 종료 미포함, 정수 분을 쓴다.
- mode는 GENERATE, REPAIR, LEAVE_CHECK다. operation은 generate, calculate, finalize다. 합성 원안은 NOT_RUN이며 실제 응답에서 이 상태를 허용하지 않는다. 시험용 시간 예산은 직원 100명 미만 10초, 그 외 30초다.
- 입력 배열은 solve_request.json을 기준으로 한다. 직원은 ID와 활성 상태·자격만 전송한다. approved_leave는 신청 번호와 직원 번호, 시작·종료 시각을 사용한다. 법령·회사 규정은 식별자, 시행일과 본문 해시를 기록한다. 조율은 기준 버전, event, baseline, fixed_assignments, accepted_changes, relax_preference_ids를 추가한다. 이력은 historical_assignments로 통합한다. historical_work_minutes와 이중 집계하지 않는다.
- 실제 서버는 mock=false, solver_run=true와 status를 반환한다. OPTIMAL과 FEASIBLE에는 validation.pass=true가 필요하다. assignments의 각 행은 employee_id, work_date, shift_id 세 키만 가진다. INFEASIBLE과 UNKNOWN에는 배정을 넣지 않는다. UNKNOWN이면 시간 제한 등으로 판단하지 못한 상태다. 부정확한 ID·해시·형식 및 독립 검증 실패는 502로 저장을 거부한다.
- calculate 성공 시 proposals 배열 각 항목에 전체 assignments, relax_preference_ids, 선택 explanation을 제공한다. initial은 빈 원안으로 변경 횟수를 산정하지 않는다. 완화는 조율 가능한 선호만 허용한다. UI 시연은 최대 두 가지 선호를 비교한다. 기획서 기준에 맞춰 한 번에 1~2개만 받는다. 성공 응답의 validation과 대안에 명시된 validation은 pass=true이고 violations 및 errors가 생략되거나 빈 배열이어야 한다. 한 건이라도 어기면 전체 저장을 거부한다. 개별 검증 필드 의무화 여부는 팀에서 합의한다.
- finalize는 전체 assignments와 relax_preference_ids를 반환한다. OFF는 변경에서 새 교대가 null이다. 변경 대상 전원의 동의 및 대안 해시를 확인한다. 배정이나 조건이 달라지면 새 대안으로 돌아간다. 설명 생성 실패 시 설명은 빈 문자열로 두고 유효한 계산 결과는 보존한다.
- 승인 전 연차 분석은 [Leaves.md](../docs/Leaves.md)의 individual, combined 진단 계약을 참조한다. 실제 근무 이력의 완전성은 확인하지 않았으므로 history_complete=false다.

## 법령

`python manage.py refresh_laws 2027-01-04 2027-01-31`은 Django에서 국가법령정보센터의 목록과 본문 API에 직접 연결한다. 수집 인증은 `LAW_API_OC`이며 웹의 계산 모의 모드와 별개다. [법령 변수 계약](LAW_RULES.md)

동일 법령·조문·시행일에 다른 본문이 오면 전체 저장을 롤백한다. VERIFIED라는 문자열만으로 운영 승인하지 않는다. 서버 상태와 시행일별 최신성 대조, /internal/v1/laws/validate, 개정 구간의 분할, 관리자 검토 증빙 저장은 통합 대기다.

## 합의할 사항

- 최종 경로·인증키 순환·스키마 버전과 상태명, 오류 형식, violations, 충돌 근거와 stages의 목적값·bound, 취소·재시도 방식
- 자연어 요청의 개인정보 제거 방식과 구조화된 선택 조건 목록, GMS 실패와 계산 실패 분리, 기존 관통 프로젝트 AI 모듈 재사용 증빙
- 연차 사전 진단에서 필요한 자격·근무군, 실제 근무 이력과 예정표의 우선순위, 고정 배정·휴무 및 직원 동의 범위
- 적용일별 법령과 규칙의 검증 주체, 최신성 유효기간, 조건 변경 시 검토 절차와 운영 차단 해제 기준

## 웹의 승인 전 휴가 검토 경로

웹 화면의 review_pending 및 approve_leave는 Django가 처리한다. 외부 계산에는 기존 LEAVE_CHECK 요청의 event.parameters.pending_ids와 가정용 approved_leave를 사용한다. 대기 휴가를 DB에서 미리 승인하지 않는다. 승인 전 검토와 재계산 중 사건별 pending_ids 해석은 팀장과 실제 결합 시 확인한다. 내부 예제 JSON, 팀장 구현과 인증 방식은 그대로 유지했다. 로컬 HTTP 대역은 고정 사례로 요청 형식과 저장 흐름을 검증한다.

## 2026년 12월 21일 통합 전 입력 비교

팀장 측 cms_generate_request.json과 실험용 입력 5개를 읽어 확인했다. 6개 모두 GENERATE이며 최상위 키 집합이 같다. 실험 데이터에 기록된 원본 입력 해시가 제공된 파일과 일치했다. 실험 데이터의 solver_executed 값은 false였다. 이 표는 직접 계산 입력 예시와 Django가 송신하는 JSON의 차이를 담았다. 실제 FastAPI의 변환 처리 여부는 서버 소스와 요청 모델이 있어야 알 수 있다.

| 구분 | Django 웹 요청 | 엔진 직접 입력 예시 | 통합 시 확인 |
|---|---|---|---|
| 직원·계약 | 정수 id, skill_codes 배열, 별도 contracts | 문자열 emp_id, name, role, max_weekly_minutes | ID 왕복, 복수 자격과 적용 기간별 계약 처리. 실명은 송신하지 않음 |
| 날짜·시간 | start_date, end_date, start_time, end_time, break_start, cross_midnight | horizon, start_minute, end_minute, break_minutes | 분 단위 변환, 자정 경계와 휴게 시작 시각 처리 |
| 인력 수요 | shift_id, minimum_staff, target_staff, skill_requirements | shift_code, required_count, required_role | 최소·목표 인원의 구분, 자격별 중복 집계 방지 |
| 가용성·휴가 | preferences, unavailable, approved_leave, fixed_assignments | availability의 windows와 preferred_shift_codes | 미입력과 근무 불가 구분, 승인 휴가와 고정 근무 유지 |
| 규칙·법령 | verified_rules, law_versions, company_policies | rules, law_version | 승인과 효력 검증 주체. 확인되지 않은 값을 승인으로 바꾸지 않음 |
| 응답·조율 | revision, input_hash, request_id, operation, event와 동의 범위 | 제공된 예시는 최초 생성 입력만 포함 | 실제 응답 및 오류 형식, LEAVE_CHECK와 REPAIR, 재계산 경로 확인 |

별도로 전달받은 실험 데이터는 이 패키지에 포함하지 않는다. 팀장 원본에 포함된 예제는 그대로 보존한다. 실제 통합 시 팀장 서버의 경로와 요청·응답 모델을 먼저 대조하고, 변환이 필요하면 한쪽에서만 수행한다. 계약이 맞지 않는 필드를 임의로 버리거나 빈 값으로 채우지 않는다. 기존 예제 JSON과 운영 차단 조건은 유지했다.
