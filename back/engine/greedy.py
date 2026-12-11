"""Greedy 비교 기준선 (P0 필수 비교 실험용).

날짜·교대 순서대로 자격 최소 → 최소 인원 → 목표 인원 순으로 칸을 채운다.
한 번 정한 배정을 되돌리지 않으므로 해가 있어도 실패할 수 있고, 최적을 보장하지 않는다.
동시간(휴게 포함) 인원 요구는 고려하지 않으며 독립 검사기가 최종 판정한다.
"""
from __future__ import annotations

import time

from .model import Instance, validate_instance, week_of
from .result import build_result, objective_order


def solve_greedy(inst: Instance, mode: str = "GENERATE", order: list[str] | None = None) -> dict:
    t0 = time.perf_counter()
    seq = objective_order(inst, mode, order)
    errs = validate_instance(inst)
    if errs:
        return build_result(inst, mode, "MODEL_INVALID", None, [], 0, "greedy", "1", seq,
                            {"input_errors": errs})

    E, D = inst.employee_ids, inst.dates
    work = {s.id: s.work_minutes for s in inst.shifts}
    quals = {e.id: set(e.qualifications) for e in inst.employees}
    assign: dict = {(e, d): None for e in E for d in D}
    locked: set = set()

    for cell, s in inst.fixed.items():
        assign[cell] = s
        locked.add(cell)
    for cell in inst.unavailable:
        locked.add(cell)

    # 수정 모드는 기준 근무표에서 출발 (가능한 칸만 유지)
    if inst.baseline is not None and mode in ("REPAIR", "LEAVE_CHECK"):
        for cell, s in inst.baseline.items():
            if cell not in locked and s is not None:
                assign[cell] = s

    used = {(e, w): inst.existing_minutes.get((e, w), 0) for e in E for w in inst.weeks}
    for (e, d), s in assign.items():
        if s is not None:
            used[e, week_of(d)] += work[s]

    def can_work(e, d, s):
        return ((e, d) not in locked and assign[e, d] is None
                and used[e, week_of(d)] + work[s] <= inst.weekly_limit(e))

    def priority(e, d, s):
        pref = inst.want_off.get((e, d), 0) - inst.want_shift.get((e, d, s), 0)
        keep = 0
        if inst.baseline is not None and "C" in seq:
            keep = 0 if inst.baseline.get((e, d)) == s else inst.change_weight(e, d)
        B = inst.fairness_B(e, week_of(d))
        ratio = used[e, week_of(d)] / B if B > 0 else float("inf")
        return (keep, pref, ratio, e) if seq and seq[0] == "C" else (pref, keep, ratio, e)

    def pick(d, s, need_qual=None):
        cands = [e for e in E if can_work(e, d, s) and (need_qual is None or need_qual in quals[e])]
        if not cands:
            return None
        e = min(cands, key=lambda e: priority(e, d, s))
        assign[e, d] = s
        used[e, week_of(d)] += work[s]
        return e

    failures = []
    for d in D:
        for s in inst.shift_ids:
            for (dd, ss, k), m in inst.qual_min.items():
                if (dd, ss) != (d, s):
                    continue
                while sum(1 for e in E if assign[e, d] == s and k in quals[e]) < m:
                    if pick(d, s, k) is None:
                        failures.append(f"{d} {s} 자격 {k} 부족")
                        break
            while sum(1 for e in E if assign[e, d] == s) < inst.min_staff.get((d, s), 0):
                if pick(d, s) is None:
                    failures.append(f"{d} {s} 최소 인원 부족")
                    break
            while sum(1 for e in E if assign[e, d] == s) < inst.target_staff.get((d, s), 0):
                if pick(d, s) is None:
                    break   # 목표 인원은 soft

    ms = int((time.perf_counter() - t0) * 1000)
    # 검사기를 통과해야만 FEASIBLE (최적 보장 없음)
    from .validator import check_assignment
    violations = check_assignment(inst, assign)
    status = "FEASIBLE" if not failures and not violations else "HEURISTIC_FAILED"
    return build_result(inst, mode, status, assign if status == "FEASIBLE" else None, [], ms,
                        "greedy", "1", seq,
                        {"failure_reasons": failures + violations} if status != "FEASIBLE" else None)
