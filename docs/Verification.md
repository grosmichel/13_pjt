# 웹과 DB 검증 기록 · 2026년 12월 21일

## 팀장 근무표 기능 추가 연계

- 현행 Vue 레이아웃에서 실패 버전의 상세 해결안, AI 해결안 검토와 버전별 결과 보관을 제공한다. 실제 엔진에서 이전 이력을 입력할 수 있으며, 시연 환경의 검증된 엔진 결과에 확정 절차를 열었다. 관리자 권한과 데이터 변경 번호, 배정 해시, 확정 기간 겹침, 독립 배정 검증을 확인한 뒤 확정한다.
- 외부 검토는 트랜잭션 밖에서 실행하고 반환 후 사업장과 버전을 잠가 상태와 스냅샷을 재검증한다. 휴가 취소가 포함된 조율에는 동의 대상과 표시 내용을 포함하고, 같은 결과로 최종 확정될 때만 취소·연차 복구를 함께 저장한다.
- Chrome에서 실제 FastAPI로 신규 배정을 생성하고 GMS 검토 결과를 새로고침으로 재조회한 뒤 같은 버전의 시연 확정을 확인했다. 실패 해결안 검토 저장과 휴가 장부 복구는 자동화된 테스트로 검증했다. 실제 사업장 운영 확정과 휴가 조율의 종단간 실서버 시나리오는 미검증이다.
- 상단 시연 상태를 중립 표시로 줄이고 근무표의 중복 시연 배너와 노란 알림 배경을 정리했다.

## 팀장 엔진·웹 화면 통합 검증

- 루트 `requirements.txt`와 팀장 엔진의 `backend/engine/api`, `review`, `rules` 구성을 사용한다. 최신 Vue 화면, 법령 검토 앱, 회사 규정·게시판 기능을 유지했다. 이전 `data/`와 팀장 원본 ZIP은 프로젝트 옆 `13-pjt-archive`에 보관했다.
- SQLite 136건 통과, MySQL 전용 3건 제외. 격리 MySQL 139건, FastAPI 29건 통과. 마이그레이션 차이 없음 및 Vue 빌드 통과.
- 새 SQLite에 계정 암호를 비활성화한 팀장 로컬 fixture 4,814건을 적재했다. 버전 #2의 배정은 팀장 원본 fixture에 없다.
- Chrome에서 관리자·직원 10개 너비, 달력·공지·다크 모드, 규정 등록·수정·종료, 가입·초대와 법령 검토 화면을 확인했다. 법령 승인과 조율 후 운영 확정 외부 응답에는 테스트 대역을 사용했다.
- 실제 FastAPI의 `REPAIR`·`LEAVE_CHECK`는 기준 배정 33건을 유지했다. 엔진 테스트에서는 담당 직원이 불가할 때 다른 직원이 배정되는 경우도 통과했다. 브라우저에서 실제 초안 2건을 생성하고 같은 초안의 GMS 근무표 검토 결과를 표시했다. 실제 사업장 조율의 동의 이후 운영 확정은 미검증이다.
- 현행 법령 API 읽기 전용 요청은 근로기준법 132개와 시행령 80개 조문을 반환했다. 팀장 GMS 검토 요청은 기존 온도 매개변수로 400을 반환했고, 해당 선택 값을 제거한 뒤 Chrome에서 200 응답을 확인했다.

## 2026-12-22 사용자 업무 전수 검토

격리 SQLite에서 Vue·Django·Chrome을 실행했다. V4 합성 자료, 독립 합성 사업장, 로컬 초대 메일 파일 대역을 사용했다. 개선 전 `browser.py`와 `role_ui_browser.py`로 화면과 요청을 확인했고, 개선 후에는 두 스크립트와 `preapproval_browser.py`, `law_review_browser.py`, `engine_browser.py`를 실행했다. Git 메타데이터가 없는 복원본이어서 `git status` 비교는 수행할 수 없었다. 원본 데이터와 실제 운영 DB에는 테스트 데이터를 쓰지 않았다.

### 실제 조작과 페이지 대조

점수는 기능·직관성·편의성·정보 명확성·필요성·디자인 일관성·모바일·업무 효율 순이며 각 5점 만점이다. 페이지가 표시된 경우와 실제 저장·승인을 수행한 경우를 구분했다. 실제 엔진과 테스트 대역의 결과도 구분했다.

| 화면·경로 | 실제 사용 결과 | 불편한 점 및 감점 이유 | 필요성·처리 | 점수 |
|---|---|---|---|---|
| 로그인·회원가입·초대 `/login`, `/signup`, `/join` | 관리자·직원 가입, 로그인, 사업장 생성, 이메일 초대 발행·수락, 로그아웃 | 초대 과정은 메일과 웹을 왕복하며, 전달은 파일 대역으로 검증 | 유지 | 5/4/4/5/5/5/5/4 |
| 계정 `/account`, 사업장 `/workplaces` | 관리자·직원 별도 세션, 사업장 입장, 직원 이메일·비밀번호 변경, 로그아웃 | 일반 계정 화면에 내부 ID·변경 번호가 있었고 입장 과정에서 목록 재조회가 관찰됨 | 개선. 내부 ID를 숨기고 사업장 선택 중 목록의 불필요한 재마운트 제거 | 5/4/4/5/5/5/5/4 |
| 관리자 홈 `/dashboard` | 신규 빈 사업장과 합성 데이터 사업장에서 첫 화면, 처리 대기, 근무 통계 확인 | 신규 사업장의 첫 행동이 근무표 생성이었고 준비 완료 시 생성 경로가 중복됨 | 개선. 직원·교대·수요 중 첫 누락으로 안내, 생성 링크 중복 정리 | 5/5/4/5/5/5/5/4 |
| 직원·계약 및 근무 조건 `/employees`, `/settings/shifts`, `/settings/demands`, `/my-preferences` | 직원 검색·CSV 등록·초대, 새 사업장에서 신규 계약·교대·수요를 저장해 각각 HTTP 201 확인, 직원 요청 화면 확인 | 교대·수요는 별도 탭을 사용하며 일부 고급 자격 조건은 구조화 입력이 필요함 | 개선. 교대 선택 상자의 접근성 이름을 명시하고 작성·저장 재검증 | 5/4/4/4/5/5/4/4 |
| 데이터 `/data-management` | CSV 미리보기, 확정 등록, 내보내기, 신규 사업장 등록 상태 확인 | CSV 헤더를 준비해야 하나 미리보기에서 저장 전 내용을 확인 가능 | 유지 | 5/4/4/5/5/5/4/4 |
| 관리자 근무표 `/schedules`, `/schedules/create`, `/schedules/:id` | 목록·주간·월간·기준일 경계, 버전 비교, 실제 엔진 초안 생성, 대역 버전 폐기 | 모바일 전체 배정은 표 내부 가로 스크롤 필요. 실엔진 결과는 운영 확정이 제한됨 | 유지. 실제 배정 초안과 대역 확정을 별도로 기록 | 4/4/4/4/5/5/4/4 |
| 직원 달력 `/my-schedule` | 오늘 근무, 월간, 날짜 상세, 승인 휴가, 공지 확인, 관리자 경로 진입 시 개인 달력으로 복귀. 대역 확정 후 자동 갱신 확인 | 320px에서는 날짜·교대 표기가 촘촘함 | 유지 | 5/5/4/5/5/5/4/5 |
| 휴가 `/leaves`, `/my-leaves` | 직원 사전 신청·철회, 관리자 반려·영향 조회·승인, 대역에서 차감 1회와 승인 후 새 버전 확인 | 실엔진 휴가 영향·재편성 미지원. 철회·반려는 별도 사유 입력이 필요함 | 유지. 철회·반려 시 추가 차감이 없음을 확인 | 3/4/4/4/5/5/4/4 |
| 조율 `/adjustments`, `/adjustments/:id`, `/my-consents` | 요청, 대안 비교, 선택, 직원 동의, 모의 재계산, 대역 확정 | 기존에는 단계 번호와 상태가 붙어 보였음. 실제 엔진 `REPAIR` 미지원 | 개선. 세 단계와 상태를 간격·줄바꿈으로 구분 | 3/4/4/5/5/5/4/4 |
| 법령 `/policies` | 사업장 관리자와 법령 담당자의 버튼 차이 확인. 대역에서 법령 승인, 기간 지정, 실패 후 조회, 근거 보기 및 접기. 서버 읽기 전용 실호출로 근로기준법 132개, 시행령 80개 조문 확인 | 자동 적용에는 검증본·담당자 승인이 필요함. 이번 작업의 GMS 응답은 테스트 대역으로 확인 | 유지 | 4/4/4/4/5/5/4/4 |
| 추천 `/datasets`, `/datasets/scenarios/:id` | 추천 5건, 비교 목록 저장·제외·백업·복구, 사본 수정·삭제, 사례 상세 접근 | 상세 화면 첫 영역에 영문 필드명이 나열됐음 | 개선. 근로시간을 먼저 표시하고 원본 세부 항목은 접어서 제공 | 5/4/4/4/4/5/4/4 |
| 공개·사업장 게시판 `/community`, `/community/create`, `/community/:id`, `/workplace-board`, `/workplace-board/create`, `/workplace-board/:id` | 관리자 공지 작성, 공개 게시글·댓글 등록·삭제, 직원 공지 열람 및 사업장 게시글·댓글 등록, 개인 달력의 최근 공지 확인 | 공개와 사업장 게시판을 옮길 때 화면 전환이 한 번 발생 | 유지. 직원 개인 달력에서 최근 공지 접근 | 5/4/5/4/5/5/4/4 |

### 개선 전후와 계측

- 새 사업장에는 직원·교대·인력 수요 중 다음 설정을 상단에 표시한다. 신규 사업장에서 직원 등록까지 찾아가는 동선은 별도 중간 화면 없이 대시보드의 링크 1회다. 정상 설정 사업장의 근무표 생성과 기존 메뉴는 유지한다. [개선 후 신규 사업장](evidence/user-audit/after/workflow/11-first-workplace.png)
- 조율 상태 줄을 읽을 때 클릭 수는 전후 모두 0회이며, 각 번호와 상태를 독립적으로 표시한다. [변경 전](evidence/user-audit/before/workflow/09-awaiting-leave.png) · [변경 후](evidence/user-audit/after/workflow/09-awaiting-leave.png)
- 실제 변경 파일은 `frontend/src/App.vue`, `frontend/src/views/Account.vue`, `Dashboard.vue`, `Adjustments.vue`, `Records.vue`, `Datasets.vue`, `tests/browser.py`, `tests/role_ui_browser.py`, `tests/preapproval_browser.py`, `tests/engine_browser.py`, `docs/Verification.md`, `EVALUATION.md`다.
- 사업장 선택을 마칠 때 선택값에 의해 목록 컴포넌트가 다시 생성되던 경로를 제거했다. 동일 로그인→입장 구간의 사업장 목록 GET은 개선 전 로그의 2회에서 최종 실제 엔진 브라우저 로그의 1회로 줄었다. 권한 조회와 작업 저장 직후 변경 번호 갱신은 유지된다. 응답 시간은 동일 조건으로 계측하지 않았다.
- [관리자 390px](evidence/user-audit/after/roles/manager-dashboard-390.png) · [직원 390px](evidence/user-audit/after/roles/employee-calendar-390.png) · [관리자 배정표 1366px](evidence/user-audit/after/roles/manager-schedule-1366.png) · [실제 엔진 계산 초안](evidence/user-audit/after/engine/actual-engine-draft.png)

### 실행 결과와 검증 경계

| 검사 | 이번 결과 |
|---|---|
| Django 시스템·마이그레이션 | 시스템 오류 0, 미생성 마이그레이션 없음 |
| SQLite·MySQL | V4 원본 지정 SQLite 134 통과·3 건너뜀, 격리 로컬 MySQL 8.0에서 137 통과 |
| 실제 FastAPI | 엔진 pytest 26건 통과. Chrome에서 Django를 통해 요청한 합성 편성은 201로 저장됐고 `OPTIMAL` 배정 2건이 보였다. `REPAIR`, `LEAVE_CHECK`는 HTTP 501을 확인했다. |
| 브라우저 대역 | 근무표 버전 폐기와 기존 배정 보존, 직원 사전 휴가, 전원 동의 후 대역 재계산·확정 및 연차 420분 1회 차감, 법령 미리보기와 승인 흐름을 확인했다. |
| PC·모바일 | 격리 Chrome에서 관리자 15개 경로와 직원 11개 경로를 각각 320·360·390·430·768·1024·1280·1366·1440·1920px로 점검했다. 실제 기기는 미검토다. 역할 흐름에서 발생한 예상 인증 응답과 서버 기동 전 프록시 재시도를 분리했다. |

이번 검토에서 P0로 남은 것은 실제 엔진 재편성·휴가 검사와 검증된 법령을 사용한 운영 확정이다. P1에서는 대시보드 행동 우선순위, 목록 중복 요청, 조율 상태 표시, 사례 상세 정보 배치를 수정했다. 네트워크 단절 시 개인 달력에 직전 배정이 유지되고 복구 후 화면에 돌아왔을 때 다시 조회하는 것을 확인했다. 전 화면의 모든 입력 조합, 실제 SMTP 전달, 두 사업장 사이의 모든 역할 조합, 긴 입력과 연속 클릭의 전수 재현, 외부 법령 API·GMS 실패 실호출, 실제 운영 배포 및 발표는 미검토다. 근무·휴가·동의·법령의 승인 단계와 팀장 엔진은 유지했다. 브라우저에서 확인한 범위는 시연에 사용할 수 있으며, 운영 제출 판정은 남은 실제 연동 조건에 달려 있다.

법령 목록의 0건 상태와 갱신 권한을 구분해 안내한다. 일반 관리자에게는 담당자 요청 경로를 표시하고 담당자에게는 수집 이력의 원문 갱신 위치를 안내한다. Chrome 일반 관리자·법령 담당자 회귀와 Vue 빌드를 실행했다.

남색 다크 모드를 기본으로 적용했다. 공통 CSS 색상, 화면별 카드·표·달력, 테마 전환 버튼을 변경했다. Chrome 역할별 검사에서 로그인 카드와 입력칸의 테마 전환, 새로고침 후 유지, 관리자·직원 화면의 320~1920px 배치를 확인했다. Vue production build가 통과했다.

## 최종 통합 재검증

### A. 실행 환경과 외부 서비스

- Vue 5173·Django 8000·FastAPI 8001 응답을 확인했다. Git Bash의 가상환경 활성화와 Django 5.2.20 시스템 검사가 통과했다. 격리 MySQL 8.0.37에서 마이그레이션과 업무 테스트를 실행했다.
- 법제처 API는 실제 요청에 HTTP 200으로 HTML 안내를 반환했다. 앱에서 원문 XML과 구분해 502로 처리했다. 기존 원문 보존·중복 제거·변경 감지·시행일 검증은 대역에서 확인했다. 공식 신규 원문 적재, 실제 중복·변경 감지는 대기 상태다. [법제처 목록 API](https://open.law.go.kr/LSO/openApi/guideResult.do?htmlName=lsEfYdListGuide)
- GMS 인증 호출은 성공했다. 공개 제50조의 두 문장을 현재 추출기에 전달한 1회 검증에서 JSON 형식과 원문 인용 검사를 통과했고, 일·주 기본 근로시간 두 변수의 분 환산이 기준과 맞았다(5.82초). 승인이나 영구 저장은 하지 않았다. 전체 조문 동기화와 8개 변수 종단 간 검증은 법제처 원문 수집 후 진행할 수 있다. [공개 조문](https://www.law.go.kr/lsLinkCommonInfo.do?ancYnChk=&chrClsCd=010202&lsJoLnkSeq=1023660277)
- `refresh_laws --if-due`에서 원문이 이미 최신이어도 실패한 GMS 분석이 1시간 뒤 다시 가능해지며 완료된 동일 제안은 재호출하지 않는 것을 테스트했다. 상시 운영 프로세스는 별도 실행으로 관리한다.

### B. 실제 계산과 브라우저

- 실제 FastAPI 합성 생성은 211·98·100ms의 HTTP 왕복, 각 200·OPTIMAL·33배정을 기록했다. 목적값은 각각 D=0, P=1, F=480, O=0이며 직원·근무일 중복은 없었다. 범위는 같은 7일 예제의 반복 측정이다. Greedy 비교, 대형·실제 v4 동일 조건 성능 비교와 여덟 변수 추출 정확도 측정은 남아 있다.
- 실제 Django→FastAPI 생성은 201 초안과 2배정을 저장했다. 필요 인원 3명에서 1명 부족한 경우에는 201 실패 버전과 부족 진단을 저장했다. 실제 엔진 초안 확정은 409로 차단했다. 가상 휴게 경계만 바꾼 요청에서 `MIN_BREAK`에 따른 INFEASIBLE을 확인했다. 실제 승인 법령 적용 증명 범위는 다르다.
- `REPAIR`와 `LEAVE_CHECK`는 501을 재현했다. 구현 위치는 `backend/engine/api/main.py`의 `/internal/v1/solve`이며, 팀장 확인 범위는 재편성·휴가 영향 응답, 동의 대상 변경, 실제 적용 법령 확인 필드다.
- 격리 Chrome에서 관리자·직원 역할, 날짜 상세, 게시판, 휴가, 버전 폐기와 10개 너비를 확인했다. 분리 세션에서 30초 조회, 관리자 변경 후 초점 복귀, 오프라인 때 기존 정상 배정 보존, 온라인 복귀와 선택 날짜 보존을 확인했다. 휴가 차감·동의·재계산 확정은 HTTP 대역 시나리오다. 운영 다중 기기나 LAN 접속 테스트는 대기다.

### C. 명령과 결과

| 대상 | 명령 또는 실행 | 이번 결과 |
|---|---|---|
| SQLite | `python -m pytest planner lawreview -q -p no:cacheprovider` | 131 통과, InnoDB 전용 3 제외 |
| MySQL | 같은 명령, 격리 MySQL 8.0.37 | 134 통과, 동시 요청 포함 |
| 엔진 | `python -m pytest -q -c pytest-engine.ini -p no:cacheprovider` | 26 통과, Starlette 의존성 경고 1 |
| Vue | `npm.cmd run build` | 통과 |
| 브라우저 | `tests/browser.py`, `tests/preapproval_browser.py`, `tests/law_review_browser.py`, `tests/role_ui_browser.py` | 4종 통과 |
| Django | `manage.py check`, `manage.py makemigrations --check --dry-run` | 시스템 이상 0, 변경 없음 |
| 운영 설정 | `manage.py check --deploy` | HSTS 하위 도메인·preload 정책 경고 2건. 실제 HTTPS 검증 대기 |
| 보안 | 계정·권한·소속·CSRF·교차 참조·동시성 회귀, npm 운영 의존성 및 고정 Django 의존성 감사 | 회귀 통과. 감사 범위는 운영 npm과 고정 Python 목록 |

### D. 수정, 원본 및 제출본

- `lawreview/client.py`는 HTTP 200 HTML 안내를 분류하고 받은 안내 본문이나 인증값을 노출하지 않는다. `lawreview/services.py`, `refresh_laws.py`에서 분석 재시도를 원문 수집 주기와 분리했다. 브라우저 테스트에서는 공지 상세로 이동한 뒤에만 다음 단계로 진행하고 격리 시연 실행에 실제 외부 API 설정이 들어오지 않게 했다.
- 현재 트리에서 ZIP의 비교 대상 125개 중 86개가 같고 39개가 다르며 엔진 16개는 모두 동일했다. 원본 ERD SQL·v4 ZIP 해시와 적재 행 4,616개, 물리 업무 테이블 26개 및 44개 FK(보드 FK 추가 포함)를 대조했다. 법령 앱 테이블 2개는 별도다. [ERD](ERD.md) · [팀장 통합](TeamIntegration.md)
- 제거할 근거가 확실한 신규 소스나 테스트 파일은 없었다. 설치 폴더·DB·비밀 설정·이전 ZIP은 최신 제출본에서 제외한다. 실행 기준은 `backend/`·`backend/engine/`·`frontend/`다. [제출 절차](Deployment.md)

### E. 공식 요구사항과 남은 항목

| 항목 | 코드·실행 검증 | 결과와 담당 |
|---|---|---|
| F1301 추천 | `datasets.py`, 브라우저 거리 추천 | 확인 · 박채욱 |
| F1302 외부 API | `lawreview/client.py`, Django/FastAPI 실호출 | 생성·GMS 확인, 법제처 원문과 재편성 대기 · 공동 |
| F1303 커뮤니티 | `community.py`, 분리 계정·공지 UI·API 테스트 | 확인 · 박채욱 |
| F1304 인증과 자료 | `accounts.py`, 직원 CSV, 초대 및 권한 회귀 | 확인 · 박채욱 |
| F1305 배포 | 로컬 세 서비스 및 운영 설정 검사 | 실제 배포 대기 · 공동 |
| NF1301 GitLab | 소스 전용 ZIP 목록과 진입점 확인 | 원격 제출·강사 권한 대기 · 공동 |
| NF1302 보안 | 계정·소속·CSRF·마이그레이션·보안 검사 | 앱 검사 완료, 운영 HTTPS 대기 · 공동 |
| NF1303 실데이터 | v4 4,616개와 CMS 추천 회귀 | 검증 완료, 공식 제출 인정 여부 대기 · 박채욱 |
| NF1304 화면 | 역할별 Chrome 및 10개 너비 | 확인, 실제 단말 대기 · 박채욱 |

법제처 공동활용의 접근 설정은 사용자가 발급 계정에서 확인한다. 팀장은 실제 재편성·휴가 영향 계약, 배정 초과 정책, 승인 법령 적용 증명을 확인한다. 공동 작업은 운영 HTTPS, 실제 단말, 제출과 발표 증빙이다. [간트](Gantt.md) · [평가](../EVALUATION.md)

### F. 판단

소스 제출은 가능하다. 기능 시연은 실제 생성 및 대역을 구분하면 조건부 가능하다. 운영 서비스 사용은 실제 재편성·인증 법령 원문과 운영 확정 검증이 남아 현 빌드에서는 불가능하다.

GMS Responses API 연결을 추가했다. `python -m pytest planner lawreview -q -p no:cacheprovider`에서 SQLite 129건 통과, MySQL 전용 3건 제외. 전체 `/responses` 주소와 기존 Chat Completions 주소, 미완료 응답 처리를 HTTP 대역으로 검증했다. 마이그레이션 차이 없음. 인증된 GMS 호출은 미실행이다.

가장 최근의 ZIP 대조와 실제 엔진 검증, SQLite·MySQL·브라우저 회귀 결과는 [팀장 최신본 통합 기록](TeamIntegration.md)에 있다.

2026-12-22 역할별 메뉴, 사업장 게시판, 겹치는 적용 기간 조회, 최신 MySQL 회귀 및 6개 Chrome 화면은 [역할별 UI 최종 검증](RoleUI.md)에 기록했다.

## 2026-12-22 화면 배치 재검증

대시보드 상단의 생성·휴가 버튼과 업무 카드의 높이를 정리하고, 최근 근무표·검토할 휴가를 나란히 배치했다. 관리자 근무표는 버전 선택 바로 아래에 배정표를 두고 직원·교대 필터와 날짜 이동을 한 줄에 묶었다. 이전 이력·비교·지표는 배정표 아래에서 펼친다. 직원 화면에는 날짜 상태 색과 선택 날짜 상세 영역을 적용했다.

Chrome 회귀에서 직원·관리자 로그인, 근무표 생성과 버전 폐기, 조율 동의 뒤 새 확정 배정 자동 갱신을 확인했다. Django SQLite 123건 통과, InnoDB 전용 3건 제외, 마이그레이션 차이 검사와 Vue 빌드 통과. 함께 띄운 HTTP 대역은 AI 실서비스 검증과 구분한다.

관리자·직원의 대시보드와 근무표에서 320~1920px의 10개 너비를 확인했다. 월간표에서 교대 필터가 적용되며 390px에서는 표 내부의 가로 스크롤이 선택한 날짜를 보여 준다. 관리자 표 자체는 내부에서 가로로 스크롤할 수 있다.

## 법령 API와 LLM 검토

격리 SQLite에서 공식 XML 대역의 조문 계층·시행일, 재수집과 변경 감지, 같은 시행일의 변경본 보존, GMS 대역의 자료형·근거·단위 검증, 작업 잠금, 최신 제안 승인·반려, 휴게 규칙의 기존 엔진 형식 변환을 검사했다. Chrome에서 법령 검토 담당자 계정의 승인 흐름과 390px 배치를 확인했다. 원본 v4와 기존 업무 SQLite의 해시는 동일하다.

`lawreview` 앱의 작업·검토 이력 두 테이블만 추가했다. 기존 법령과 승인 규칙을 보존한다. 전체 SQLite 121건이 통과했고 InnoDB 전용 3건을 건너뛰었다. Django 설정·마이그레이션 차이 검사와 Vue 빌드는 통과했다. 실제 법제처·GMS 인증 호출, 주기 작업의 상시 실행, 운영 확정은 이번 검증에 포함되지 않았다.

## 직원별 가능 시간

근무표 생성·상세의 접힌 조회 영역에서 직원 또는 기간을 바꾸면 날짜별 가능한 교대와 시작·종료 시각을 다시 읽는다. 관리자·사업장 확인, 31일 범위, 계약·승인 휴가·근무 불가·확정 배정과 등록 수요를 반영한다. 최종 배정의 전체 규칙 검증은 기존 계산 경로에서 수행한다.

SQLite 116건 통과 및 InnoDB 전용 3건 제외, Django 설정·migration 차이 검사 및 Vue 빌드 통과. 실행 중인 5173·5174 양쪽에서 Chrome으로 직원을 선택하고 교대 시간이 자동으로 표시되는 것을 확인했다.

## 자동 배정 입력과 화면 정리

근무표 상세는 사업장 확정표의 직전 7일 배정을 자동 조회한다. 직접 입력은 지원되는 모드에서 접힌 이력 섹션 안에 제공하며 기간과 직원별 중복을 검증한다. 실제 엔진의 최초 생성 요청에는 승인 휴가를 제외한 근무 가능 시간대를 전달한다. 승인 휴가가 있는 직원과 가능한 직원이 각각 한 명인 격리 사례에서 실제 FastAPI가 가능한 직원만 배정했다.

대시보드는 처리할 업무와 최근 내역을 먼저 표시하고 통계를 펼쳐 볼 수 있다. 로고는 로그인 직후의 사업장 선택 화면으로 이동한다. Chrome 회귀, Vue 빌드, SQLite 115건 통과·3건 제외, Django 설정과 migration 차이 검사 결과를 확인했다. 두 로컬 시연 서버에 변경을 반영했다.

## 통합 실행 경로 재검사

팀장 저장소의 계산 엔진 16개 추적 파일을 `backend/engine/`으로 옮겨 배치했고 원본과 SHA-256이 일치했다. `backend/requirements-engine.txt`로 엔진용 가상환경을 별도로 구성했다. 기존 팀장 프로젝트 전체와 README.zip은 `../team-original-archive/`로 이동했으며 기존 Git 메타데이터와 원본 파일 89개의 해시를 재대조했다.

새 경로에서 엔진 테스트 26건, 웹 SQLite 테스트 114건, Vue 빌드, Django 설정·migration 차이 검사를 실행했다. SQLite에서 InnoDB 전용 3건은 제외했다. 엔진이 실제 HTTP로 받은 직접 합성 예제는 OPTIMAL 33배정을 반환했다. 시연의 FastAPI 8001번을 새 경로에서 다시 실행하고 Vue 5173번과 Django 8000번은 기존 시연 세션을 유지했다. 원본을 옮긴 뒤 Chrome에서 2027년 1월 8~10일 근무표를 생성해 OPTIMAL 12건이 초안 표에 표시되는 것을 확인했다. 기존 업무 SQLite 파일의 SHA-256은 동일했다.

## README.zip 선별 병합

팀장 ZIP에서 최초 생성 입력·응답 매핑을 선별했다. 기존 계정·초대·CSV·Vue 동선과 26개 업무 테이블을 유지했다. 팀장 FastAPI 원본은 별도 프로세스로 유지했다.

- SQLite 전체 회귀 114건 통과, InnoDB 전용 3건 제외. Django 설정 및 migration 차이 검사, Vue 빌드, Chrome 회귀 스크립트 3종을 통과했다. 기존 모의 흐름·초대·CSV와 HTTP 대역을 통한 한 번의 생성 요청 및 배정 표시를 확인했다.
- 격리 DB의 주간 합성 사업장에서 Django → 실제 로컬 FastAPI 호출로 HTTP 201, OPTIMAL, 배정 2건을 확인했다. 실험 초안에 저장되며 확정 요청은 서버에서 차단한다.
- 기존 v4 5개 사업장에 팀장 ZIP을 그대로 실행한 비교에서는 야간 교대 때문에 2개가 차단됐고, 3개는 유급휴게·주휴 독립 검증을 통과하지 못했다. 새 어댑터는 계약에서 표현할 수 없는 조건을 요청 전에 안내한다.
- 병합 파일은 [계산 어댑터](../backend/planner/engine_adapter.py), [AI 호출](../backend/planner/solver_payload.py), [저장·확정](../backend/planner/solver.py), [설정](../backend/config/settings.py), [회귀 검사](../backend/planner/test_engine_adapter.py), [화면](../frontend/src/views/Schedules.vue)이다. 환경 예시, 실행 문서와 계약 설명도 반영했다. 팀장 원본 89개 파일과 기존 SQLite의 SHA-256을 대조했다.
- 검증 후 복제한 ZIP 임시 디렉터리 두 개, 웹 빌드 출력 디렉터리와 Python·pytest 캐시를 정리했다. 원본 README.zip, 팀장 소스, v4 자료와 업무 DB는 보관했다.

## 계정·사업장 데이터·근무표 생성 재검사

Windows, Python 3.11.9, Node 24.18.0, Chrome 및 Playwright 1.62.0에서 검증했다. 웹 루트의 Git 메타데이터는 없으며 팀장 독립 저장소의 작업 트리와 원본 89개 파일의 SHA-256은 시작과 종료 시점에 일치했다.

| 대상 | 명령 또는 시나리오 | 결과 |
|---|---|---|
| Django / SQLite | `python -m pytest -q -rs -p no:cacheprovider` | **113 통과, 실패 0, 건너뜀 3**. 건너뛴 검사는 InnoDB 잠금 전용 |
| Django / 독립 MySQL 8.0 | 같은 pytest, 루프백 임시 인스턴스 | **116 통과, 실패 0, 건너뜀 0**. 초기 실행에서 시간대 테이블 미설정 상태로 11개 실패. 휴가 조회를 서울 시각 경계로 변경하고 동일 인스턴스에서 재검사 |
| Django 설정 | `manage.py check`, `makemigrations --check --dry-run`, 운영 설정 `check --deploy` | 일반 검사 통과, migration 차이 0. HSTS 적용, 하위 도메인 강제 및 preload 관련 경고 2건은 도메인 구성 확인 대기 |
| v4 / SQLite·MySQL | `migrate`, `import_v4_data --sql` 최초·재실행, `validate_v4_data`, `audit_v4_sources` | 원본 ERD 26개 업무 테이블, 양쪽 DB에 최초 4,616행 적재 및 재적재 시 동일 4,616행. 별도 격리 DB로 검사 |
| Vue | `npm run build` | Vite 137 모듈, JS 439.48 kB, gzip 153.16 kB. 새 기능 추가 전 JS 422.64 kB, gzip 148.14 kB |
| 의존성 | `npm audit`, `pip_audit -r requirements-mysql.txt` | 알려진 취약점 보고 0. 실서버 보안 상태는 별도 |
| 독립 팀장 FastAPI | `uvicorn engine.api.main:app`, `pytest engine/tests -q` | 엔진 자체 테스트 26 통과. 합성 GENERATE 두 건은 OPTIMAL 33배정, INFEASIBLE 0배정. REPAIR·LEAVE_CHECK 501, 내부 법령 404, Django 요청 초안 422 |
| Chrome / HTTP 테스트 대역 | `tests/bridge.py`, `tests/preapproval_browser.py` | 잘못된 계산 응답 차단과 1,680배정 보존, 승인·동의·차감·버전 보존, 생성 한 번에 초안 배정 화면이 열리는 흐름 통과 |
| Chrome / v4 합성 사업장 | `tests/browser.py` | 소속별 화면, 등록·조회·재로그인, CSV 미리보기/등록/내보내기, 계정 수정, 커뮤니티, 조율, 휴가 및 10개 화면 너비 통과. 신규 관리자 가입과 사업장 생성부터 직원 가입, 격리 메일함 링크 수락, 직원 대시보드 입장까지 통과 |

### 사용 중인 SQLite와 화면별 출처

기존 `backend/db.sqlite3`를 읽기 전용으로 조회했다. 34개 전체 테이블 중 업무 테이블 26개에 4,621행이 있었다. 데이터셋 8건, 사례 1,558건, 직원 84건, 근무표 버전 5건, 배정 1,680건이다. 초기 v4와 대조할 때 조율 요청 #2 값이 달랐고 대안이 1건, 배정 변경이 4건 더 있었다. 기존 파일의 SHA-256은 재검사 사이에 동일했다.

대시보드·직원 관리·근무표·휴가·커뮤니티는 Django의 선택 DB에서 읽는다. 사례 추천은 dataset과 source_scenario에서 집계하며 CMS 내부 표본과 합성 사례에는 각 출처가 있다. v4 사업장과 근무표에는 합성 시연 데이터가 포함된다. 계산 상태 및 실험 배정을 표시하며 파일 시스템에 있던 DB가 초기 v4 원본과 동일하다고 가정하지 않았다.

### 화면과 성능

본문 여백을 화면 너비에 따라 줄이고, 좁은 화면의 메뉴와 로그아웃 터치 영역을 수정했다. 관리자 화면은 당일 배정 집계, 초기 설정, 데이터 관리로 연결한다. 직원 화면은 오늘·다음 근무, 현재 유효 연차를 먼저 보여 준다. 데이터 화면에서 320, 360, 390, 430, 768, 1024, 1280, 1366, 1440, 1920px의 페이지 가로 넘침을 검사했다. 기존 브라우저 회귀는 모바일 직원 동의·휴가와 PC 주간·월간 배정을 포함한다.

관리자 대시보드에서 기존 v4 A사 수요 목록 2페이지 전체 다운로드를 집계 응답 1회로 대체했다. 새로고침 시 선택 사업장은 현재 사업장 조회 1회로 복원한다. 직원 관리 목록은 페이지당 20명으로 제한했다. 전체 시스템 부하와 실제 단말 렌더링 시간은 따로 측정하지 않았다.

### 변경 파일과 미검증 범위

- Django는 `config/settings.py`, `config/urls.py`, `.env.example`, `planner/accounts.py`, `common.py`, `crud.py`, `serializers.py`, `models.py`, `leaves.py`, `solver_payload.py`, `data_management.py`, `invitations.py`를 수정했다. 계정, 이메일 초대, 사업장 데이터 관리, DB 호환성을 다룬다.
- Vue는 `App.vue`, `main.js`, `router.js`, `store.js`, `style.css`, `views/Access.vue`, `Account.vue`, `Workplaces.vue`, `JoinWorkplace.vue`, `Records.vue`, `Dashboard.vue`, `DataManagement.vue`, `Schedules.vue`, `Adjustments.vue`를 수정했다.
- 새 회귀는 `test_data_management.py`, `test_invitations.py`와 기존 `test_web.py`, `test_contract_http.py`, `tests/browser.py`, `tests/preapproval_browser.py`에 기록했다.
- 실제 SMTP 배달, 팀 MySQL, 운영 HTTPS·실기기, GMS·법령 실호출, 성공 웹 엔진 계약, 운영 확정과 부하 시험은 미검증이다. 직접 XLSX 적재, 업무 전역 감사 이력·전체 백업 복원 UI, 실시간 알림은 현재 범위에 남아 있다. 실데이터 인정과 제출 경로, GitLab 협업·발표 증빙을 확인해야 한다.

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
## 2026-12-22 최종 개선 검증

| 순서 | 검증 항목 | 결과 |
|---|---|---|
| 1 | 개선 전 평가 | 자체 추정 55/80. 인증된 외부 호출과 운영 확정, 발표·협업 증거 확인이 필요했다. |
| 2 | 주요 문제 | 버전 단위 폐기와 직원 달력 자동 갱신이 없었고 관리자 배정표의 교대별 확인이 어려웠다. |
| 3 | 변경 파일 | Django `planner/solver.py`, `planner/test_solver.py`, `config/settings.py`, `.env.example`. Vue `Schedules.vue`, `ScheduleGrid.vue`, `PersonalCalendar.vue`. Chrome `tests/preapproval_browser.py`. README, 인수인계, 평가, API·엔진 계약·ERD·보안·배포·간트 문서. |
| 4 | 구현 | 관리자 월간 필터·일별 배정과 부족 인원, 개별 버전 폐기, 직원 월간 달력 및 자동 갱신. |
| 5 | 버전 삭제 | 역할, 사업장 및 revision 보호. 초안·실패 중 참조 없는 버전만 폐기하며 DB에 배정·처리 기록을 보존한다. 같은 요청의 재처리도 폐기 버전을 복원하지 않는다. |
| 6 | 직원 자동 갱신 | 화면 진입·복귀·재연결·30초마다 최신 상태 확인. 화면 이탈 시 기존 조회와 타이머 해제. Chrome에서 열린 다른 직원 세션이 포커스 후 새 배정을 받는 흐름 확인. |
| 7 | 개인 달력 | 교대 시간·자정 경과·승인/대기 휴가·휴무·미확정 표시. 320~1920px 10개 너비에서 페이지 가로 넘침 없음. |
| 8 | ERD 대조 | 읽기 전용으로 `data/06_ERD.sql`과 v4 원본 26개 테이블·4,616건 대조. Django 회귀에서 43개 외래키와 물리 열·제약 확인. 기존 별도 법령 앱은 테이블 2개다. |
| 9 | 법령 API 실호출 | Django 런타임에서 설정 여부만 확인. 법령 인증 정보 미설정으로 대기. 공식 API 가이드, XML 대역 검증은 기존 범위. |
| 10 | GMS 실호출 | Django 런타임에서 필요한 GMS 설정 미충족으로 대기. 승인 흐름은 고정 응답 대역 사용. |
| 11 | 법령 변수 계약 | 8개 변수의 자료형, 단위, 근거, 시행일과 담당자 승인을 요구한다. 휴게는 검증한 두 구간을 기존 계약에 매핑할 수 있다. 나머지 규칙과 적용 증명은 팀 협의 대상이다. |
| 12 | 실제 FastAPI | 로컬 Uvicorn의 `/openapi.json` 200. 합성 GENERATE는 200·OPTIMAL·33개 배정, REPAIR와 LEAVE_CHECK는 501. |
| 13 | 다중 사용자 | 분리된 Chrome 컨텍스트로 관리자·직원 업무 흐름 확인. 운영 다중 기기·부하 대기. |
| 14 | 배포 준비 | 같은 출처 HTTPS 배포 경로와 환경 설정 정리. 운영 모드 검사에서 HSTS 관련 경고 2건. 실제 배포는 대기. |
| 15 | 보안 | 직원의 관리자 API 접근, 다른 사업장 조회, 오래된 revision 차단 확인. 개인 응답은 캐시하지 않는다. 프록시 신뢰는 설정으로 제어한다. |
| 16 | 전체 테스트 | Django SQLite 123건 통과·MySQL 전용 3건 제외. 엔진 26건 통과. Django 설정·migration 차이 검사, Vue 빌드, Chrome 회귀 실행. |
| 17 | 간트 | 원본 12월 11일 기록과 12월 22일 작업공간 검증을 대조. |
| 18 | 개선 후 평가 | 내부 추정 55/80 유지. 운영·공식 제출·협업 증거는 확인 후 반영한다. |
| 19 | 직접 설정 | 서버 환경의 법령 OC와 GMS 키·주소·모델, 배포 환경의 MySQL·SMTP·공개 HTTPS 설정. |
| 20 | 팀장 전달 | 실제 REPAIR·LEAVE_CHECK, 적용 법령·규칙 확인 응답, GMS 실호출·AI 비교 증거. |
| 21 | 제한 | 운영 확정·실제 배포·실기기·부하·알림 전달 미검증. 기존 통합 알림 경로가 없어 직원은 달력 갱신으로 변경을 확인한다. 이 복원본에 Git 메타데이터가 없어 작업 트리 비교를 할 수 없다. |

[법령 계약](../contracts/LAW_RULES.md) · [엔진 계약](../contracts/README.md) · [보안 검증](SECURITY_AUDIT.md) · [배포](Deployment.md) · [간트](Gantt.md) · [평가](../EVALUATION.md)
## 현행 법령 갱신 화면 검증

- `frontend/src/components/LawReview.vue`에서 현행 갱신과 선택 기간 갱신을 분리하고 `frontend/src/views/Records.vue` 및 `README.md`의 안내를 갱신했다.
- `python -m pytest -q planner/test_lawreview.py`는 10건 통과했다. `python -m pytest -q`는 127건 통과, 7건 건너뜀이다. `python manage.py check` 및 `python manage.py makemigrations --check --dry-run`에서 시스템 문제나 변경 대상이 없었다. `npm.cmd run build`가 성공했다.
- `python tests/law_review_browser.py`를 격리 DB와 Chrome에서 실행했다. 기본 화면의 날짜 숨김, 키 미설정 시 버튼 비활성화, 기본·사용자 지정 날짜 요청, 승인 흐름 및 390px 가로 넘침을 확인했다. 갱신 응답은 브라우저 대역을 사용했으며 법제처 원문 실호출은 이 검사 범위에 포함하지 않았다.

## 법령 본문 대체 조회 검증

- `backend/lawreview/client.py`에서 미신청 응답에만 공포일 기준 본문을 재조회한다. `backend/planner/test_lawreview.py`에서 시행일이 같은 대체 본문과 다른 대체 본문을 확인했다. 관련 pytest 12건 통과, 전체 pytest 129건 통과·7건 건너뜀, Django 시스템·마이그레이션 검사와 `npm.cmd run build` 성공, 격리 Chrome 법령 화면 검사 통과.
- 법제처 실호출에서는 근로기준법의 목록 시행일이 2026-12-10, 대체 본문 시행일이 2027-06-10으로 달라 동기화가 502로 종료되는 것을 확인했다. 읽기 전용 검사에서 운영 DB에 원문을 저장하지 않았다.

## 공식 원문 조회 화면 검증

- `backend/lawreview/client.py`, `backend/lawreview/views.py`, `frontend/src/components/LawReview.vue`에 담당자 전용 읽기 경로와 화면을 추가했다. `python -m pytest -q planner/test_lawreview.py` 12건 통과, `python -m pytest -q` 129건 통과·7건 건너뜀, Django 시스템·마이그레이션 검사와 `npm.cmd run build` 성공. `python tests/law_review_browser.py`에서 갱신 502 이후 조회 화면과 390px 너비를 검사했다.
- Django 조회 API의 법제처 실호출에서 HTTP 200과 근로기준법·시행령 원문을 확인했다. 시행일 검증 실패 후 원문을 여는 화면 전환은 격리 Chrome에서 응답 대역으로 확인했다. 로컬 Django 개발 서버를 재시작한 뒤 현재 주소에서 비로그인 요청이 403으로 차단되는 것을 확인했다.

## 현행 법령 전체 본문과 GMS 분석

- `backend/lawreview/client.py`, `backend/lawreview/extraction.py`, `backend/lawreview/views.py` 및 법령 화면에 현행 본문 조회와 근거 추출을 연결했다. 실제 법제처와 GMS를 호출해 근로기준법 132개 조문, 시행령 80개 조문에서 8개 근거 항목을 반환했다. 부칙과 별표는 이 본문 조회에 포함되지 않는다.
- 전체 pytest 130건 통과·7건 건너뜀, Django 마이그레이션 검사 및 `npm.cmd run build` 성공. `python tests/law_review_browser.py`는 격리 DB와 대역으로 기간별 갱신과 조회 화면을 검증했다. 로컬 서버를 재시작했다.

## 현행 법령 분석 자동 저장

- `CurrentLawAnalysis`와 `0002_currentlawanalysis`를 추가했다. `lawreview/views.py`가 원문과 분석 결과를 저장하고 같은 입력은 재사용한다. `frontend/src/components/LawReview.vue`는 마지막 저장 결과와 저장 시각을 표시한다.
- 로컬 데모 DB에 마이그레이션을 적용하고 법제처와 GMS 실호출 결과를 저장했다. 재조회와 GMS 재호출 없이 같은 결과가 반환되는 것을 확인했다. 전체 pytest 130건 통과·7건 건너뜀, 마이그레이션 검사, 프런트엔드 빌드, 격리 Chrome 회귀 통과.

## 저장된 현행 법령 근거 검토

- `CurrentLawAnalysis`에 근거 승인·반려 상태, 검토자, 시각, 의견을 저장한다. 기존 `LawReview`와 근무표용 활성 규칙에는 반영하지 않는다. 로컬 데모 DB의 기존 분석은 검토 대기 상태로 유지했다.
- Django pytest 130건 통과·7건 건너뜀, 마이그레이션 검사, 프런트엔드 빌드 통과. 격리 Chrome에서 `변경 검토로 이동`, 의견 입력, 근거 승인 요청, 결과 표시를 확인했다. 로컬 서버를 재시작했고 데모 DB의 실제 승인 버튼은 담당자 확인을 위해 누르지 않았다.

## 법령 화면 순서와 규칙 제안 준비

- `frontend/src/components/LawReview.vue`에서 변경 검토를 현재 규칙 위로 이동하고 수동 재분석 버튼을 삭제했다. 기간별 검증본 저장 성공 시 기존 API의 제안 재사용 경로를 호출한다.
- `python tests/law_review_browser.py`에서 검토·규칙 순서, 수동 분석 버튼 제거, 기간별 갱신 완료 후 제안 요청을 확인했다. 갱신 및 제안 API 응답은 격리 Chrome에서 대역을 사용했다. 전체 Django pytest와 마이그레이션 검사, `npm.cmd run build`를 실행했다.
- 변경 검토 끝의 접기 버튼, 접은 뒤 제목으로의 초점 이동, 근거 승인 완료 표시를 추가했다. Chrome에서 승인 표시 및 접기 동작을 확인했다.
- 접기 버튼을 사용자 시안의 **공식 원문 조회** 영역으로 이동했다. Chrome에서 근거 목록이 접히고 제목으로 다시 열리는지 확인했다.
- 검토 제안이 없을 때 빈 근무표 적용 검토 제목을 숨기고, 근거 승인 후 현재 규칙 영역의 별도 목록에 승인 수치를 표시한다. Chrome에서 승인 직후 `8시간`이 표시되는지 확인했다.
- 공식 원문 조회의 별도 접기 버튼을 제거하고 제목으로 펼침 상태를 바꾸도록 했다. Chrome에서 접기와 다시 열기, 승인된 같은 분석의 재사용은 `planner/test_lawreview.py`에서 확인했다.
- 기간별 검증본 저장이 실패하면 선택 기간의 시작일 시행본과 기간 내 개정본을 공개 본문으로 확인해 링크를 표시한다. 2026-12-22~2027-01-22 실호출에서 시행본 4건을 조회했다. 기존 현행 분석과 승인 기록은 화면에 유지한다. 전체 pytest 130건, 마이그레이션 검사, 프런트엔드 빌드 및 Chrome 실패 후 조회 흐름이 통과했다.

## 공식 평가 기준 제출 검증

- 실제 법제처 읽기 전용 요청에서 근로기준법 132개 조문과 근로기준법 시행령 80개 조문을 조회했다. 동일 본문에서 관련 조문만 골라 GMS 1회 호출로 근거 8개를 추출했다. 이 호출은 승인이나 업무 DB 저장을 수행하지 않았다.

- 회사 규정과 규칙 쓰기는 기존 관리자 자격, 사업장 잠금, revision을 사용한다. 규칙·입력 스냅샷 등에서 참조한 회사 규정을 직접 수정하거나 삭제하는 요청은 차단한다. 종료일은 마지막 적용일로 사용하고 날짜가 계산 기간 중간에 있으면 충돌을 반환한다. 관련 변경은 `planner/crud.py`, `serializers.py`, `solver_payload.py`, `test_crud.py` 및 마이그레이션 0003에 있다.
- Vue 규정 화면에 버전 추가·종료와 종료 이력 조회를 제공한다. 필수 자격과 인원 입력을 데이터 행으로 바꾸고 개인 달력과 배정 표의 분 단위 표시를 시간·분으로 읽기 쉽게 표시한다.
- SQLite `pytest -q` 135건 통과, MySQL 전용 3건 제외. 격리된 MySQL 8.0에서 138건 통과. `manage.py makemigrations --check --dry-run` 차이 없음. 팀장 엔진 테스트 26건 통과. `npm.cmd run build` 통과.
- 격리 Chrome에서 관리자·직원 PC 및 모바일, 10개 화면 너비, 가입과 초대, 달력, 사업장 공지, 조율·동의를 확인했다. 법령 검토·승인 화면과 운영 확정 흐름을 재현한 응답은 테스트 대역이다. 실제 로컬 FastAPI는 `OPTIMAL` 초안 배정 2건을 반환했다. 현재 팀장 엔진의 재편성·휴가 영향 계산은 501이다.
- 깨끗한 제출 ZIP 사본을 풀어 SQLite 마이그레이션, 내부 V4 4,616행 적재, 재실행 시 중복 0행, 별도 DB fixture 복원과 원본 대조를 통과했다. 같은 사본에서 `npm.cmd ci --offline`와 빌드를 통과했다. 복원용 원본과 파생 fixture는 내부 검증에만 사용했다. 백엔드 실행에는 기존 설치 런타임을 사용했다.
- Chrome 전체 회귀에 회사 규정 등록·수정·종료 검사를 추가했고 통과했다. 실제 HTTPS 배포, 실기기, 대규모 비교 실험과 발표·협업 증빙은 미확인이다.

