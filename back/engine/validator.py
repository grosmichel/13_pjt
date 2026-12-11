"""독립 제약 검사기 + 지표 계산.

솔버 모델 코드와 공유하지 않고 배정 결과(assignment)만 보고 다시 계산한다.
동시간 인원 요구는 분 단위로 전수 검사한다(솔버의 구간 분할과 독립).
assignment: {(employee, date): shift_id | None}
"""
from __future__ import annotations

from .model import LEGAL_DAILY_CAP, Instance

OBJECTIVE_KEYS = ("C", "W", "D", "P", "F", "O", "R")


def check_assignment(inst: Instance, assign: dict) -> list[str]:
    v: list[str] = []
    E, D, S = inst.employee_ids, inst.dates, set(inst.shift_ids)
    for e in E:
        for d in D:
            if (e, d) not in assign:
                v.append(f"MISSING_CELL {e} {d}")
    if v:
        return v
    for (e, d), s in assign.items():
        if s is not None and s not in S:
            v.append(f"UNKNOWN_SHIFT {e} {d} {s}")
    if v:
        return v

    work = {s.id: s.work_minutes for s in inst.shifts}
    quals = {e.id: set(e.qualifications) for e in inst.employees}

    for (e, d) in inst.unavailable:
        if assign[e, d] is not None:
            v.append(f"UNAVAILABLE_ASSIGNED {e} {d}")
    for (e, d), s in inst.fixed.items():
        if assign[e, d] != s:
            v.append(f"FIXED_CHANGED {e} {d} expected={s} got={assign[e, d]}")
    for (e, d), s in assign.items():
        if s is not None and work[s] > LEGAL_DAILY_CAP:
            v.append(f"DAILY_CAP {e} {d}")

    for d in D:
        for s in inst.shift_ids:
            n = sum(1 for e in E if assign[e, d] == s)
            m = inst.min_staff.get((d, s), 0)
            if n < m:
                v.append(f"MIN_STAFF {d} {s} n={n} < m={m}")
    for (d, s, k), m in inst.qual_min.items():
        n = sum(1 for e in E if assign[e, d] == s and k in quals[e])
        if n < m:
            v.append(f"QUAL_MIN {d} {s} {k} n={n} < m={m}")

    shifts = {s.id: s for s in inst.shifts}
    for c in inst.coverage:
        lo, hi = (int(x[:2]) * 60 + int(x[3:]) for x in (c.start, c.end))
        for minute in range(lo, hi):
            n = sum(
                1 for e in E
                if assign[e, c.date] is not None
                and shifts[assign[e, c.date]].is_working_at(minute)
                and (c.qualification is None or c.qualification in quals[e])
            )
            if n < c.min_count:
                v.append(f"COVERAGE {c.key} at {minute // 60:02d}:{minute % 60:02d} n={n} < {c.min_count}")
                break

    for e in E:
        for w in inst.weeks:
            total = inst.existing_minutes.get((e, w), 0) + sum(
                work[assign[e, d]] for d in inst.dates_in_week(w) if assign[e, d] is not None)
            if total > inst.weekly_limit(e):
                v.append(f"WEEKLY_CAP {e} {w} {total} > {inst.weekly_limit(e)}")
    return v


def fairness(inst: Instance, assign: dict) -> dict:
    work = {s.id: s.work_minutes for s in inst.shifts}
    F, per_week = 0, {}
    for w in inst.weeks:
        qs = {}
        for e in inst.employee_ids:
            B = inst.fairness_B(e, w)
            if B <= 0:
                continue   # B=0은 비교군 제외
            T = inst.existing_minutes.get((e, w), 0) + sum(
                work[assign[e, d]] for d in inst.dates_in_week(w) if assign[e, d] is not None)
            qs[e] = (1000 * T) // B
        if len(qs) >= 2:
            vals = list(qs.values())
            gap = max(vals) - min(vals)
            mean = sum(vals) / len(vals)
            F += gap
            per_week[w] = {"q": qs, "max_gap": gap, "mean_abs_dev": round(sum(abs(x - mean) for x in vals) / len(vals), 2)}
        else:
            per_week[w] = {"q": qs, "max_gap": 0, "mean_abs_dev": 0.0}
    return {"F": F, "per_week": per_week}


def compute_metrics(inst: Instance, assign: dict) -> dict:
    E, D, S = inst.employee_ids, inst.dates, inst.shift_ids
    n = {(d, s): sum(1 for e in E if assign[e, d] == s) for d in D for s in S}
    Dv = sum(max(0, inst.target_staff.get(k, 0) - n[k]) for k in n)
    Ov = sum(max(0, n[k] - inst.target_staff.get(k, 0)) for k in n)
    R = sum(max(0, inst.min_staff.get(k, 0) + inst.params.gamma - n[k]) for k in n
            if inst.min_staff.get(k, 0) > 0)
    P = sum(w for (e, d), w in inst.want_off.items() if assign[e, d] is not None)
    P += sum(w for (e, d, s), w in inst.want_shift.items() if assign[e, d] != s)
    fair = fairness(inst, assign)

    C = W = C_forced = None
    if inst.baseline is not None:
        C = W = C_forced = 0
        for e in E:
            for d in D:
                if assign[e, d] != inst.baseline.get((e, d)):
                    C += 1
                    W += inst.change_weight(e, d)
                    if inst.baseline.get((e, d)) is not None and (e, d) in inst.unavailable:
                        C_forced += 1
    return {
        "C": C, "W": W, "D": Dv, "P": P, "F": fair["F"], "O": Ov, "R": R,
        "detail": {
            "C_forced": C_forced,
            "C_voluntary": None if C is None else C - C_forced,
            "fairness": fair["per_week"],
            "staffing": {f"{d}|{s}": n[d, s] for d, s in n},
        },
    }

