"""POST /internal/v1/solve 입출력 규격.

api/solve_request.json, api/solve_response.json 은 이 모델에서 export_schema.py 로 생성한다.
필드를 바꿀 때는 이 파일을 고치고 스키마 JSON 을 다시 생성할 것.
시각·시간은 모두 정수 분, 시각은 해당 날짜 00:00 기준 분.
"""
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

DateType = date  # 필드 이름이 date 인 모델에서 타입 이름이 가려지지 않도록 쓰는 별칭


class Horizon(BaseModel):
    """근무표 생성 기간 (시작일·종료일 포함, YYYY-MM-DD, Asia/Seoul).
    이 기간 밖의 날짜는 엔진이 알지 못하며, demands·availability·fixed_assignments 의 날짜는 모두 이 안에 있어야 한다."""

    start_date: date
    end_date: date


class BreakTier(BaseModel):
    """휴게 기준 한 단계: 실근로가 work_minutes 이상이면 휴게가 break_minutes 이상이어야 한다."""

    work_minutes: int = Field(gt=0)
    break_minutes: int = Field(gt=0)


class Rules(BaseModel):
    """사내·법정 하드 제약 파라미터. 값이 null 이면 엔진 기본값을 쓴다.
    하드 제약은 어떤 경우에도 완화하지 않는다."""

    min_rest_minutes: Optional[int] = Field(default=None, ge=0, description="근무 간 최소 휴식(분). null 이면 미적용 (겹치는 근무는 항상 금지)")
    max_consecutive_days: Optional[int] = Field(default=None, ge=1, description="최대 연속 근무일. null 이면 미적용")
    max_daily_minutes: Optional[int] = Field(
        default=None, gt=0, description="1일 최대 실근로(분). null 이면 미적용. 법령 근거 값은 관리자가 승인한 값을 Django 가 넣어 준다"
    )
    max_weekly_minutes: Optional[int] = Field(
        default=None, gt=0, description="법정 주 최대 실근로(분). 직원별 max_weekly_minutes 와 둘 중 작은 값 적용. null 이면 미적용"
    )
    break_tiers: Optional[list[BreakTier]] = Field(
        default=None, description="근무 유형의 법정 최소 휴게 기준. 위반하는 근무 유형이 있으면 요청을 422 로 거절. null 이면 미적용"
    )
    break_coverage_min: Optional[int] = Field(
        default=None, ge=1,
        description="근무군(shifts.family)별로, 그날 수요가 있는 근무군의 근무 시간 내내 휴게 중이 아닌 인원이 이 값 이상. "
        "모자라면 부족(objective.D)으로 집계한다. null 이면 미적용",
    )
    weekly_rest_min_days: Optional[int] = Field(
        default=None, ge=0, le=7,
        description="주(월~일)마다 근무하지 않는 날의 최소 일수(주휴일). 주간 근무일 수 <= 7 - 값. null 이면 미적용",
    )


class ShiftDef(BaseModel):
    """근무 유형 정의. 시각은 당일 00:00 기준 분 (예: 07:00 -> 420).
    실근로시간 = end_minute - start_minute - break_minutes.
    자정을 넘는 야간 근무는 end_minute 를 1440 보다 크게 준다 (예: 22:00~06:00 -> 1320~1800, 최대 24시간).
    야간 근무는 시작한 날짜의 근무로 본다 (1인 1일 1근무·주간 합계·연속 근무일 모두 시작일 기준).
    넘어간 부분은 다음 날 근무 가능 시간대에 들어가야 하고, 휴식은 실제 종료 시각부터 잰다."""

    code: str
    start_minute: int = Field(ge=0, lt=1440)
    end_minute: int = Field(gt=0, le=2880)
    break_minutes: int = Field(default=0, ge=0)
    family: str = Field(default="", description="근무군. 같은 근무군끼리 휴게를 엇갈려 rules.break_coverage_min 을 지킨다")
    break_start_minute: Optional[int] = Field(
        default=None, ge=0, le=2880, description="휴게 시작 시각(당일 00:00 기준 분). 휴게는 break_minutes 동안. null 이면 휴게 시각 미지정"
    )


class EmployeeDef(BaseModel):
    """직원 정보. role 은 Demand.required_role 과 대조되는 자격 코드 (예: MANAGER, STAFF).
    max_weekly_minutes 는 월~일 주간 실근로시간 상한(분, 휴게 제외)."""

    emp_id: str
    name: str = ""
    role: str = "STAFF"
    max_weekly_minutes: int = Field(default=52 * 60, ge=0)
    rest_weekday: Optional[int] = Field(
        default=None, ge=0, le=6, description="지정 휴무 요일(월=0 ~ 일=6). 이 요일에는 배정하지 않는다. null 이면 없음"
    )


class Demand(BaseModel):
    """(날짜, 근무)별 필요 인원.
    required_count(최소 인원): 못 채우면 objective.D 와 shortages 로 보고되고 응답은 INFEASIBLE(+휴가 조정 제안).
    target_count(권장 인원): 가능하면 채운다. 권장 인원까지의 부족은 objective.T, 권장 인원을 넘는 배정은 objective.O.
      null 이면 최소 인원과 같다.
    required_role 이 비어 있지 않으면 그 자격 보유자가 최소 1명 필요하다."""

    date: date
    shift_code: str
    required_count: int = Field(ge=0)
    target_count: Optional[int] = Field(default=None, ge=0, description="권장 인원. 최소 인원 이상. null 이면 최소 인원")
    required_role: str = ""


class TimeWindow(BaseModel):
    """근무 가능 시간대 (당일 00:00 기준 분). start_minute 이상, end_minute 이하."""

    start_minute: int = Field(ge=0, le=1440)
    end_minute: int = Field(gt=0, le=1440)


class Availability(BaseModel):
    """직원이 제출한 (날짜별) 근무 가능 시간.
    근무 시간대가 windows 중 하나에 완전히 들어가야 그 근무에 배정될 수 있다.
    자정을 넘는 근무는 자정 이후 부분이 다음 날 windows 에도 들어가야 한다 (다음 날이 기간 밖이면 당일 부분만 본다).
    항목이 없는 (직원, 날짜)는 근무 불가로 본다.
    다음 배정은 각각 선호 위반(objective.P) 1건으로 집계된다:
      preferred_shift_codes 가 있을 때 그 외 근무, avoided_shift_codes 의 근무, prefer_off=true 인 날의 모든 근무."""

    emp_id: str
    date: date
    windows: list[TimeWindow] = Field(description="근무 가능 시간대. 근무가 이 안에 완전히 들어가야 배정 가능")
    preferred_shift_codes: list[str] = Field(default=[], description="비어 있으면 선호 없음")
    avoided_shift_codes: list[str] = Field(default=[], description="가능하면 피하고 싶은 근무 (교대 회피)")
    prefer_off: bool = Field(default=False, description="가능하면 쉬고 싶은 날 (휴무 선호)")
    blocked_shift_codes: list[str] = Field(
        default=[], description="이 날 배정할 수 없는 근무 (특정 교대 불가, 조율할 수 없는 교대 회피). 시간대가 겹치는 다른 근무는 막지 않는다"
    )


class AdjustableLeave(BaseModel):
    """조정 가능한 휴가일. 평소에는 근무 불가로 보지만(availability 에 없거나 휴가 시간이 잘려 있음),
    최소 인원을 채울 수 없을 때 해결안이 이 날짜만 '휴가 조정 요청' 후보로 쓴다.
    windows: 휴가를 다른 날로 옮기면 근무할 수 있는 시간대 (근무 가능 패턴 기준)."""

    emp_id: str
    date: date
    windows: list[TimeWindow]
    blocked_shift_codes: list[str] = Field(default=[], description="휴가를 옮겨도 배정할 수 없는 근무")


class FixedRef(BaseModel):
    """확정 배정을 가리키는 참조 (날짜, 직원, 근무). 응답에서 충돌·해제 대상을 표시할 때 쓴다."""

    date: date
    emp_id: str
    shift_code: str


class FixedAssignment(FixedRef):
    """이미 확정된 배정. 엔진은 이 배정을 반드시 유지한 채 나머지를 채운다 (가용 시간과 무관하게 고정).
    확정 배정끼리 하드 제약을 위반하면 status=INFEASIBLE 이 되고 conflicts·suggestion 으로 원인과 해제안을 돌려준다.
    is_locked=true 인 배정은 해제안에서도 건드리지 않는다."""

    is_locked: bool = Field(
        default=False, description="true 면 해결책 제안에서도 해제하지 않음 (완료된 과거 실적 등)"
    )


class SolveRequest(BaseModel):
    """POST /internal/v1/solve 요청 본문. 엔진은 이 스냅샷만으로 계산하며 DB 에 접근하지 않는다.
    mode: GENERATE 는 새로 생성한다. REPAIR·LEAVE_CHECK 는 baseline(기존 근무표)을 가능한 한 적게 바꾸는 재계산이다
      (제약은 같고 목표에 C(변경 수)가 D 다음으로 더해진다).
    time_limit_seconds: 계산 1회의 시간 한도 (기본 60초). 최적이 증명되면 그 전에 끝난다.
      INFEASIBLE 시 해제안·휴게 보정안, 부족 시 휴가 조정 요청안 계산으로 응답은 최대 약 2배까지 걸릴 수 있다.
    입력 참조 오류(없는 직원·근무 코드, 기간 밖 날짜 등)는 422 로 거절된다."""

    mode: Literal["GENERATE", "LEAVE_CHECK", "REPAIR"]
    horizon: Horizon
    rules: Rules = Rules()
    shifts: list[ShiftDef]
    employees: list[EmployeeDef]
    demands: list[Demand] = []
    availability: list[Availability] = Field(default=[], description="항목이 없는 (직원, 날짜)는 근무 불가")
    fixed_assignments: list[FixedAssignment] = []
    baseline: list[FixedRef] = Field(
        default=[], description="REPAIR·LEAVE_CHECK: 기존 근무표. 여기서 달라지는 배정 수(objective.C)를 최소화한다"
    )
    adjustable_leave: list[AdjustableLeave] = Field(
        default=[], description="수요 부족 해결안에서 조정을 요청할 수 있는 휴가일. 비어 있으면 부족은 인원 자체 부족으로 본다"
    )
    time_limit_seconds: float = Field(default=60, ge=0.5, le=120)


class ObjectiveValues(BaseModel):
    """목표값 (작을수록 좋음). GENERATE 는 D -> T -> P -> F -> O 순으로 사전식 최소화한다.
    baseline 이 있으면(REPAIR·LEAVE_CHECK) D -> C -> T -> P -> F -> O 순이다.
    D: 최소 부족 = 최소 인원 부족 수 + 필수 자격자 부재 슬롯 수 + 휴게 중 근무군 재실 부족 수
    C: 변경 수 = baseline 에서 빠진 배정 수 + baseline 에 없던 새 배정 수 (baseline 이 없으면 0)
    T: 권장 부족 = 권장 인원이 최소보다 큰 슬롯에서 권장 인원까지 모자란 인원 수
    P: 선호 위반 = 선호 외 근무, 회피 근무, 휴무 선호일 근무로 배정된 건수
    F: 공평성 = 직원 간 총 실근로 분의 (최댓값 - 최솟값)
    O: 권장 초과 = 권장 인원을 넘긴 배정 수 (수요가 없는 슬롯의 배정 포함)"""

    D: int
    C: int = 0
    T: int = 0
    P: int
    F: int
    O: int


class AssignmentOut(BaseModel):
    """배정 결과 한 건. worked_minutes 는 휴게 제외 실근로 분, is_fixed 는 입력 확정 배정이었는지 여부."""

    date: date
    emp_id: str
    shift_code: str
    worked_minutes: int
    is_fixed: bool


class ShortageOut(BaseModel):
    """채우지 못한 인원 조건. missing_count 는 부족 인원.
    kind=demand: (날짜, 근무)의 수요 부족. required_count 는 최소 인원, missing_role 은 배정되지 못한 필수 자격
      (충족되었으면 빈 문자열). 자격만 부족하면 missing_count 는 0 이다.
    kind=break_coverage: 휴게 중 근무군 재실 부족. shift_code 는 근무군의 근무 코드를 '+' 로 이은 값
      (근무가 하나면 그 코드), required_count 는 최소 재실 인원, missing_role 은 빈 문자열."""

    date: date
    shift_code: str
    required_count: int
    assigned_count: int
    missing_count: int
    missing_role: str
    kind: Literal["demand", "break_coverage"]


class EmployeeSummary(BaseModel):
    """직원별 집계: 기간 내 총 실근로 분과 근무일 수."""

    emp_id: str
    worked_minutes: int
    assigned_days: int


class ConflictOut(BaseModel):
    """INFEASIBLE 원인 한 건: 어떤 확정 배정들이 어떤 하드 제약을 위반하는지.
    constraint 종류:
      ONE_SHIFT_PER_DAY     하루 2건 이상 확정 (actual=건수, limit=1)
      MAX_DAILY_MINUTES     확정 근무의 실근로가 1일 최대를 초과 (분)
      WEEKLY_MINUTES        주간 실근로시간 초과 (분)
      MIN_REST              연속된 두 날 근무 사이 휴식 부족 (분)
      MAX_CONSECUTIVE_DAYS  연속 근무일 초과 (일)
      WEEKLY_REST           주간 확정 근무일이 7 - weekly_rest_min_days 초과 (일)
      REST_WEEKDAY          지정 휴무 요일에 확정 근무 (actual=요일, limit=요일)
      MIN_BREAK             근무 유형의 휴게가 법정 최소 미만 (분, shift_code 에 근무 코드, 확정 배정 없음)
      DEMAND_SHORTAGE       하드 제약을 지키면 (date, shift_code) 수요를 못 채움 (actual=배정 가능 인원, limit=필요 인원).
                            해결은 suggestion.extra_assignments(휴가 조정 요청안) 참고"""

    constraint: Literal[
        "ONE_SHIFT_PER_DAY", "MAX_DAILY_MINUTES", "WEEKLY_MINUTES", "MIN_REST", "MAX_CONSECUTIVE_DAYS", "MIN_BREAK",
        "WEEKLY_REST", "REST_WEEKDAY",
        "DEMAND_SHORTAGE",
    ]
    emp_id: str = Field(description="MIN_BREAK / DEMAND_SHORTAGE 이면 빈 문자열")
    fixed_assignments: list[FixedRef] = Field(description="충돌에 관여한 확정 배정")
    actual_value: Optional[int] = Field(description="위반 값 (건수/분/일/인원)")
    limit_value: Optional[int] = Field(description="허용 한도")
    message: str
    shift_code: str = Field(default="", description="MIN_BREAK / DEMAND_SHORTAGE 일 때 근무 유형 코드")
    date: Optional[DateType] = Field(default=None, description="DEMAND_SHORTAGE 일 때 날짜")


class SuggestionOut(BaseModel):
    """INFEASIBLE 일 때의 최선 해결책 (자동 적용되지 않음, 관리자 승인용). 원인에 따라:
      - 확정 배정 충돌: R(해제할 확정 배정 수) -> D -> A(근무 가능 시간대 밖 확정 배정 유지 수) -> P -> F -> O 로
        최소 해제안 (released_assignments). 해제 건수가 같으면 가능 시간대 밖 배정을 먼저 푼다. is_locked 는 해제 안 함
      - 근무 유형 휴게 부족(MIN_BREAK): 시각은 그대로 두고 휴게만 법정 최소로 늘린 근무 유형 (shift_adjustments)
      - 수요 부족(DEMAND_SHORTAGE): adjustable_leave 의 휴가일에 근무하도록 휴가 조정을 요청하는 최소안 (extra_assignments).
        D(부족) -> R(요청 수) -> P -> F -> O 로 최적화. 그래도 남는 shortages 는 인원 자체 부족(채용 필요)
    어느 경우든 법정·정책 하드 제약은 완화하지 않는다. assignments 는 해결책을 반영한 근무표."""

    status: Literal["OPTIMAL", "FEASIBLE"]
    released_assignments: list[FixedRef] = Field(default=[], description="해제를 제안하는 확정 배정 (최소 건수)")
    shift_adjustments: list[ShiftDef] = Field(default=[], description="휴게를 고친 근무 유형 (바뀐 것만)")
    extra_assignments: list[FixedRef] = Field(default=[], description="휴가 조정을 요청해 근무할 (날짜, 직원, 근무). 모두 adjustable_leave 의 날짜")
    objective: ObjectiveValues = Field(description="해제 후 근무표의 목표값")
    assignments: list[AssignmentOut] = Field(description="해제 후 근무표")
    shortages: list[ShortageOut]
    employee_summary: list[EmployeeSummary] = Field(default=[], description="해결책 근무표 기준 직원별 집계")


class SolveResponse(BaseModel):
    """POST /internal/v1/solve 응답 본문.
    status:
      OPTIMAL     모든 목표 단계에서 최적이 증명됨
      FEASIBLE    해는 찾았지만 시간 한도로 최적성 미증명
      INFEASIBLE  하드 제약(법령·정책)을 지키며 근무표를 완성할 수 없음 (확정 배정 충돌, 근무 유형 휴게 위반, 수요 부족)
                  -> objective=null, assignments=[], 원인은 conflicts(+ shortages), 최선 해결책은 suggestion
      UNKNOWN     시간 한도 안에 해도 불가능 증명도 못 함"""

    mode: Literal["GENERATE", "LEAVE_CHECK", "REPAIR"]
    status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"]
    objective: Optional[ObjectiveValues]
    assignments: list[AssignmentOut]
    shortages: list[ShortageOut]
    employee_summary: list[EmployeeSummary]
    conflicts: list[ConflictOut] = Field(default=[], description="status=INFEASIBLE 일 때 원인. 그 외에는 빈 배열")
    suggestion: Optional[SuggestionOut] = Field(
        default=None, description="INFEASIBLE 일 때 확정 배정 해제 제안 (자동 적용 아님). 잠금 배정끼리 충돌하면 null"
    )
    warnings: list[str] = Field(default=[], description="참고용 안내 메시지. 현재는 항상 빈 리스트")
    solve_time_ms: int


class ReviewContext(BaseModel):
    """생성 실패(INFEASIBLE) 근무표를 검토할 때: assignments 는 해결안을 적용한 근무표이고, 이것은 실패 원인과 해결 조치다."""

    conflicts: list[str] = Field(default=[], description="실패 원인 메시지")
    leave_adjustments: list[FixedRef] = Field(default=[], description="휴가 조정을 요청한 (날짜, 직원, 근무)")
    released_assignments: list[FixedRef] = Field(default=[], description="해제를 제안한 확정 배정")
    remaining_shortage: int = Field(default=0, ge=0, description="해결안 적용 후에도 남는 부족 인원")


class ReviewRequest(BaseModel):
    """POST /internal/v1/review: 완성된 근무표를 LLM(GMS)으로 한 번 더 검토한다.
    엔진이 규칙 판정과 집계를 먼저 계산하고(checks), LLM 은 그 사실만 보고 의견을 쓴다. 직원은 emp_id 로만 전달된다."""

    request: SolveRequest
    assignments: list[FixedRef] = Field(description="검토할 근무표 배정 (context 가 있으면 해결안 적용 근무표)")
    context: Optional[ReviewContext] = None


class ReviewCheck(BaseModel):
    rule: str
    limit: Optional[int]
    actual: Optional[int]
    ok: bool


class ReviewFinding(BaseModel):
    level: Literal["violation", "caution", "info"]
    topic: str
    detail: str
    employees: list[str] = Field(description="관련 직원 (EMP + emp_id)")


class ReviewResponse(BaseModel):
    """verdict: pass(문제 없음) / caution(검토 필요) / fail(규칙 위반). checks 중 ok=false 가 있으면 항상 fail.
    LLM 의견은 참고용이며 법률 자문이 아니다."""

    model: str
    prompt_version: str
    verdict: Literal["pass", "caution", "fail"]
    summary: str
    findings: list[ReviewFinding]
    recommendations: list[str]
    checks: list[ReviewCheck]
