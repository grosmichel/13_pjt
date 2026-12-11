"""소규모 인스턴스 완전탐색 (정답 대조용).

동일 hard 조건(독립 검사기)과 동일 목적벡터로 사전식 최소를 찾는다.
"""
from __future__ import annotations

import itertools
import time

from .model import Instance, validate_instance
from .result import build_result, objective_order
from .validator import check_assignment, compute_metrics


def solve_exhaustive(inst: Instance, mode: str = "GENERATE", order: list[str] | None = None,
                     max_combinations: int = 2_000_000) -> dict:
    t0 = time.perf_counter()
    seq = objective_order(inst, mode, order)
    errs = validate_instance(inst)
    if errs:
        return build_result(inst, mode, "MODEL_INVALID", None, [], 0, "exhaustive", "1", seq,
                            {"input_errors": errs})

    cells = [(e, d) for e in inst.employee_ids for d in inst.dates]
    options = []
    total = 1
    for c in cells:
        if c in inst.fixed:
            opts = [inst.fixed[c]]
        elif c in inst.unavailable:
            opts = [None]
        else:
            opts = [None] + inst.shift_ids
        options.append(opts)
        total *= len(opts)
    if total > max_combinations:
        raise ValueError(f"조합 {total}개 > 한도 {max_combinations}: 완전탐색 대상이 아님")

    best_key, best = None, None
    for combo in itertools.product(*options):
        a = dict(zip(cells, combo))
        if check_assignment(inst, a):
            continue
        m = compute_metrics(inst, a)
        key = tuple(m[k] for k in seq)
        if best_key is None or key < best_key:
            best_key, best = key, a

    ms = int((time.perf_counter() - t0) * 1000)
    status = "OPTIMAL" if best is not None else "INFEASIBLE"
    stages = [{"name": k, "status": status, "value": v, "bound": v} for k, v in zip(seq, best_key or ())]
    if best is None:
        stages = [{"name": seq[0], "status": "INFEASIBLE", "value": None, "bound": None}] + [
            {"name": k, "status": "NOT_RUN", "value": None, "bound": None} for k in seq[1:]]
    return build_result(inst, mode, status, best, stages, ms, "exhaustive", "1", seq,
                        {"combinations": total})
