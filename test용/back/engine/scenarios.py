"""기획서 인수 테스트(A~E, G) 재현 시나리오 — 합성 자료 (data_source=synthetic).

공통 사업장: 국내 물류 사업장, 직원 6명(E1~E6), 2026-12-14(월)~12-20(일) 7일,
2교대 AM/PM 실근로 480분(휴게 60분), 교대별 2명(하루 4명), 직원 주 최대 2400분(5일).

기준 근무표 101(사례 D·E)은 기획서 API 44 예시의 조율 후 배정에서
금요일 AM의 직원 5를 직원 1로 되돌린 확정본이다.
"""
from __future__ import annotations

import copy

from .model import Employee, Instance, Params, Policy, Shift

DATES = [f"2026-12-{d}" for d in range(14, 21)]           # 월~일
FRI = "2026-12-18"
SHIFTS = [
    Shift("AM", "08:00", "17:00", "12:00", "13:00"),
    Shift("PM", "13:00", "22:00", "17:00", "18:00"),
]
EMPLOYEES = [f"E{i}" for i in range(1, 7)]

# 기준 근무표 101: 날짜 → (AM 2명, PM 2명)
BASELINE_101 = {
    "2026-12-14": (("E1", "E2"), ("E3", "E4")),
    "2026-12-15": (("E1", "E5"), ("E3", "E6")),
    "2026-12-16": (("E1", "E4"), ("E2", "E5")),
    "2026-12-17": (("E2", "E3"), ("E4", "E5")),
    "2026-12-18": (("E1", "E2"), ("E3", "E6")),
    "2026-12-19": (("E3", "E4"), ("E5", "E6")),
    "2026-12-20": (("E1", "E4"), ("E2", "E6")),
}


def baseline_assignment() -> dict:
    a = {(e, d): None for e in EMPLOYEES for d in DATES}
    for d, (am, pm) in BASELINE_101.items():
        for e in am:
            a[e, d] = "AM"
        for e in pm:
            a[e, d] = "PM"
    return a


def base_instance(per_shift: int = 2) -> Instance:
    staffing = {(d, s.id): per_shift for d in DATES for s in SHIFTS}
    return Instance(
        employees=[Employee(e, [], 2400, 2400) for e in EMPLOYEES],
        dates=list(DATES),
        shifts=list(SHIFTS),
        min_staff=dict(staffing),
        target_staff=dict(staffing),
        policy=Policy(weekly_holiday_confirmed=True, contract_minimum_verified=True),
        params=Params(seed=0, time_limit_ms=10_000),
    )


def _repair_instance(today: str = "2026-12-17") -> Instance:
    """확정 근무표 101 기준. today 이전(완료)·당일(진행) 근무는 고정."""
    inst = base_instance()
    inst.baseline = baseline_assignment()
    inst.today = today
    inst.fixed = {(e, d): s for (e, d), s in inst.baseline.items() if d <= today}
    return inst


# ---------------------------------------------------------------- 사례
def scenario_a() -> Instance:
    """A 정상 최초 생성."""
    return base_instance()


def scenario_b(relaxed: tuple[str, ...] = ()) -> Instance:
    """B 금요일 최소 4명인데 임시 휴무 E4·E5·E6 → 가용 3명. relaxed: 동의로 해제한 임시 휴무."""
    inst = base_instance()
    inst.unavailable = {(e, FRI) for e in ("E4", "E5", "E6") if e not in relaxed}
    return inst


C_DAY = "2026-12-17"
C_CONFIRMED_LEAVE = (("E1", C_DAY), ("E2", C_DAY))
C_NEW_REQUEST = ("E3", C_DAY)


def scenario_c() -> Instance:
    """C 목요일 확정 연차 E1·E2 (+ 신규 신청 E3는 analyze_leave에서 시나리오로 반영)."""
    inst = base_instance()
    inst.unavailable = set(C_CONFIRMED_LEAVE)
    return inst


def scenario_d() -> Instance:
    """D 확정 근무표 101에서 금요일 E1 결근 (목요일 기준, 14~17일 고정)."""
    inst = _repair_instance()
    inst.unavailable = {("E1", FRI)}
    return inst


def scenario_e() -> Instance:
    """E D에서 유일한 대체 후보 E5가 거부(금요일 불가)하고 E4도 불가 → 대체 불가."""
    inst = scenario_d()
    inst.unavailable |= {("E5", FRI), ("E4", FRI)}
    return inst


def scenario_g() -> Instance:
    """G 8시간 근로인데 휴게 30분 → 입력 오류."""
    inst = base_instance()
    inst.shifts = [Shift("AM", "08:00", "16:30", "12:00", "12:30"), SHIFTS[1]]
    return inst


CATALOG = {
    "A": ("정상 최초 생성", "GENERATE", scenario_a,
          "OPTIMAL · 28배정 · 224시간 · 직원별 4~5일 · 필수조건 100%"),
    "B": ("임시 휴무 3명 → 1명 부족", "GENERATE", scenario_b,
          "INFEASIBLE · 부족량 1 · 충돌 집합 = 금요일 AM/PM 최소 인원 + E4·E5·E6 휴무. E6 해제 시 가능"),
    "C": ("확정 연차 2명 + 신규 신청 1명", "LEAVE_CHECK", scenario_c,
          "미반영 가능 / 반영 시 INFEASIBLE · 부족 1 · 신청은 반려하지 않음 (연차 분석으로 확인)"),
    "D": ("확정 근무표 금요일 E1 결근", "REPAIR", scenario_d,
          "C=2 (E1 AM→휴무 강제, E5 휴무→AM 자발) · 28배정 중 27개 유지 · 동의 필요 E5"),
    "E": ("대체 후보 거부 → 대체 불가", "REPAIR", scenario_e,
          "INFEASIBLE · 배정 없음 · 확정 불가 · 부족 1"),
    "G": ("8시간 근로 · 휴게 30분", "GENERATE", scenario_g,
          "MODEL_INVALID · 입력 오류 (API 400)"),
}


def get(key: str) -> Instance:
    return copy.deepcopy(CATALOG[key][2]())
