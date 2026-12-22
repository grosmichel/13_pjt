# 역할별 화면과 최종 검증

## Chrome 화면

캡처는 격리 SQLite에 생성한 시연 사업장을 실제 Vue와 Django에 연결해 저장했다. 관리자와 직원은 서로 다른 Chrome 컨텍스트에서 로그인했다. 모바일은 390px 브라우저 화면이다.

| 화면 | PC 1366px | 모바일 390px |
|---|---|---|
| 관리자 대시보드 | [PC](evidence/role-ui/manager-dashboard-1366.png) | [모바일](evidence/role-ui/manager-dashboard-390.png) |
| 관리자 월간 근무표 | [PC](evidence/role-ui/manager-schedule-1366.png) | [모바일](evidence/role-ui/manager-schedule-390.png) |
| 직원 내 근무표와 사업장 소통 | [PC](evidence/role-ui/employee-calendar-1366.png) | [모바일](evidence/role-ui/employee-calendar-390.png) |

## 바뀐 업무 흐름

- 관리자는 대시보드에서 적용 중인 기간과 다음 업무를 확인한다. 직원·계약·교대·수요·데이터 관리와 휴가·조율은 각 업무 하위 메뉴에 둔다. 근무표 버전은 초안·확정·이전 확정으로 표시한다. 공지는 근무표 관리의 **근무 공지와 소통**에서 작성한다.
- 직원은 사업장 입장 후 **내 근무표**에서 오늘 근무시간과 개인 달력, 날짜 상세, 최근 공지와 게시글을 차례로 본다. 기존 휴가, 변경 동의, 근무 요청, 내 정보로 이동할 수 있다.
- 기존 공개 게시글에는 사업장을 추정해서 부여하지 않는다. 기존 공개 경로와 댓글을 유지한다. 신규 게시판은 서버에서 모든 게시글·댓글 요청마다 사업장 소속을 검사한다. 공지는 현재 사업장 관리자만 작성할 수 있고 수정과 삭제는 작성자에게 허용한다. 게시판 글은 근무표 승인·확정 흐름을 실행하지 않는다.
- 확정표가 겹친 과거 데이터의 직원 조회는 근무일마다 최신 확정 버전을 먼저 선택한다. 해당 버전에 배정이 없으면 이전 배정을 가져오지 않는다. 서로 다른 기간이 겹치는 새로운 확정 요청은 기존 사업장 잠금 안에서 거부한다. 버전 폐기와 30초 갱신은 기존 절차를 사용한다.

## 변경 파일과 이관

- Django `planner/community.py`, `models.py`, `solver.py`, `management/v4.py`, `migrations/0002_workplace_community.py`. 업무 테이블은 26개이며 게시글의 보호 FK가 하나 늘어 실제 44개다. 원본 SQL은 43개 기준으로 대조하고, 원본 ZIP 및 기존 이력을 그대로 유지한다. 법령 관련 2개 테이블을 별도로 사용한다.
- Vue `App.vue`, `router.js`, `style.css`, `Dashboard.vue`, `Schedules.vue`, `PersonalCalendar.vue`, `WorkplaceUpdates.vue`, `Community.vue`, `Workplaces.vue`, `JoinWorkplace.vue`, `Records.vue`.
- Django 및 Chrome에 게시판 격리, 중첩 기간 휴무, 역할별 진입 및 캡처 검증을 추가했다. 소스 제출 스크립트는 허용한 파일만 패키징한다. [API](API.md) · [ERD](ERD.md) · [제출 절차](Deployment.md)

## 검증 결과

| 검증 | 결과 |
|---|---|
| 관리자·직원 브라우저 | 320, 360, 390, 430, 768, 1024, 1280, 1366, 1440, 1920px. 로그인 후 진입, 관리자 화면 직접 접근 차단, 내 공지, 날짜 상세, 휴가·내 정보 화면 확인 |
| 통합 Chrome | 사업장 공지 작성·직원 조회, 근무표 생성·폐기, 동의와 휴가 승인 후 열린 직원 달력의 최신 배정 갱신 확인. 생성·재계산 업무 검증은 별도 HTTP 대역 |
| DB와 API | SQLite 125건 통과 및 InnoDB 전용 3건 제외. 격리 MySQL 8.0.37은 동시 요청을 포함해 128건 통과. 소속 없는 사업장 및 다른 사업장 게시글·댓글 접근, 게시판 유형별 권한 검사 통과 |
| 실제 팀 FastAPI | 엔진 테스트 26건. 직접 HTTP 합성 생성 200·OPTIMAL·33배정, REPAIR·LEAVE_CHECK 501. 격리 Django→FastAPI 경로는 목표 1명의 합성 수요에서 2개 배정을 받아 201 초안으로 저장했고 확정 요청은 409였다. |
| 법령과 GMS | 앱에서 설정 여부를 확인했으며 양쪽 모두 미설정. 공식 원문과 GMS 결과의 실호출 검증은 대기. 규칙 승인과 실험·운영 확정의 기존 제한을 적용 |
| 빌드와 보안 | Vue 빌드·Django 시스템 및 마이그레이션 차이 검사 통과. Vue 운영 패키지 및 Django 고정 의존성 검사에서 알려진 취약점이 보고되지 않았다. 실제 배포와 부하·실기기 검증은 대기 |

팀장 확인 항목은 실제 REPAIR·LEAVE_CHECK, 목표 인원 초과 배정의 계약, 엔진 응답의 적용 법령·규칙 증명, 동일 조건 Greedy·CP-SAT와 GMS 프롬프트 비교다. 법령·GMS 실증에는 서버 환경의 `LAW_API_OC`, `GMS_API_KEY`, `GMS_BASE_URL`, `LAW_LLM_MODEL`이 필요하다. 실제 운영 확정·외부 배포·공식 발표와 제출은 검증 대기다. [팀 엔진 계약](../contracts/README.md) · [법령 계약](../contracts/LAW_RULES.md) · [간트](Gantt.md) · [평가](../EVALUATION.md)
