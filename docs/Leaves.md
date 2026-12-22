# 연차 관리와 영향 분석

기본 경로는 `/api/v1/workplaces/{wid}/`이다. 세션 인증과 활성 소속을 확인하며 모든 쓰기 요청에 정수 `expected_revision`이 필요하다. 요청 일시는 오프셋을 포함한 ISO 형식 또는 한국 현지 시각으로 입력한다.

| 경로 | 권한 및 입력 | 결과 |
|---|---|---|
| GET `leave-grants/` | 직원 본인, 관리자는 소속 전체 | 부여일·만료일·부여량, 건별 잔여 분과 원거래 목록 |
| POST `leave-grants/` | 관리자, employee_id, granted_minutes, granted_date, expiry_date | 201, 양수만 허용 |
| GET `leaves/` | 직원 본인, 관리자는 소속 전체 | 신청 기간, 상태, 산정 분, 반려·취소 사유 |
| POST `leaves/` | 본인, start_at, end_at, leave_type=annual, 사전 신청 시 provisional_shifts | 201, pending. 아직 차감하지 않음 |
| POST `leaves/{id}/analyze/` | 관리자, request_id | 개별·동시 신청에 따른 인력 영향, 분석 기록 저장. revision 유지 |
| POST `leaves/{id}/approve/` | 관리자, request_id | pending → approved. 차감 및 충돌 표 표시 |
| POST `leaves/{id}/reject/` | 관리자, request_id, reason | pending → rejected. 차감 없음 |
| POST `leaves/{id}/cancel/` | pending은 본인, approved는 관리자. request_id, reason 필수 | cancelled. 승인 건만 원거래에 대응하는 양수 거래 생성 |

검토 응답에는 신청 번호, 상태, 잔여량 기준일과 분, 분석 내역, 변경 번호가 담긴다. 동일 신청·사용자·작업·요청 ID·revision·사유로 재전송하면 저장했던 응답을 돌려준다. 다른 입력의 ID 재사용과 변경 번호 불일치는 409다. 같은 ID의 요청을 재시도할 때는 기존 요청 본문을 유지한다.

## 장부와 검토 기준

- 배정과 신청의 교집합에서 휴게시간을 뺀다. 시작 시각은 포함하고 종료 시각은 제외한다. 주간 계약시간을 임의의 일수로 나누지 않는다. 날짜마다 양수 계약이 하나 있어야 한다.
- 실험 모드에서만 v4 합성 예정표를 보조 근거로 허용한다. 같은 기간에 확정 버전이 있는 근무표는 확정 배정을 쓴다. 일반 신청은 기간에 계획되지 않은 구간이 있거나 실근로가 0분이면 409로 검토를 요청한다. 예정표가 없으면 아래의 사전 신청과 관리자 초안 절차를 사용한다.
- 남은 분은 부여량에 거래의 부호 있는 분을 더한다. 계산 시 사용일이 유효기간 양 끝을 포함하여 기간 안에 있어야 한다. 자정을 넘는 근무는 실제 날짜별로 나눈다. 만료일, ID 순으로 나눠 쓰고 복구할 때 만료일을 바꾸지 않는다. 화면 기준일은 유효기간 필터이며 과거 시점 잔액을 재구성한 값이 아니다.
- 승인 시 사업장 변경 번호, 휴가 상태와 예정 근무, 중복 신청, 장부를 재검사한다. 차감, 신청 상태 변경, 충돌 근무표의 `needs_repair` 표시, 검토 기록은 한 트랜잭션으로 저장한다. 기존 확정 버전과 배정은 유지된다. 취소 후 다른 충돌 가능성이 있어 근무표는 재검토 상태를 유지한다.
- 승인 후 재조율은 별도 절차다. 승인 건을 조건으로 다시 계산하며 연차를 두 번 차감하지 않는다. 합성 예정표는 실제 확정 버전이 아니므로 승인 후 확정표 기반 재조율의 기준 버전으로 쓸 수 없다.

## 예정표가 없는 기간의 사전 신청

- 직원이 `provisional_shifts`에 `[{"work_date":"2027-01-04","shift_id":1}]`처럼 교대 시작일과 교대 번호를 보낸다. 1일 1건, 최대 366건이다. 등록된 양수 목표 수요와 계약을 확인하고 휴게와 자정을 반영한다. 직원이 분수를 직접 지정할 수 없다.
- 기존 LeaveReview의 estimate 단계에 교대와 날짜별 근로분을 보관한다. 본인과 관리자는 신청 목록에서 estimated, provisional_shifts, daily_minutes를 확인한다. 신청만으로 장부나 배정은 바뀌지 않는다.
- 관리자는 신청 기간으로 초안을 요청한다. 현재 변경 번호의 검증된 계산 초안에서만 대안을 비교한다. 승인하려면 확정 배정의 교대, 날짜별 분수와 신청이 일치해야 한다. 일치하지 않으면 기존 신청을 반려하거나 철회하고 다시 신청한다.
- 같은 확정표 안에서 승인 전 조율을 선택하면 관리자 최종 확인과 동의 범위 검증 뒤 승인·차감·검토 이력·새 버전을 한 트랜잭션에 저장한다. 외부 호출은 잠금 밖에서 처리한다. 실패하면 전부 취소하고 응답이 달라지면 재동의를 요구한다.
- [회귀 검사](../backend/planner/test_preapproval.py)와 [브라우저 시나리오](../tests/preapproval_browser.py)에는 합성 자료와 고정된 계산 응답만 사용한다.

## 영향 분석

교대별 부족 추정은 해당 교대 배정에서 신청자와 해당 시간에 승인된 휴가자를 제외한 인원을 최소 인원과 비교한다. 동시 신청 시나리오는 추가로 같은 시간과 겹치는 대기자를 제외한다. 부족량은 영향받은 교대별 부족의 합이다. 수요가 없으면 최소 인원은 null이고 합산에서 제외한다. 중간에 일부만 겹치는 휴가도 한 명으로 제외하는 보수적인 추정이다. 자격별 부족과 대체 배치 가능 여부는 이 단순 추정으로 판단할 수 없다. 자동 반려하지 않는다.

`AI_MOCK=1`에서는 대체 편성 엔진 상태를 NOT_RUN으로 표시한다. 실서버용 초안은 단일 기준표에서 두 번의 LEAVE_CHECK를 호출한다. `operation=generate`, `event.type=leave_review`, `event.parameters.scenario=individual|combined`와 `pending_ids`를 전달한다. 진단용 입력에서만 대기 건을 승인 휴가 목록에 포함한다. 신청 사유와 성명은 보내지 않는다. 응답이 FEASIBLE/OPTIMAL이면 독립 검증을 거친 지표만 저장한다. 호출 중 잠금은 잡지 않으며 저장 직전 revision과 권한을 다시 확인한다. 서버 계약, 대규모 연속 호출 시간, 실제 진단 결과는 팀장 통합 후 확인해야 한다.

## 검증

`backend`에서 `python -m pytest planner/test_leaves.py -q` 실행. SQLite 14건 통과. 외부 엔진 분기는 테스트 대역을 사용했다. 별도 v4 복제 DB에서 5개 사업장 각각 대기 건의 분석, 승인, 취소가 모두 HTTP 200이었고 7,200 → 6,780 → 7,200분을 확인했다.

추가로 파일 기반 SQLite에서 서로 다른 ID와 동일 변경 번호로 두 스레드가 승인한 결과는 HTTP 200과 409 각 한 건, 사용 거래와 검토 각 한 건이었다. 아래 코드를 `backend`에서 임시 Python 파일로 실행해 재현할 수 있다. 빈 임시 DB만 사용한다. MySQL 동시성 검증은 별도 테스트 DB에서 수행해야 한다.

```python
import os
import tempfile

with tempfile.TemporaryDirectory() as directory:
    os.environ.update(
        SQLITE_PATH=os.path.join(directory, "race.sqlite3"),
        DB_ENGINE="sqlite",
        ALLOWED_HOSTS="testserver",
        APP_MODE="demo",
    )
    from concurrent.futures import ThreadPoolExecutor
    import django

    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()
    from django.core.management import call_command
    from django.db import close_old_connections, connections
    from planner.test_leaves import office, submit, grant, review
    from planner.models import LeaveTransaction, LeaveReview, User
    from rest_framework.test import APIClient
    from threading import Barrier

    call_command("migrate", verbosity=0)
    o = office.__wrapped__()
    grant(o)
    assert submit(o).status_code == 201
    gate = Barrier(2)

    def do_approval(i):
        close_old_connections()
        client = APIClient()
        client.force_authenticate(user=User.objects.get(username="manager"))
        gate.wait(timeout=5)
        try:
            return review(o, "approve", key=f"approval-{i}", client=client).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = sorted(executor.map(do_approval, [1, 2]))
    print(
        "HTTP",
        statuses,
        "entries",
        LeaveTransaction.objects.count(),
        "reviews",
        LeaveReview.objects.count(),
    )
    assert (
        statuses == [200, 409]
        and LeaveTransaction.objects.count() == 1
        and LeaveReview.objects.count() == 1
    )

    connections.close_all()
```
