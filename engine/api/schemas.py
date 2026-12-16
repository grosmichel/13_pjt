"""POST /internal/v1/solve 입출력 규격.

api/solve_request.json, api/solve_response.json 은 이 모델에서 export_schema.py 로 생성한다.
필드를 바꿀 때는 이 파일을 고치고 스키마 JSON 을 다시 생성할 것.
시각·시간은 모두 정수 분, 시각은 해당 날짜 00:00 기준 분.
"""
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field


class Horizon(BaseModel):
    start_date: date
    end_date: date


class LawVersion(BaseModel):
    id: str
    confirmed: bool = False


class Rules(BaseModel):
    min_rest_minutes: Optional[int] = Field(default=None, ge=0, description="근무 간 최소 휴식(분). 기본 660")
    max_consecutive_days: Optional[int] = Field(default=None, ge=1, description="최대 연속 근무일. 기본 6")
    approved: bool = Field(default=False, description="규칙 세트가 승인되었는지. false 면 demo_only=true")


class ShiftDef(BaseModel):
    code: str
    start_minute: int = Field(ge=0, le=1440)
    end_minute: int = Field(gt=0, le=1440)
    break_minutes: int = Field(default=0, ge=0)


class EmployeeDef(BaseModel):
    emp_id: str
    name: str = ""
    role: str = "STAFF"
    max_weekly_minutes: int = Field(default=52 * 60, ge=0)


class Demand(BaseModel):
    date: date
    shift_code: str
    required_count: int = Field(ge=0)
    required_role: str = ""


class TimeWindow(BaseModel):
    start_minute: int = Field(ge=0, le=1440)
    end_minute: int = Field(gt=0, le=1440)


class Availability(BaseModel):
    emp_id: str
    date: date
    windows: list[TimeWindow] = Field(description="근무 가능 시간대. 근무가 이 안에 완전히 들어가야 배정 가능")
    preferred_shift_codes: list[str] = Field(default=[], description="비어 있으면 선호 없음")


class FixedAssignment(BaseModel):
    date: date
    emp_id: str
    shift_code: str


class SolveRequest(BaseModel):
    mode: Literal["GENERATE", "LEAVE_CHECK", "REPAIR"]
    law_version: LawVersion
    horizon: Horizon
    rules: Rules = Rules()
    shifts: list[ShiftDef]
    employees: list[EmployeeDef]
    demands: list[Demand] = []
    availability: list[Availability] = Field(default=[], description="항목이 없는 (직원, 날짜)는 근무 불가")
    fixed_assignments: list[FixedAssignment] = []
    time_limit_seconds: float = Field(default=10, ge=0.5, le=120)


class ObjectiveValues(BaseModel):
    D: int
    P: int
    F: int
    O: int


class AssignmentOut(BaseModel):
    date: date
    emp_id: str
    shift_code: str
    worked_minutes: int
    is_fixed: bool


class ShortageOut(BaseModel):
    date: date
    shift_code: str
    required_count: int
    assigned_count: int
    missing_count: int
    missing_role: str


class EmployeeSummary(BaseModel):
    emp_id: str
    worked_minutes: int
    assigned_days: int


class SolveResponse(BaseModel):
    mode: Literal["GENERATE", "LEAVE_CHECK", "REPAIR"]
    status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"]
    demo_only: bool
    objective: Optional[ObjectiveValues]
    assignments: list[AssignmentOut]
    shortages: list[ShortageOut]
    employee_summary: list[EmployeeSummary]
    solve_time_ms: int
