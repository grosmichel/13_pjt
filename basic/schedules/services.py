"""근무/휴무 요청의 배치 가능 여부 판별 로직.

외부 엔진(예: FastAPI LEAVE_CHECK 모드)으로 바꿀 때는 check_request_feasibility 의
내부만 HTTP 호출로 교체하면 된다. 입력/출력 형태는 그대로 유지한다.

[현재 방식] 규칙 기반 검사 (OR-Tools 미사용)
- "현재 배정표를 그대로 두고 이 요청 하나만 반영하면 하드 제약을 위반하는가?"만 판별한다.
- 다른 직원의 배정은 바꾸지 않으므로 조회 + 덧셈/비교만으로 답이 나온다.

[향후 확장 계획] OR-Tools(CP-SAT) 2단계 판별
1단계: 지금의 규칙 검사. FEASIBLE 이면 바로 반환한다.
2단계: INFEASIBLE 일 때만 CP-SAT 으로 "다른 직원을 재배치하면 가능한가?"를 탐색한다.
- 이 파일의 규칙 검사 함수들은 버리지 않고 1단계로 그대로 사용한다.
- 2단계 구현 전에 정해야 할 것: 재배치 허용 범위(당일/주간), 확정(is_confirmed) 배정 이동 허용 여부,
  여러 해가 있을 때 선택 기준(변경 인원 최소화 등).
- 응답 형식(is_feasible / status / reasons)은 유지하고, 필요하면 결과 출처 필드(예: engine)만 추가한다.
- schedules/tests.py 의 시나리오가 입력→결과 계약 역할을 하므로, 엔진 교체 후에도 통과해야 한다.
"""
from datetime import timedelta

from .models import DailyDemand, Employee, ScheduleAssignment, Shift

MIN_REST_MINUTES = 11 * 60  # 근무 간 최소 휴식 660분
DAY_MINUTES = 24 * 60


def check_request_feasibility(payload):
    """payload: {"emp_id", "date"(date), "request_type", "target_shift"} -> 판별 결과 dict"""
    employee = Employee.objects.get(emp_id=payload["emp_id"])
    work_date = payload["date"]
    reasons = []

    if payload["request_type"] == "LEAVE":
        reasons += check_leave_demand(employee, work_date)
    else:
        shift = Shift.objects.get(code=payload["target_shift"])
        reasons += check_duplicate_assignment(employee, work_date)
        reasons += check_weekly_minutes(employee, work_date, shift)
        reasons += check_rest_interval(employee, work_date, shift)

    return build_result(reasons)


def build_result(reasons):
    is_feasible = len(reasons) == 0
    return {
        "is_feasible": is_feasible,
        "status": "FEASIBLE" if is_feasible else "INFEASIBLE",
        "reasons": reasons,
    }


def worked_minutes(shift):
    """휴게시간을 제외한 실 근로시간(분)."""
    return shift.end_minute - shift.start_minute - shift.break_minutes


def get_assignment(employee, work_date):
    return ScheduleAssignment.objects.filter(employee=employee, date=work_date).select_related("shift").first()


# 1) 최소 필요 인원 / 필수 자격
def check_leave_demand(employee, work_date):
    current = get_assignment(employee, work_date)
    if current is None:
        return []  # 원래 근무가 없으면 휴무로 빠져도 인원 변화 없음

    demand = DailyDemand.objects.filter(date=work_date, shift=current.shift).first()
    if demand is None:
        return []

    remaining = ScheduleAssignment.objects.filter(date=work_date, shift=current.shift).exclude(employee=employee)
    reasons = []
    if remaining.count() < demand.required_count:
        reasons.append(
            f"해당 날짜 {current.shift.code} 근무의 최소 필요 인원({demand.required_count}명)이 부족해집니다."
        )
    if demand.required_role and not remaining.filter(employee__role=demand.required_role).exists():
        reasons.append(
            f"해당 날짜 {current.shift.code} 근무에 필수 자격({demand.required_role}) 보유자가 없어집니다."
        )
    return reasons


# 2) 1인 1일 중복 근무
def check_duplicate_assignment(employee, work_date):
    current = get_assignment(employee, work_date)
    if current is None:
        return []
    return [f"{work_date} 에 이미 {current.shift.code} 근무가 배정되어 있습니다 (1인 1일 1근무)."]


# 3) 주간 최대 근로시간 (월~일, 휴게 제외)
def check_weekly_minutes(employee, work_date, shift):
    week_start = work_date - timedelta(days=work_date.weekday())
    week_end = week_start + timedelta(days=6)
    week_assignments = ScheduleAssignment.objects.filter(
        employee=employee, date__range=(week_start, week_end)
    ).exclude(date=work_date).select_related("shift")

    total = worked_minutes(shift)
    for assignment in week_assignments:
        total += worked_minutes(assignment.shift)

    if total > employee.max_weekly_minutes:
        return [f"주간 근로시간이 {total}분으로 최대 {employee.max_weekly_minutes}분을 초과합니다."]
    return []


# 4) 전날·다음날 근무와의 최소 휴식 시간
def check_rest_interval(employee, work_date, shift):
    reasons = []

    prev = get_assignment(employee, work_date - timedelta(days=1))
    if prev is not None:
        rest = shift.start_minute + DAY_MINUTES - prev.shift.end_minute
        if rest < MIN_REST_MINUTES:
            reasons.append(f"전날 {prev.shift.code} 근무와의 휴식 시간이 {rest}분으로 최소 {MIN_REST_MINUTES}분 미만입니다.")

    nxt = get_assignment(employee, work_date + timedelta(days=1))
    if nxt is not None:
        rest = nxt.shift.start_minute + DAY_MINUTES - shift.end_minute
        if rest < MIN_REST_MINUTES:
            reasons.append(f"다음날 {nxt.shift.code} 근무와의 휴식 시간이 {rest}분으로 최소 {MIN_REST_MINUTES}분 미만입니다.")

    return reasons
