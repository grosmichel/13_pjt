# Shift Planner

**AI 기반 교대 근무표 자동 생성 및 조건 조율 서비스** · SSAFY 16기 구미 캠퍼스 1반 10조

관리자가 직원·계약·교대·인력 수요와 법령·사내 규정을 설정하면, 근무표 엔진(OR-Tools CP-SAT)이 조건을 지키는 근무표를 계산합니다. 직원은 날짜별 근무사항과 휴가를 등록하고, 근무표 변경이 필요할 때 동의 여부를 결정합니다.

| 담당 | 범위 |
|---|---|
| 박채욱 | Vue, Django REST, DB, 인증·권한, 커뮤니티, 연동 |
| 박종현 | FastAPI 엔진, OR-Tools CP-SAT, 법령 수집과 규칙 해석, GMS |

## 구성

| 위치 | 역할 |
|---|---|
| `frontend/` | Vue 3 + Vite, Pinia, Vue Router, Axios, Chart.js |
| `backend/config/` | Django 설정과 URL |
| `backend/planner/` | 업무 모델, 함수형 API, 계산 결과 검증, 휴가 장부, 관리 명령 |
| `backend/lawreview/` | 법령 원문 수집과 GMS 검토 |
| `backend/engine/` | FastAPI 근무표 엔진 (`api/`, `rules/`, `review/`) |
| `backend/engine/api/solve_*.json` | 엔진 요청·응답 JSON 스키마 (`schemas.py`에서 생성) |
| `requirements.txt` | Django와 엔진의 Python 의존성 |
| `.env.example` | 환경 변수 견본 |

브라우저는 Django만 호출합니다. 엔진(FastAPI)은 Django가 같은 장비의 내부 주소로 호출합니다.

## 실행 준비

Python 3.14, Node.js 24 LTS를 사용합니다(검증한 버전: Python 3.14.6, Node.js 24.18.0). 아래 명령은 프로젝트 최상단에서 실행합니다.

```bash
py -3.14 -m venv venv
source venv/Scripts/activate        # macOS·Linux: source venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

`.env`는 Django, 엔진, 프론트엔드가 함께 읽습니다. 로컬 SQLite 실행에는 값을 채우지 않아도 됩니다. 아래 기능을 쓰려면 해당 값을 넣습니다.

| 기능 | 필요한 값 |
|---|---|
| 법령 원문 조회 | `LAW_API_OC` |
| 법정 공휴일 불러오기 | `HOLIDAY_API_KEY` (공공데이터포털 한국천문연구원 특일 정보 일반 인증키, 인코딩·디코딩 키 모두 가능) |
| GMS 법령 평가·근무표 검토 | `GMS_API_KEY`, `GMS_BASE_URL`, `LAW_LLM_MODEL`, `GMS_MODEL` |
| 초대 메일 발송 | `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`, `PUBLIC_APP_URL` |
| HTTPS 배포 | `DJANGO_HTTPS=1`, 50자 이상의 `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` |
| MySQL | `DB_ENGINE=mysql`, `DB_*`, `requirements.txt`의 `mysqlclient` 주석 해제 |

`.env`에는 키가 들어가므로 커밋하지 않습니다. `VITE_`로 시작하는 값은 브라우저에 노출되므로 키를 넣지 않습니다.

## 실행

터미널 세 개를 프로젝트 최상단에서 열고, Python 터미널 두 개는 `venv`를 활성화합니다.

**터미널 1 · 근무표 엔진 (8001)**

```bash
cd backend
python -m uvicorn engine.api.main:app --host 127.0.0.1 --port 8001
```

**터미널 2 · Django (8000)**

처음 한 번만 DB를 만들고 시연 데이터를 적재합니다.

```bash
cd backend
python manage.py migrate
python manage.py loaddata workspace
python manage.py runserver 127.0.0.1:8000
```

**터미널 3 · Vue (5173)**

```bash
cd frontend
npm ci
npm run dev
```

[http://127.0.0.1:5173/login](http://127.0.0.1:5173/login)에서 로그인합니다. Vite가 `/api` 요청을 Django로 전달합니다.

**시연 계정** (모두 사업장 관리자)

| 사업장 | 아이디 | 비밀번호 |
|---|---|---|
| 가상 A사 - 일반 서비스 2교대 | `demo_a_manager` | `ShiftDemo!2026` |
| 가상 B사 - 제조 3교대 | `demo_b_manager` | `ShiftDemo!2026` |
| 가상 C사 - 의료 3교대 | `demo_c_manager` | `ShiftDemo!2026` |
| 가상 D사 - 고객지원센터 | `demo_d_manager` | `ShiftDemo!2026` |
| 가상 E사 - 혼합 계약 서비스 | `demo_e_manager` | `ShiftDemo!2026` |

직원 계정은 비밀번호가 설정되어 있지 않습니다. 필요하면 `python manage.py set_demo_password <아이디>`로 설정합니다.

## 주요 화면

**관리자**

- **대시보드**: 오늘의 확정 배정, 초기 설정 누락, 최근 근무표, 검토할 휴가
- **근무표 관리**: 기간 선택 후 근무표 생성, 월간·직원별 배정표, 버전 비교, 확정과 초안 삭제, 근무 공지와 소통, 근무 사례 추천
  - 월간 표는 근무표 기간의 날짜만 보여주고 토·일 열을 옅게 구분합니다. 배정 인원 아래 빨간 숫자는 최소 인원 부족입니다.
  - 공휴일과 사업장 휴일은 빨간 날짜로 표시하고 표 아래에 이름을 적습니다. 기간에 휴일이 있으면 휴일 근무 배정 수와 법적 처리 안내(휴일근로 가산수당 또는 휴일 대체)를 보여줍니다.
  - 버전마다 목표 충족률, 최소 인원 부족, 목표 초과를 숫자 카드로 보여줍니다.
  - 생성 화면의 "계산에 사용되는 등록 현황"에서 **법령 규칙**은 계산에 쓰이는 법령 규칙 개수입니다. 법령 원문 수집 여부와는 별개입니다.
- **직원 및 근무 조건**: 직원·계약, 교대 유형, 인력 수요, 날짜별 근무사항, 직원 CSV 가져오기와 데이터 내보내기. 반복 근무 가능 시간은 직원별 한 줄(예: 월~일 종일)로 묶어 보여주고, 요일별로 펼쳐 수정합니다. 자격 코드는 화면에서 한글 이름(general=일반, qualified=유자격)으로 표시합니다.
- **휴가 및 조율**: 휴가 승인과 잔여량 장부(시간 단위 표시), 생성 실패나 결원 시 대안 비교와 직원 동의 요청. 대기 중인 신청은 승인·반려를 바로 누르고, 초안 준비·영향 분석·승인 전 조율은 "검토" 메뉴에 있습니다.
- **법령 및 규정**
  - **법령 규칙**: 모든 사업장에 공통으로 적용합니다. 1일·주 최대 실근로, 근무 유형별 최소 휴게, 주 최소 휴무일 값을 직접 입력하고 관련 법령 원문을 조회할 수 있으며, GMS가 입력 값과 원문의 일치 여부를 평가합니다.
  - **사내 규정 규칙**: 사업장별 규칙입니다. 근무 간 최소 휴식, 최대 연속 근무일, 주 최소 휴무일, 휴게 중 근무군 최소 인원 등을 지정합니다.
  - **법령 원문·규정 문서**: 법령 원문 수집 결과와 회사 규정 문서

**직원**

- **내 근무표**: 오늘 근무와 월간 달력, 날짜별 근무사항
- **휴가 신청 및 내역**
- **변경 동의**: 조율 대안에 대한 동의·거절

좁은 화면(820px 이하)에서는 사업장 선택, 계정, 테마, 로그아웃이 메뉴 안에 있습니다.

## 근무표 계산 흐름

1. Django가 사업장의 직원·교대·수요·요청과 규칙을 모아 엔진에 보냅니다.
2. 엔진이 CP-SAT로 배정을 계산합니다. 법령 규칙과 사내 규정 규칙이 같은 항목을 정하면 더 엄격한 값을 적용합니다. 엔진에는 숨은 기본값이 없으며, 계산에 쓰는 모든 값은 DB의 규칙에서 옵니다.
3. Django가 결과를 규칙에 맞춰 다시 검증한 뒤 새 버전으로 저장합니다. 기존 배정과 이전 버전은 덮어쓰지 않습니다.
4. 관리자가 초안을 확정합니다. 확정 직전에 사업장 변경 번호(revision)가 그대로인지 확인합니다.
5. 계산이 실패하면 부족 인원과 충돌 원인을 보여주고, 조건 조율에서 대안을 계산할 수 있습니다.

GMS 검토는 참고 의견이며 확정 조건이 아닙니다.

규칙 항목 정의는 `backend/engine/rules/catalog.py` 한 곳에서 관리합니다.

- 근무표 기간은 한 번에 최대 31일입니다.
- 자정을 넘는 교대는 시작일의 근무로 봅니다(1일·주 한도, 연속 근무, 주휴). 휴식 시간과 휴가 겹침은 실제 시각으로 확인합니다.
- 날짜별 근무사항의 **조율 가능 = 아니요**는 반드시 지키는 조건입니다. 지킬 수 없으면 생성이 실패하고 사유가 표시됩니다. **예**인 요청은 가능한 한 반영하고, 조건 조율에서 직원 동의를 받아 바꿀 수 있습니다.
- 엔진 스키마를 바꾸면 `backend`에서 `python -m engine.api.export_schema`로 JSON을 다시 만듭니다.

## 법령 원문 갱신

```bash
cd backend
python manage.py refresh_laws            # 한 번 실행
python manage.py refresh_laws --watch    # LAW_SYNC_INTERVAL_HOURS 주기로 반복
python manage.py refresh_laws --skip-analysis   # 원문만 수집
```

법령 원문 검토 화면은 Django `is_staff` 계정에 표시됩니다.

## 공휴일

- **법정 공휴일**: 한국천문연구원 특일 정보 API에서 연도별로 받아 모든 사업장에 공통으로 적용합니다. 처음 조회하는 해는 자동으로 받아오며(실패하면 6시간 뒤 재시도), 같은 날 공휴일이 둘이면 이름을 합칩니다. 화면에서 지울 수 없고, 다시 불러오면 API 값으로 교체됩니다.
- **사업장 휴일**: 관리자가 직접 추가한 휴일(창립기념일 등)로, 그 사업장에만 적용됩니다.
- 관리 위치: **직원 및 근무 조건 → 인력 수요**의 월 달력에 수요(교대별 최소/목표 인원)와 공휴일이 함께 표시됩니다. 날짜를 누르면 그날의 수요를 등록·수정·삭제하고, 사업장 휴일을 지정하거나 삭제합니다. "목록으로 보기"로 기존 표 형태도 볼 수 있습니다.

```bash
cd backend
python manage.py refresh_holidays            # 올해와 내년
python manage.py refresh_holidays 2027 2028  # 지정한 연도
```

공휴일은 **표시용**이며 근무표 계산에는 쓰지 않습니다.
- 공휴일에 필요한 인원은 인력 수요에서 그 날짜의 값을 직접 수정합니다.
- 상시 5인 이상 사업장에서 법정 공휴일 근무는 근로자 동의와 휴일근로 가산수당(근로기준법 제56조), 또는 근로자대표 서면 합의에 따른 휴일 대체(제55조 제2항)가 필요합니다. 근무표 엔진과 AI 검토는 이 조건을 확인하지 않으며, 휴일 대체로 정한 날의 휴무도 보장하지 않습니다.
- 근로자의 날(5월 1일)이 API 응답에 없으면 사업장 휴일로 추가합니다.
- 공공데이터포털 인증키는 발급 직후 등록까지 시간이 걸릴 수 있으며, 그동안에는 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR`가 표시됩니다.

## 근무 사례 추천

CMS PBJ 표본 가운데 직원별 하루 근로시간이 있는 사례만 사용합니다. 목표 근로분과의 거리 `abs(근로시간 × 60 − 목표 분)`가 작은 순으로 기본 5건, 최대 20건을 보여줍니다. 출퇴근 시각이나 국내 법령 준수 여부는 추정하지 않습니다.

## 원본 v4 데이터 적재 (선택)

팀에서 받은 `07_Roster_Data_v4.zip`과 `06_ERD.sql`이 있으면 빈 DB에 직접 적재할 수 있습니다. 원본과 이를 변환한 fixture는 저장소에 커밋하지 않습니다.

```bash
cd backend
python manage.py audit_v4_sources <v4.zip>
python manage.py import_v4_data <v4.zip> --sql <ERD.sql> --fixture fixtures/v4.json
python manage.py validate_v4_data <v4.zip> --sql <ERD.sql>
```

커뮤니티만 따로 확인하려면 별도의 빈 DB에서 `python manage.py loaddata community_demo`를 실행합니다.

## 빌드

```bash
cd frontend
npm run build
```
