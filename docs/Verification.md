# 웹과 DB 검증 기록 · 2026년 12월 21일

## Windows 복원본 전체 재검사

Git Bash, Python 3.11.9, Node 24.18.0, Vite 8.4.4에서 재검사했다. 웹 루트에는 .git이 없어 웹의 미커밋 목록을 조회할 수 없었다. 팀장 저장소 HEAD는 `b5b31d9`이고 시작과 종료 검사에서 작업 트리가 깨끗했다. 검수의 Django·Vue·FastAPI 포트는 18000·15173·18001이다. 기존 포트의 프로세스와 기존 업무 DB는 검수용으로 사용하지 않았다.

| 대상 | 상태 | 새로 확인한 결과 |
|---|---|---|
| Django와 SQLite | 완료 | 의존성 검사, `manage.py check`, `makemigrations --check --dry-run`, 빈 DB migration 성공. pytest 110 통과, MySQL 전용 3건 건너뜀 |
| MySQL 8.0.37 | 완료 | 별도 루프백 인스턴스에 빈 DB 생성, UTC→서울 09:00 변환, migration 및 차이 검사 성공. 113 통과. DB 26개 테이블 적재·재적재 4,616건, 오류 0건. 첫 실행의 pytest 캐시 경고와 Windows 파일 잠금은 캐시 비활성화와 DB 정상 종료를 적용해 최종 실행에서 해결 |
| 데이터 | 완료 | 원본 v4 CRC 113파일, CMS 100,000행에서 직원·일 99,630건 대조, 추천용 1,000건. 원본 SQL 26개 테이블과 양쪽 DB의 PK·FK·제약·중복 및 롤백 회귀 통과. 법령 저장 행 0건 |
| 프론트 빌드 | 완료 | 활성 Vite가 잠근 바이너리 때문에 작업 폴더의 `npm ci`는 EPERM. 잠금 파일을 복사한 격리 경로에서 `npm ci`와 `npm run build`가 통과했다. 작업 폴더의 의존성도 복구한 뒤 빌드했으며 두 빌드 모두 131모듈과 동일한 출력 파일을 생성했다 |
| 브라우저 | 완료 | 3개 시나리오 통과. v4 모의 시연, 잘못된 해시·UNKNOWN HTTP 대역, 사전 휴가 신청부터 직원 2명 동의·420분 1회 차감·이전 버전 비교까지 검증 |
| 실제 FastAPI와 팀장 Django | 부분 완료 | 팀장 의존성 검사 정상. 엔진 26 통과, Starlette TestClient 사용 중단 예정 경고 1건. 팀장 Django 법령 단위검사 13 통과. 실제 엔진 HTTP 결과는 [계약 실측](../contracts/README.md#복원본-fastapi-실측) 참조. 법령 단위검사는 외부 호출 증거와 별개 |
| 실제 HTTP 연계 | 부분 완료 | 생성 예제 OPTIMAL 33건, 불가능 예제 INFEASIBLE 0건. Django 초안 422→502, 오프라인 주소 503, 기존 버전 5개와 배정 1,680개 전체 행 보존. 504는 백엔드 테스트로 확인 |
| 실제 운영 | 미완료 · 팀장 담당 및 공동 | 실제 법령 자격증명·GMS 호출과 모듈 재사용, 실제 사업장의 근무 이력 완전성, 인증과 계산 계약, 강사 확인·GitLab 제출·발표·실기기 검증 대기 |

Windows에서 생긴 테스트 실패는 재현 조건을 고쳤다. 기본 포트 사용 중에는 Vite와 Django를 독립 포트로 띄웠다. 새 Vite origin은 개발 모드에서만 CSRF 허용 목록에 추가했다. Windows의 Django shell 표준 입력 문제는 임시 스크립트 실행으로 해결했다. Chrome 실행 시 Linux 전용 옵션을 빼고, SQLite 연결은 정리 전에 닫는다. 사용자 화면은 근무표 조회 기간 안에서 날짜를 이동하도록 보완했고 주간·월간 선택 상태와 표 헤더 역할을 보조 기술에 전달한다. 집계 대상이 없는 대시보드는 상태 문장을 표시한다.

### 기능별 근거

| 범위 | 상태와 검증 |
|---|---|
| 가입·로그인·로그아웃·세션, 역할·사업장 경계 | 완료. `test_web.py`, `test_crud.py`에서 잘못된 비밀번호·CSRF·소속·교차 FK·마지막 관리자·다른 계정 사본 접근을 검사했다 |
| 사업장·직원·계약·근무조건 | 완료. 교대 및 인력 수요의 원자적 변경, 근로계약 중복, 참조된 교대 변경, 야간·휴게, 규칙 승인과 조회를 검사했다. 반복 가용 시간대 및 복수 자격 인정은 계약 과제다 |
| 근무표 조회·편성·버전·이력 | 부분 완료. 주간·월간·직원별 배정, 오류·미결정 상태, 표 보존과 동시 확정을 검증했다. 수동 이력은 직전 7일의 등록 교대이며 실제 출퇴근 완전성 검증이 남았다 |
| 휴가·잔여·승인·반려·철회·복구 | 완료. 경계 시각과 만료·잔여 부족·중복 승인, 자정 근로분, 장부 단일 차감과 저장 실패 롤백을 검사했다. 승인 휴가 실서버 대체 편성은 팀장 담당이다 |
| 조건 조율·동의·재편성 | 부분 완료. 대안 검증, 권한, 무효 대안, 거절·재동의, 동시 확정은 웹 또는 HTTP 대역에서 통과했다. 실제 REPAIR 및 LEAVE_CHECK는 501이다 |
| 비교 목록·개인 작업 공간·커뮤니티·추천 | 완료. 비교 복원·재로그인, 타 계정 격리, 글·댓글 작성 및 권한, CMS 근로분 순 추천을 검증했다. 원본에 대한 실서비스 재배포와 핵심 데이터 인정은 제출 전 확인한다 |
| 화면·사용성 | 부분 완료. 관리자 1366px 및 직원 390px, 사전 신청 320px, 승인 전 조율 360px의 브라우저 흐름을 검사했다. 전 화면의 키보드 및 색상 대비 실측, 실제 휴대폰은 미검증이다 |

Windows에서 재검증한 화면은 [관리자 주간표](evidence/windows-week.png)와 [직원 빈 집계](evidence/windows-staff.png)다. 두 화면은 v4 합성 시연에서 캡처했다.

### 재현 명령과 보존 확인

원본 ZIP과 SQL을 로컬 `data/`에 보관한다. 개발 서버 실행과 실험 계정은 [README](../README.md)를 참고한다. 아래 명령의 SQLite는 별도 실험용이어야 하며, MySQL은 [격리 테스트 DB](DB.md#mysql-84-전환과-결과)에 DB_ENGINE 및 자격증명을 지정해 같은 검사를 실행한다.

```bash
cd backend
source .venv/Scripts/activate
export V4_ZIP="$(cygpath -w "$PWD/../data/07_Roster_Data_v4.zip")"
export SQLITE_PATH="$(cygpath -w "$PWD/../data/verification.sqlite3")"
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --noinput
python manage.py audit_v4_sources "$V4_ZIP"
python manage.py import_v4_data "$V4_ZIP" --sql ../data/06_ERD.sql
python manage.py validate_v4_data "$V4_ZIP" --sql ../data/06_ERD.sql
python -m pytest -q -p no:cacheprovider
cd ../frontend
npm run build
cd ..
export BROWSER_FRONTEND_PORT=15173 BROWSER_BACKEND_PORT=18000
python tests/browser.py
python tests/bridge.py
python tests/preapproval_browser.py
```

브라우저용 Python에는 Playwright와 Chromium이 필요하다. 기존 Chrome을 써야 하면 `CHROMIUM`에 실행 파일 경로를 지정한다. 프론트에 별도 단위 테스트 스크립트는 없으며 현재 프론트 기능 확인은 브라우저 검사로 수행한다.

팀장 폴더에서 .venv, 캐시 및 .git을 제외한 파일 49개를 작업 전후 상대 경로별 SHA-256으로 비교했다. 전체가 일치했다. 정렬한 매니페스트의 SHA-256은 `fddbb71f234be3753e7182b0ef4ca74d27f93a55d922b825835db4fb5be730b1`이다. .git을 포함한 별도 비교에서는 40개 중 `config`와 `index` 두 파일의 바이트 차이가 확인됐다. Git의 HEAD, refs, 로그 및 소스는 동일했고 Git 메타데이터를 덮어쓰지 않았다.

소스 변경은 [근무표](../frontend/src/components/ScheduleGrid.vue), [대시보드](../frontend/src/views/Dashboard.vue), [Vite 설정](../frontend/vite.config.js), [Django 설정](../backend/config/settings.py), [일반](../tests/browser.py)·[오류](../tests/bridge.py)·[사전 신청](../tests/preapproval_browser.py) 브라우저 검사다. 실행·평가 문서는 README, CODEX_HANDOFF, EVALUATION, Verification, Requirements와 contracts/README를 갱신했다.

## 이전 웹 검수 기록

박채욱 담당 웹 검증본을 새 폴더에 설치해 재검사한 뒤, 통합 전 휴가 상태 표시와 검토 경로를 추가로 보완했다. 아래 테스트 수는 이 변경을 포함한다. 원본 데이터와 테스트 기대 결과를 유지했다. [실행 결과 발췌](evidence/checks.txt) · [수정 내역](Followup.md) · [평가](../EVALUATION.md)

| 검사 | 확인한 결과 |
|---|---|
| 새 폴더에 압축 해제 후 설치 | Linux, Python 3.11.18, Django 5.2.20, DRF 3.18.3. 새 가상환경에서 의존성 설치와 Django check 성공. migration 변경 없음, 빈 SQLite 적용 성공 |
| 원본 감사 | 113파일 CRC 정상. CMS 표본 100,000행 → 99,630 직원·일 → 1,000건. MatchRN 8,270구간, UCI 사건 740건, KOEN 365일, 인사책 26행, ARP 48개 |
| DB 적재와 재검증 | 업무 26개 테이블 4,616행. SQLite 최초 적재와 검증, MySQL 동일 데이터 재적재 검사 모두 오류 0건 |
| SQLite | 110 passed, 3 skipped. InnoDB 행 잠금 전용 3건은 MySQL에서 실행 |
| MySQL 8.4.13 | 113 passed. 같은 관리자의 서로 다른 연결에서 휴가 승인, 근무표 확정은 각각 200과 409, 승인 전 조율 최종 확정은 201과 409. 후자의 사용 거래는 한 건 |
| 목록 효율 | 소속 21개 중 첫 20개를 가져올 때 SQL 2회. 권한 확인을 포함한 조율 요약은 SQL 4회. 조건 변경 후 상세와 요약이 모두 무효 표시 |
| Vue | Node 24.24.0, npm ci와 npm run build 성공. Vite 8.4.4, 변환 모듈 131개 |
| 화면 검사 | Chromium 헤드리스. 관리자 1366×900과 직원 390×844, 사전 신청 폼 320px, 별도 사전 신청과 동의 360px 너비에서 검사 |
| 연동 경계 | Vue → Django → SQLite와 로컬 HTTP 대역을 실행. MySQL은 별도 Django 검사. 실제 팀장 서버와 법령 API, 운영 확정, 배포, Windows·실제 휴대폰은 미검증 |

SQLite와 MySQL은 동일한 테스트 집합이다. 통과 수를 더하지 않는다. 브라우저 검사는 아래 세 개의 별도 스크립트로 실행했다.

1. [browser.py](../tests/browser.py)에서 로그인, 사업장 선택, 대기 신청 바로가기, 조회 메뉴, CMS 5건 추천, 비교 백업·복원, 계정별 사본 저장·재로그인·삭제, 커뮤니티, 주간·월간, 모의 조율과 확정 차단, 휴가 승인 및 조율 양식 선택을 확인했다.
2. [bridge.py](../tests/bridge.py)에서 해시가 다른 응답은 502이며 DB가 바뀌지 않았다. UNKNOWN은 실패 버전을 생성해 201을 반환했고 기존 배정 1,680건이 유지됐다.
3. [preapproval_browser.py](../tests/preapproval_browser.py)에서 직원의 사전 신청, 관리자 초안 편성 요청, 개별·동시 영향 분석, 초안 대안 선택 차단, 기준표 실험 확정, 새 대안 선택, 직원 두 명 동의, 재계산과 최종 승인을 조작했다. SQLite에서 대기 중 차감 0건, 확정 후 사용 거래 −420분 한 건, 종전 버전 보존과 새 담당자 배정을 확인했다. 고정 응답으로 웹의 동작만 검증했다.

## 다시 실행하는 방법

README의 설치와 초기 적재 후 backend에서 실행한다. PowerShell 예시는 Python 가상환경을 활성화한 상태를 가정한다.

```powershell
$env:V4_ZIP=(Resolve-Path ../data/07_Roster_Data_v4.zip).Path
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py audit_v4_sources $env:V4_ZIP
python -m pytest -q --tb=short
cd ../frontend
npm ci
npm run build
```

Linux에서는 `export V4_ZIP="$(realpath ../data/07_Roster_Data_v4.zip)"`을 사용한다. 원본 경로가 없으면 적재 및 대조 관련 일부 검사는 건너뛴다. MySQL은 DB.md에 따라 별도 테스트용 DB, 계정과 시간대 설정을 준비하고 같은 명령을 반복한다. Django 테스트가 생성하는 test_ DB에는 실제 업무 데이터를 두지 않는다.

브라우저 시험은 8000, 5173 포트를 비우고 프로젝트 루트에서 실행한다. 위 V4_ZIP은 절대 경로여야 한다. Chromium 설치는 테스트 환경에만 필요하다.

```sh
python -m pip install playwright==1.62.0
python -m playwright install chromium
python tests/browser.py
python tests/bridge.py
python tests/preapproval_browser.py
```

검증 환경에서는 기본 브라우저 다운로드가 403으로 차단되어 별도로 설치한 Chromium 경로를 CHROMIUM으로, 프로젝트 Python을 BACKEND_PYTHON으로 지정했다. 이 두 변수는 기본 Playwright 설치와 같은 가상환경을 쓰면 생략한다. 스크립트별로 임시 SQLite를 생성하고 난수 비밀번호를 설정한다. browser와 bridge는 v4를 적재한다. preapproval_browser는 원본 없이 하루짜리 2인 근무 환경을 구성한다. 세 스크립트는 같은 포트를 사용하므로 순차 실행한다. UI_EVIDENCE 환경 변수에 빈 폴더 경로를 지정하면 browser에서 합성 화면을 저장한다. 원본 DB를 쓰지 않으며 테스트 종료 후 두 서버를 닫는다. 실험용 교대 메타데이터가 backend/fixtures에 생성될 수 있다.

브라우저는 로그인과 새로고침, 사업장 진입, 직원·교대·수요·법령·연차 조회, CMS 추천 5건과 비교 목록, 글·댓글 작성 및 삭제, 주간 7일·월간 31일 표시를 확인한다. 이어서 모의 생성 실패 → 최초 조율 → 대안 두 개 → 첫 대안 선택 → 모바일 직원 동의 → 관리자 모의 재계산과 확정 불가 → 휴가 영향 분석 및 승인까지 확인한다. 직원 화면은 가로 넘침도 검사했다. 전체 브라우저 종류, 모든 버튼 조합 및 실제 휴대폰으로 검증한 것은 아니다.

## 실패 후 수정한 사항

- 초기 Django 설정에서 공통 CSRF 실패 뷰가 생성되기 전 검사 오류가 발생했다. 공통 모듈을 연결하고 migration과 check를 다시 실행했다.
- CRUD 테스트 인자와 교대 코드의 이름 충돌, DRF의 자동 필드 검증 이름 충돌을 해소했다. JSON 배열을 객체로 잘못 읽는 경우는 공통 파서에서 400으로 거부한다.
- 초기 브라우저 시험에서 생성 직후 이전 합성 기준표의 결근 조율 링크를 누를 수 있었다. 로딩 중 링크를 숨기고 새 버전 표시 후 이동하도록 변경했다. 로그아웃 때 이전 업무 화면의 재마운트도 방지했다.
- CMS 외부 원본 감사에서 십진수 합계와 부동소수점 CSV 출력이 51개 행에서 달랐다. 예를 들어 11.05와 11.049999999999999다. 원본 전처리 그룹 키에 STATE를 포함하고 부동소수점 합계를 math.fsum으로 재현한 뒤 십진 문자열을 정확 비교했다. 모든 99,630건이 일치했다. 원본, DB 값이나 허용 오차를 변경하지 않았다.
- Vue 코드 정렬 후 자료 선택 이벤트 안의 여러 구문이 파싱 오류를 냈다. changeSource 함수로 분리하고 새 빌드와 브라우저 검사를 반복했다.
- Unix 소켓을 사용할 수 없어 MySQL을 로컬 루프백에서만 실행했다. 네트워크가 분리된 실행 환경 때문에 DB와 검증 프로세스를 함께 실행했다. 임시 인증 정보 및 서버 파일은 패키지에 포함하지 않았다.

## 이번 변경에서 발견한 오류와 재검증

- 비교 목록 백업은 JSON 배열이지만 공통 API 파서는 객체를 요구했다. 전송할 때만 items로 감싸고 잘못된 복원이 기존 목록을 덮지 않는지 확인했다.
- 첫 브라우저 검사에서 접힌 사본을 열기 전 편집을 시도했다. 펼치기와 재로그인 후 저장된 메모 확인을 추가했다. 예상 교대 입력에는 명확한 접근성 이름을 지정했다.
- 검토 단계를 분리하며 모의 모드의 기존 ‘승인 휴가’ 표시가 달라졌다. 기존 선택값을 복원해 신청 및 기준표 번호를 다시 확인했다. Vue 정렬 후 검토 단계 변경 이벤트에 파싱 오류가 발생해 resetLeave 함수로 분리하고 새 빌드를 통과했다.
- 차감 후 근무표 저장을 실패시키면 전체 트랜잭션이 취소됐다. 사전 신청과 근로분이 같고 교대만 바뀐 경우에도 승인이 차단됐다. 전날 야간 교대의 익일 휴가와 휴게 제외 300분을 확인했다.
- 실제 장비 사용성, 장시간 부하, 실제 AI 성능, 배포용 의존성 감사는 별도다. [팀장 검증 자료](AI_EVIDENCE.md)에 후속 자료를 정리했다.

## 통합 전 재검사

계산 요청을 만들 때 v4의 5개 사업장에 대해 GENERATE 5건과 REPAIR 5건의 입력 키, 해시, 직원 필드, 계약과 교대 참조를 점검했다. 이 단계는 외부로 요청을 전송하지 않았다. v4에 미리 등록된 다른 휴가 조율 5건은 연결된 휴가가 모두 승인 대기였고 승인 전 조율을 명시하지 않았다. 이 경우 승인된 휴가로 계산하면 안 된다.

첫 회귀 검사는 응답에 leave_status가 없어 실패했다. 조율 목록과 상세 응답에 휴가 상태와 계산을 막는 이유를 추가했다. 읽기 전용 SQLite에서 5건의 상태와 차단 안내를 재검사하고 검사 전후 DB 파일이 동일함을 확인했다. [API 테스트](../backend/planner/test_preapproval.py)의 test_existing_leave_adjustment_waits_for_approval은 승인 전 409 및 외부 호출 0회, 승인 후 대안 계산 성공, 승인 취소 후 무효 표시를 확인한다. [화면 테스트](../tests/browser.py)는 대기 상태에서 계산 버튼이 숨겨지고 신청 확인 링크로 해당 신청 한 건만 열리는지 확인한다. 페이지 이동 직후 조회가 끝나기 전에는 판정하지 않도록 첫 행이 그려질 때까지 기다린다.
