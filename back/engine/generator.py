"""합성(synthetic) 인스턴스 생성기. 실험 결과에는 data_source="synthetic"으로 구분 기록한다."""
from __future__ import annotations

import random
from datetime import date, timedelta

from .model import Employee, Instance, Params, Policy, Shift

SHIFTS = [
    Shift("D", "08:00", "17:00", "12:00", "13:00"),   # 480분
    Shift("E", "13:00", "22:00", "17:00", "18:00"),   # 480분
    Shift("M", "10:00", "14:30", "12:00", "12:30"),   # 240분
]


def random_instance(seed: int, n_emp: int = 3, n_days: int = 3, n_shifts: int = 2,
                    start: str = "2026-12-14", with_baseline: bool = False,
                    p_unavail: float = 0.15, qual_rate: float = 0.5) -> Instance:
    rng = random.Random(seed)
    shifts = SHIFTS[:n_shifts]
    d0 = date.fromisoformat(start)
    dates = [(d0 + timedelta(days=i)).isoformat() for i in range(n_days)]
    emps = []
    for i in range(n_emp):
        cap = rng.choice([960, 1440, 1920, 2400])
        emps.append(Employee(
            id=f"E{i + 1}",
            qualifications=["lead"] if rng.random() < qual_rate else [],
            weekly_cap_minutes=cap,
            contract_weekly_minutes=rng.choice([cap, cap, 1200, 0]),
        ))
    min_staff, target = {}, {}
    for d in dates:
        for s in shifts:
            m = rng.choice([0, 1, 1, 1])
            min_staff[d, s.id] = m
            target[d, s.id] = m + rng.choice([0, 0, 1])
    qual_min = {(d, shifts[0].id, "lead"): 1 for d in dates if rng.random() < 0.3}
    unavailable = {(e.id, d) for e in emps for d in dates if rng.random() < p_unavail}
    want_off = {(e.id, d): rng.randint(1, 5) for e in emps for d in dates
                if (e.id, d) not in unavailable and rng.random() < 0.2}
    want_shift = {(e.id, d, rng.choice(shifts).id): rng.randint(1, 5) for e in emps for d in dates
                  if rng.random() < 0.1}
    inst = Instance(
        employees=emps, dates=dates, shifts=shifts,
        min_staff=min_staff, target_staff=target, qual_min=qual_min,
        unavailable=unavailable, want_off=want_off, want_shift=want_shift,
        today=(d0 - timedelta(days=1)).isoformat(),
        policy=Policy(weekly_holiday_confirmed=True, contract_minimum_verified=True),
        params=Params(seed=seed, time_limit_ms=10_000),
    )
    if with_baseline:
        # 기준 근무표: 무작위 배정 (일부 칸은 새 결근 때문에 강제 변경 대상이 됨)
        inst.baseline = {(e.id, d): rng.choice([None] + [s.id for s in shifts]) for e in emps for d in dates}
    return inst
