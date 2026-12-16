# final_pjt — 근무표 스케줄러

CP-SAT 사전식 최적화 엔진 + Django REST API + Vue 3 화면.

## 실행

```bash
# 백엔드 (http://127.0.0.1:8000)
cd back
venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver

# 프런트 (http://localhost:5173, /api → 8000 프록시)
cd front
npm install
npm run dev
```

테스트: `cd back && python manage.py test scheduler engine` — `engine/test_acceptance.py`가 기획서 인수 테스트 A~E·G 재현 (시나리오: `engine/scenarios.py`, 화면 입력 패널의 A~G 버튼)

CLI: `cd back && python run.py examples/sample_instance.json --solver cpsat --alternatives 2`

## 구조

- `back/engine/` — 수학 엔진 (Django 비의존 순수 파이썬 패키지: cpsat_engine, greedy, exhaustive, validator, model, result, generator, robustness)
- `back/scheduler/` — Django 앱
  - `models.py` — `ScheduleVersion`, `AdjustmentRequest`, `AdjustmentProposal`, `LeaveReview` (결과는 공통 결과 JSON v2 그대로 저장)
  - `serializers.py` — 요청 검증(엔진 `validate_instance` 재사용) · 응답 직렬화
  - `services.py` — 엔진 호출·재검증·저장 (도메인 로직)
  - `views.py` / `urls.py` — ViewSet + `@action`, DefaultRouter (엔진 도구는 APIView)
- `front/src/` — 입력/생성, 버전 상세(확정·결근 재배정·연차 분석·강건성), 비교 실험

## API (`/api/`)

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `sample/?seed=&n_emp=&n_days=&n_shifts=&start=` | 합성 인스턴스 |
| POST | `validate/` | 입력 검증·확정 차단 사유·사전진단 |
| POST | `diagnose/` | 사전진단·충돌 집합·부족량 진단 |
| POST | `compare/` | 동일 입력 CP-SAT / Greedy / 완전탐색 |
| GET·POST | `schedules/` | 버전 목록 / 생성 (`mode`, `solver`, `alternatives` ≤ 2) |
| GET·DELETE | `schedules/<id>/` | 상세 / 삭제 (확정본은 삭제 불가) |
| POST | `schedules/<id>/confirm/` | revision·hard 조건 재검증 후 확정 |
| POST | `schedules/<id>/repair/` | 결근 → REPAIR 재배정 + 대안 |
| POST | `schedules/<id>/leave-review/` | 연차 반영/미반영 시나리오 비교 |
| POST | `schedules/<id>/robustness/` | 단일 결근 시험 + 이항 위험 |
| POST | `proposals/<id>/adopt/` | 조율안 채택 → 새 버전 |
| PATCH | `leave-reviews/<id>/` | 담당자 판단 기록 |

> MVP는 인증이 없습니다(AllowAny). 운영 전 권한별 개인정보 제한을 적용해야 합니다.
