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


class LawVersion(BaseModel):
    """계산에 적용한 법령 버전.
    confirmed=false(미확정 법령)이면 응답의 demo_only 가 true 가 된다."""

    id: str
    confirmed: bool = False


class BreakTier(BaseModel):
    """휴게 기준 한 단계: 실근로가 work_minutes 이상이면 휴게가 break_minutes 이상이어야 한다."""

    work_minutes: int = Field(gt=0)
    break_minutes: int = Field(gt=0)


class Rules(BaseModel):
    """사내·법정 하드 제약 파라미터. 값이 null 이면 엔진 기본값을 쓴다.
    하드 제약은 어떤 경우에도 완화하지 않는다. approved=false(미승인 규칙)이면 demo_only=true."""

    min_rest_minutes: Optional[int] = Field(default=None, ge=0, description="근무 간 최소 휴식(분). 기본 660")
    max_consecutive_days: Optional[int] = Field(default=None, ge=1, description="최대 연속 근무일. 기본 6")
    max_daily_minutes: Optional[int] = Field(
        default=None, gt=0, description="1일 최대 실근로(분). null 이면 미적용. 법령 근거 값은 관리자가 승인한 값을 Django 가 넣어 준다"
    )
    max_weekly_minutes: Optional[int] = Field(
        default=None, gt=0, description="법정 주 최대 실근로(분). 직원별 max_weekly_minutes 와 둘 중 작은 값 적용. null 이면 미적용"
    )
    break_tiers: Optional[list[BreakTier]] = Field(
        default=None, description="근무 유형의 법정 최소 휴게 기준. 위반하는 근무 유형이 있으면 요청을 422 로 거절. null 이면 미적용"
    )
    approved: bool = Field(default=False, description="규칙 세트가 승인되었는지. false 면 demo_only=true")


class ShiftDef(BaseModel):
    """근무 유형 정의. 시각은 당일 00:00 기준 분 (예: 07:00 -> 420).
    실근로시간 = end_minute - start_minute - break_minutes.
    자정을 넘는 야간 근무(end_minute > 1440)는 현재 범위 밖이라 받지 않는다."""

    code: str
    start_minute: int = Field(ge=0, le=1440)
    end_minute: int = Field(gt=0, le=1440)
    break_minutes: int = Field(default=0, ge=0)


class EmployeeDef(BaseModel):
    """직원 정보. role 은 Demand.required_role 과 대조되는 자격 코드 (예: MANAGER, STAFF).
    max_weekly_minutes 는 월~일 주간 실근로시간 상한(분, 휴게 제외)."""

    emp_id: str
    name: str = ""
    role: str = "STAFF"
    max_weekly_minutes: int = Field(default=52 * 60, ge=0)


class Demand(BaseModel):
    """(날짜, 근무)별 필요 인원. 소프트 목표로 다룬다.
    인원이 모자라도 INFEASIBLE 이 아니며, 부족분은 objective.D 와 shortages 로 보고된다.
    required_role 이 비어 있지 않으면 그 자격 보유자가 최소 1명 필요하다."""

    date: date
    shift_code: str
    required_count: int = Field(ge=0)
    required_role: str = ""


class TimeWindow(BaseModel):
    """근무 가능 시간대 (당일 00:00 기준 분). start_minute 이상, end_minute 이하."""

    start_minute: int = Field(ge=0, le=1440)
    end_minute: int = Field(gt=0, le=1440)


class Availability(BaseModel):
    """직원이 제출한 (날짜별) 근무 가능 시간.
    근무 시간대가 windows 중 하나에 완전히 들어가야 그 근무에 배정될 수 있다.
    항목이 없는 (직원, 날짜)는 근무 불가로 본다.
    preferred_shift_codes 가 있으면 그 외 근무 배정은 선호 위반(objective.P)으로 집계된다."""

    emp_id: str
    date: date
    windows: list[TimeWindow] = Field(description="근무 가능 시간대. 근무가 이 안에 완전히 들어가야 배정 가능")
    preferred_shift_codes: list[str] = Field(default=[], description="비어 있으면 선호 없음")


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
    mode: 현재 GENERATE 만 구현 (LEAVE_CHECK, REPAIR 는 501).
    time_limit_seconds: 계산 1회의 시간 한도 (기본 60초). 최적이 증명되면 그 전에 끝난다.
      INFEASIBLE 시 해제안·휴게 보정안, 부족 시 추가 근무 요청안 계산으로 응답은 최대 약 2배까지 걸릴 수 있다.
    입력 참조 오류(없는 직원·근무 코드, 기간 밖 날짜 등)는 422 로 거절된다."""

    mode: Literal["GENERATE", "LEAVE_CHECK", "REPAIR"]
    law_version: LawVersion
    horizon: Horizon
    rules: Rules = Rules()
    shifts: list[ShiftDef]
    employees: list[EmployeeDef]
    demands: list[Demand] = []
    availability: list[Availability] = Field(default=[], description="항목이 없는 (직원, 날짜)는 근무 불가")
    fixed_assignments: list[FixedAssignment] = []
    time_limit_seconds: float = Field(default=60, ge=0.5, le=120)


class ObjectiveValues(BaseModel):
    """목표값 (작을수록 좋음). GENERATE 는 D -> P -> F -> O 순으로 사전식 최소화한다.
    D: 목표 부족 = 부족 인원 수 + 필수 자격자 부재 슬롯 수
    P: 선호 위반 = 선호하지 않은 근무로 배정된 건수
    F: 공평성 = 직원 간 총 실근로 분의 (최댓값 - 최솟값)
    O: 목표 초과 = 필요 인원을 넘긴 배정 수 (수요가 없는 슬롯의 배정 포함)"""

    D: int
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
    """수요를 채우지 못한 (날짜, 근무). missing_count 는 부족 인원,
    missing_role 은 배정되지 못한 필수 자격 (충족되었으면 빈 문자열)."""

    date: date
    shift_code: str
    required_count: int
    assigned_count: int
    missing_count: int
    missing_role: str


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
      MIN_BREAK             근무 유형의 휴게가 법정 최소 미만 (분, shift_code 에 근무 코드, 확정 배정 없음)
      DEMAND_SHORTAGE       하드 제약을 지키면 (date, shift_code) 수요를 못 채움 (actual=배정 가능 인원, limit=필요 인원).
                            해결은 suggestion.extra_assignments(추가 근무 요청안) 참고"""

    constraint: Literal[
        "ONE_SHIFT_PER_DAY", "MAX_DAILY_MINUTES", "WEEKLY_MINUTES", "MIN_REST", "MAX_CONSECUTIVE_DAYS", "MIN_BREAK",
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
      - 수요 부족(DEMAND_SHORTAGE): 근무 가능 제출이 없는 날(휴무일)에 추가 근무를 요청하는 최소안 (extra_assignments).
        D(부족) -> R(요청 수) -> P -> F -> O 로 최적화. 그래도 남는 shortages 는 인원 자체 부족(채용 필요)
    어느 경우든 법정·정책 하드 제약은 완화하지 않는다. assignments 는 해결책을 반영한 근무표."""

    status: Literal["OPTIMAL", "FEASIBLE"]
    released_assignments: list[FixedRef] = Field(default=[], description="해제를 제안하는 확정 배정 (최소 건수)")
    shift_adjustments: list[ShiftDef] = Field(default=[], description="휴게를 고친 근무 유형 (바뀐 것만)")
    extra_assignments: list[FixedRef] = Field(default=[], description="추가 근무를 요청할 (날짜, 직원, 근무)")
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
      UNKNOWN     시간 한도 안에 해도 불가능 증명도 못 함
    demo_only: 법령 미확정 또는 규칙 미승인 입력으로 계산한 결과면 true (운영 적용 금지)."""

    mode: Literal["GENERATE", "LEAVE_CHECK", "REPAIR"]
    status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"]
    demo_only: bool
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
