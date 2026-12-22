# Shift Planner

**2026-12-21 검수** · [평가 10항목](EVALUATION.md) · [시연 순서와 화면](docs/Demo.md) · [팀장 검증 요청](docs/AI_EVIDENCE.md) · [재검사](docs/Verification.md)

**AI 기반 교대 근무표 자동 생성 및 조건 조율 서비스** · SSAFY 16기 구미 캠퍼스 1반 10조 · 자율 주제

관리자는 직원·계약·교대·인력 수요를 설정하고, 직원은 근무 선호·불가능 조건·연차를 등록합니다. 생성이 실패하면 관리자가 대안을 비교하고 영향을 받는 직원에게 동의를 요청합니다. Django가 재계산 결과와 동의 범위를 다시 검증합니다.

관리자는 월간 배정표의 직원·교대 필터, 날짜별 배정·부족 인원과 버전 비교를 사용할 수 있습니다. 참조가 없는 초안과 실패 버전은 개별 버전으로 삭제할 수 있습니다. 직원의 **내 근무표**는 본인 확정 근무와 휴가를 월간 달력으로 표시하고 화면 진입·복귀·재연결·30초 주기로 갱신합니다.

관리자 메뉴는 대시보드, 근무표 관리, 직원 및 근무 조건, 휴가 및 조율, 법령 관리, 설정으로 구성합니다. 직원은 사업장에 입장하면 **내 근무표**에서 오늘의 근무와 월간 달력, 최근 사업장 공지와 소통을 확인합니다. 사업장 공지는 **근무표 관리 → 근무 공지와 소통**에서 작성합니다. [역할별 Chrome 화면과 검증](docs/RoleUI.md)

[최종 회귀 기록](docs/Verification.md) · [간트 계획 대조](docs/Gantt.md) · [배포 준비](docs/Deployment.md)

팀장 최신 `README.zip`의 엔진을 현재 웹과 대조한 결과와 선택한 구현은 [팀장 최신본 통합 기록](docs/TeamIntegration.md)에 정리했습니다. 실제 계산의 부족 인원과 검토 제안은 근무표 상세에서 확인할 수 있습니다.

**현재 실행 범위는 웹 서비스와 실험 환경입니다.** 기본 모드는 AI 서버 없이 v4 합성 사례를 재생합니다. 가상 기준표, 모의 충돌, 모의 재계산은 실제 최적화 결과가 아니며 확정할 수 없습니다. 실제 서버 연결과 법령 검토 전에는 운영 계산과 확정을 차단합니다.

| 담당 | 범위 |
|---|---|
| 팀원 박채욱 | Vue, Django REST, MySQL, 실험 데이터, 인증·권한, 웹 검증, 커뮤니티, 연동 |
| 팀장 박종현 | FastAPI, GMS, 법령 수집과 규칙 해석, OR-Tools CP-SAT, 비교 실험 |
| 공동 | 내부 계약 확정, 데이터 사용 범위, 통합 테스트와 발표 |

## 웹 담당 보완본

[통합 전 입력 비교](contracts/README.md) · [보완 내용과 변경 파일](docs/Followup.md) · [관리자 화면](docs/evidence/00-dashboard.png) · [직원 화면](docs/evidence/08-staff.png)

직원은 예정표가 없는 기간에 등록된 예상 교대를 선택해 휴가를 미리 신청할 수 있습니다. 관리자는 초안을 준비하고 영향과 대안을 검토합니다. 초안 자체로는 승인할 수 없습니다. 확정표와 일치하는 대기 휴가는 변경 대상자의 동의를 거친 후 관리자가 재계산과 함께 승인할 수 있습니다. 이 과정은 격리된 로컬 HTTP 테스트 서버로 검증했습니다. 기본 모의 모드에서는 재계산 결과를 확정할 수 없습니다.

## 계산 서버 실행

법령 원문 수집과 LLM 검토는 Django의 **법령 및 규정 → 법령 검토**에서 관리합니다. Django `.env`에 `LAW_API_OC`, `GMS_API_KEY`, `GMS_BASE_URL`, `LAW_LLM_MODEL`을 설정하고 `python manage.py migrate`를 실행합니다. 검토 화면은 Django `is_staff` 권한을 가진 담당자에게 표시됩니다.

**현행 법령 불러오기**를 누르면 오늘 시행 중인 근로기준법과 시행령의 본문을 읽고 근무표에 관련된 조문의 핵심 값과 근거를 분석해 자동 저장합니다. **근거 보기**에서 원문을 확인할 수 있습니다. 화면을 다시 열면 마지막 저장 결과를 보여주며, 같은 원문과 모델의 분석은 저장된 결과를 재사용합니다.

특정 편성 기간의 검증본을 저장하려면 **기간별 검증본 갱신**을 펼치세요. 갱신에 성공하면 규칙 검토 제안을 자동으로 준비하며 기존 제안이 있으면 재사용합니다. **변경 검토**에서 승인한 적용 규칙은 아래 **현재 규칙**에 표시됩니다.

SSAFY GMS의 `gpt-6-sol` 예제처럼 Responses API를 사용하는 모델은 `GMS_BASE_URL=https://gms.ssafy.io/gmsapi/api.openai.com/v1/responses`, `LAW_LLM_MODEL=gpt-6-sol`을 사용합니다. Chat Completions 모델은 기존 기본 주소나 전체 `/chat/completions` 주소를 사용할 수 있습니다.

원문이 최신인 상태에서 GMS 분석이 실패하면 주기 실행은 한 시간 뒤부터 분석을 다시 시도합니다. 같은 원문·모델·프롬프트의 기존 제안은 재사용합니다.

별도 터미널의 Django 가상환경에서 `python manage.py refresh_laws --watch`를 실행하면 처음 실행과 기본 24시간 주기로 동기화합니다. 한 번만 실행하려면 `python manage.py refresh_laws`, 원문만 받으려면 `--skip-analysis`를 사용합니다. [법령 변수 계약](contracts/LAW_RULES.md)

팀장 엔진 소스는 `backend/engine/`에 포함되어 있습니다. Django와 FastAPI는 각각 실행합니다. 아래 명령은 프로젝트 루트에서 새 Git Bash 터미널로 실행합니다.

```bash
cd backend
test -d .venv-engine || py -3.11 -m venv .venv-engine
source .venv-engine/Scripts/activate
python -m pip install -r requirements-engine.txt
python -m uvicorn engine.api.main:app --host 127.0.0.1 --port 8001
```

엔진을 테스트하려면 `.venv-engine`에서 `python -m pytest -q -c pytest-engine.ini`를 실행합니다. Django는 기존 `backend/.venv`에서 8000번으로 실행합니다. 기존 모의 모드는 기본값이며, 별도 실험 사업장에서 동일 장비의 FastAPI를 연결해 주간 교대 초안을 계산할 수 있습니다. [연결 설정과 지원 범위](contracts/README.md#팀장-zip의-최초-생성-연결)

팀장의 계산 코드는 `backend/engine/`의 `api/`, `rules/`, `review/`에 있습니다. Django가 엔진의 루프백 API를 호출합니다. 근무표 검토에 사용할 Responses 모델은 `GMS_MODEL`로 지정합니다. 법령 근거 검토는 `LAW_LLM_MODEL`을 사용합니다.

## 새 DB와 팀장 시연 데이터

프로젝트 루트에서 가상환경을 활성화한 뒤 `python -m pip install -r requirements.txt`를 실행합니다. 세 터미널을 프로젝트 루트에서 열고, 두 Python 터미널에서 같은 가상환경을 활성화합니다.

**터미널 1 · Vue**

```powershell
cd frontend
npm ci
npm run dev
```

**터미널 2 · Django와 시연 데이터**

승인된 로컬 fixture를 `backend/planner/fixtures/workspace.json`에 배치합니다. `workspace.json`에는 게시글과 댓글도 포함되어 있습니다. 빈 시연 DB를 만들 때 처음 한 번만 적재합니다.

```powershell
cd backend
$env:APP_MODE = 'demo'
$env:AI_MOCK = '0'
$env:AI_CONTRACT = 'engine'
$env:AI_SERVER_URL = 'http://127.0.0.1:8001'
python manage.py migrate
python manage.py loaddata planner/fixtures/workspace.json
python manage.py set_demo_password demo_a_manager
python manage.py runserver 127.0.0.1:8000
```

통합본의 로컬 fixture는 계정 암호가 비활성화되어 있습니다. 다른 사업장을 시연하려면 위의 비밀번호 설정 명령을 `demo_b_manager`, `demo_c_manager`, `demo_d_manager`, `demo_e_manager`로 각각 실행합니다. 커뮤니티만 따로 확인할 때는 별도의 빈 DB에 `community_demo.json`을 적재합니다.

**터미널 3 · FastAPI**

```powershell
cd backend
python -m uvicorn engine.api.main:app --host 127.0.0.1 --port 8001 --reload
```

[로그인](http://127.0.0.1:5173/login)에서 해당 사업장으로 입장합니다. 원본 V4 적재와 팀장 fixture 초기화는 각각 빈 DB에서 진행합니다. V4 원본과 ERD, 이전 로컬 DB·ZIP은 프로젝트 외부 보관 자료입니다.

## 빠른 실행 · Windows Git Bash

Python 3.11, Node.js 24 LTS와 npm을 사용합니다. 아래 명령은 압축 안의 `13-pjt`에서 시작합니다. 먼저 제공받은 Work_Core_Files 압축을 풀고 **내부의 07_Roster_Data_v4.zip과 06_ERD.sql**을 `13-pjt/data/`에 그대로 복사합니다. v4 ZIP을 다시 압축하면 해시가 달라집니다. 원본 없이 가입 및 직접 등록도 가능하지만 v4를 쓸 계획이라면 회원가입보다 적재를 먼저 합니다.

```bash
cd backend
test -d .venv || py -3.11 -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
python manage.py check
python manage.py migrate
python manage.py audit_v4_sources ../data/07_Roster_Data_v4.zip
python manage.py import_v4_data ../data/07_Roster_Data_v4.zip --sql ../data/06_ERD.sql --fixture fixtures/v4.json
python manage.py validate_v4_data ../data/07_Roster_Data_v4.zip --sql ../data/06_ERD.sql
python manage.py set_demo_password demo_a_manager
python manage.py set_demo_password demo_a_d1
python manage.py runserver 127.0.0.1:8000
```

적재는 처음 만든 실험 DB에 수행합니다. 빈 DB로 시작하려면 실행 전에 아직 사용하지 않은 파일을 `SQLITE_PATH`로 지정합니다. 새 사업장을 직접 등록하려면 v4 감사·적재·검증·실험 비밀번호 단계 대신 로그인 화면에서 가입합니다.

MySQL을 사용할 팀원은 migration 전에 실험용 MySQL 8.4 InnoDB DB를 만들고 서버 환경의 `DB_ENGINE`, `DB_NAME`, `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`를 지정합니다. [MySQL 설치와 검증 절차](docs/DB.md#mysql-84-전환과-결과)

프로젝트 루트에서 다른 Git Bash 터미널을 열어 다음을 실행합니다.

```bash
cd frontend
test -f .env || cp .env.example .env
npm ci
npm run dev -- --host 127.0.0.1
```

[Vue 로그인](http://127.0.0.1:5173/login) · [Django 상태 확인](http://127.0.0.1:8000/api/v1/auth/csrf/) · [독립 FastAPI 문서](http://127.0.0.1:8001/docs). Vite가 /api를 Django로 전달합니다. macOS·Linux에서는 `python3.11 -m venv .venv`로 만든 뒤 `source .venv/bin/activate`를 사용합니다.

실험 모드에서 DJANGO_SECRET_KEY가 비어 있으면 Django가 Git 제외 경로인 `backend/.local-secret.key`에 첫 실행 키를 보관해 재시작 후에도 세션을 유지합니다. 운영 모드는 HTTPS와 별도로 관리하는 50자 이상의 DJANGO_SECRET_KEY가 필요합니다. 프론트에는 공개 API 경로만 둡니다.

로그인한 사용자는 우측 계정 메뉴의 **계정 설정**에서 이메일과 비밀번호를 수정하고 계정을 비활성화할 수 있습니다. 관리자는 **사업장 데이터**에서 등록 현황과 초기 설정 누락을 확인하고, 직원 CSV의 미리보기·확정 등록 또는 사업장별 내보내기를 할 수 있습니다. [데이터 관리](docs/DB.md#사업장-데이터-화면) · [보안 검수](docs/SECURITY_AUDIT.md)

회원가입에서 **관리자**를 선택하면 사업장 만들기, **직원**을 선택하면 사업장 초대 안내가 열립니다. 관리자는 **직원 관리**에서 직원 기록을 등록한 뒤 **이메일 초대**를 보냅니다. 직원은 받은 링크를 열어 초대받은 이메일을 계정에 등록한 뒤 수락합니다. 초대 링크는 24시간 동안 유효합니다. 직원 가입 유형은 저장되며, 관리자 권한은 사업장별 소속으로 결정됩니다. 실제 이메일을 보내려면 backend/.env에 `PUBLIC_APP_URL`, `EMAIL_HOST`, `EMAIL_PORT`, `DEFAULT_FROM_EMAIL`과 해당 SMTP 서버의 인증 설정을 지정합니다.

**근무표 생성**에서 기간을 선택하고 한 번 제출하면 기간 저장, 계산 요청, 결과 화면 이동이 이어집니다. 유효한 계산 배정이 오면 표가 표시됩니다. 기본 모드에서는 모의 충돌과 조율 흐름을, 로컬 팀장 엔진 연결 모드에서는 지원 범위의 실제 생성 초안을 확인할 수 있습니다. [AI 검증 기록](docs/AI_EVIDENCE.md)

**법령 관리 → 회사 규정**에서 규정 버전을 등록하고 미사용 버전을 수정하거나 삭제할 수 있습니다. 적용을 마칠 때는 **사용 종료**에서 마지막 적용일을 저장합니다. **실행 규칙**의 검토 대기 항목은 승인 전에 수정할 수 있습니다. 기존 DB를 사용한다면 backend에서 `python manage.py migrate`를 먼저 실행합니다. [규정과 규칙 API](docs/CRUD.md)

## 데이터 가져오기부터 첫 근무표까지

1. 위 빠른 실행 순서대로 팀에서 받은 `07_Roster_Data_v4.zip`과 `06_ERD.sql`을 `data/`에 넣습니다. 빈 실험 DB에 마이그레이션을 적용하고 `import_v4_data`와 `validate_v4_data`를 실행합니다.
2. `set_demo_password demo_a_manager`에서 설정한 비밀번호로 로그인해 가상 A사에 관리자로 입장합니다. **직원 및 근무 조건**에서 직원·계약·교대·인력 수요가 등록됐는지 확인합니다.
3. 적재한 표는 **근무표 관리**에서 **2027년 1월 4일~31일**을 열어 확인합니다. 같은 기간을 다시 만들려면 상세 화면의 **모의 계산 요청**을 사용합니다. 새 기간의 표를 만들려면 인력 수요가 등록된 겹치지 않는 기간을 선택해 **근무표 생성**을 누릅니다.
4. v4의 첫 v1은 적재된 합성 기준표입니다. 기본 설정으로 계산하면 모의 결과 화면이 열립니다. 실제 AI 배정 초안을 만들려면 **계산 서버 실행**의 FastAPI 설정을 적용하고, 지원 조건을 갖춘 별도 실험 사업장에서 **근무표 생성**을 실행합니다. [실제 엔진 지원 조건](contracts/README.md#팀장-zip의-최초-생성-연결)

## 5분 시연

1. demo_a_manager로 가상 A사에 입장합니다. 근무표에서 2027년 1월 4일~31일 기간을 열고 주간·월간·직원별 배정과 실제 근로분을 확인합니다. 최초 v1은 NOT_RUN 합성 기준표입니다.
2. **모의 계산 요청**을 누르고 새 실패 버전의 **조건 조율 요청**으로 이동합니다. 최초 생성 실패를 선택하고 조율 요청 등록 → 대안 계산 요청 → 첫 대안 선택 및 동의 요청을 진행합니다. 두 대안은 서로 다른 선택 선호를 제외하고 같은 합성표를 재생합니다.
3. 로그아웃 후 demo_a_d1으로 입장해 변경 동의에서 본인 조건을 확인하고 동의합니다. 다시 관리자로 들어가 해당 조율 상세에서 모의 재계산을 누릅니다. 확정 불가 안내가 정상입니다. 중간에 조건을 바꿨다면 새 버전부터 다시 계산합니다.
4. 휴가 관리에서 대기 신청의 영향 분석과 잔여량을 확인합니다. 승인은 직접 결정합니다. 승인 취소 시 사유를 기록하고 원거래가 복구되는지 확인합니다. 실험 기준일은 2027년 1월로 설정합니다.
5. 근무 사례 추천에서 CMS를 선택하고 420분을 입력합니다. 추천 이유, 출처, 직종과 비교 목록을 확인합니다. 커뮤니티에는 모든 인증 사용자가 볼 수 있는 글만 작성합니다.

## 서비스 구조와 기술 선택

| 위치 | 역할 |
|---|---|
| backend/config | 세션, CSRF, DB와 환경 설정, URL 등록 |
| backend/planner | 26개 업무 모델과 migration, 도메인별 함수형 API, 승인과 장부, 독립 검증 |
| backend/planner/management | 원본 대조, fixture 변환, 적재와 검증, 법령 갱신 명령 |
| frontend/src | Vue 3 SFC, Router, 인증·사업장 Pinia, Axios, Chart.js, 반응형 화면 |
| contracts | 아직 팀 합의 전인 내부 계약과 가상 요청·응답 예 |
| backend/engine | 팀장 FastAPI 패키지, CP-SAT 규칙, 합성 예제와 엔진 테스트 |
| tests | 격리 SQLite 브라우저 시나리오 |
| docs | DB·REST·검증·공식 요구사항과 미완료 항목 |

26개 업무 테이블의 상호 참조를 한 migration으로 관리하려고 planner 한 앱 안에서 업무별 파일을 나눴습니다. 사용자만 AbstractUser를 확장합니다. 사업장 → 소속 → 직원 → 계약·휴가·선호, 사업장 → 근무표 → 버전 → 배정, 버전 → 조율 요청 → 대안 → 변경·동의 구조입니다. 생성 결과는 기존 배정을 수정하지 않고 별도 버전으로 보관합니다. [DB 대조 결과](docs/DB.md)와 [관계도](docs/ERD.md)를 참고하세요.

## 추천과 AI의 구분

CMS PBJ 표본 중 실제 직원별 하루 근로시간으로 분류된 사례만 사용합니다. 24시간 초과 표시, 비정상 시간과 직종 불명 기록을 제외하고 필요하면 직종을 일치시킵니다. 단위는 분이며 거리식은 `abs(Decimal(str(work_hours)) * 60 - working_minutes)`입니다. 거리가 작은 순, 동률이면 ID 순으로 기본 5건, 최대 20건을 반환합니다. 예를 들어 목표가 420분이면 7시간 사례가 8시간보다 먼저 나옵니다. 출퇴근 시각이나 국내 규정 준수 여부를 추정하지 않습니다. 비교 목록은 해당 세션에서 유지되며 JSON으로 백업·복원할 수 있습니다. 개인 작업공간에 복사한 비교 조건과 메모는 재로그인해도 남습니다. 서버의 저장 설정은 [보완 기록](docs/Followup.md)을 참고하세요.

추천은 근로시간 거리 계산입니다. 팀장의 독립 FastAPI에서 CP-SAT 합성 생성 예제와 불가능 예제를 실행했습니다. 웹에서 실제로 생성·저장하려면 계약 합의와 연동 검증이 필요합니다. GMS 실행은 미검증이며 키는 서버에서 관리합니다. [실제 계약 비교](contracts/README.md)

## 협업과 검증

제안하는 브랜치 운영은 main 안정본, develop 통합, feature/auth·feature/schedules 등 기능 단위입니다. feat, fix, test, docs, refactor, chore로 변경 목적을 남기고 테스트 가능한 작은 단위마다 커밋합니다. 충돌 원인과 수정 결과를 MR에 기록합니다. 실제 GitLab 브랜치·커밋 캡처와 강사 Maintainer 등록은 팀 제출 단계에 필요합니다. 이 패키지는 외부 저장소에 push하지 않았습니다.

- [실행 결과와 재현 명령](docs/Verification.md) · [공식 명세 대조](docs/Requirements.md) · [Codex 인수인계](CODEX_HANDOFF.md)
- [전체 API](docs/API.md) · [사업장 설정](docs/CRUD.md) · [휴가 장부](docs/Leaves.md) · [독립 검증](docs/Validation.md)
- [v4 fixture와 MySQL](docs/DB.md) · [팀장 서버 연결](contracts/README.md)

원본 없이 커뮤니티만 확인하려면 별도 빈 실험 DB에서 migrate 후 `python manage.py loaddata community_demo`를 실행합니다. 비활성 가상 작성자와 글·댓글 각 한 건이 생깁니다. v4 전체 적재와 혼용하지 않습니다.
