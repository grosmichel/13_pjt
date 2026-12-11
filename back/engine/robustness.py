"""강건성 (P1 단일 결근 시험) · 확률적 위험 (P2 이항 모형)."""
from __future__ import annotations

import copy
import math

from .model import Instance
from .result import assignment_from_result


def single_absence_test(inst: Instance, result: dict, time_limit_ms: int = 2000,
                        max_scenarios: int = 40) -> dict:
    """배정된 각 (직원, 날짜)를 결근 처리하고 나머지 필수조건으로 재계산.

    기준 근무표 = 현재 해, REPAIR 모드. 확정 휴가·시간 제한·고정은 유지한다.
    OPTIMAL/FEASIBLE 성공, INFEASIBLE 실패, 그 외 미결로 별도 집계.
    """
    from .cpsat_engine import solve
    a = assignment_from_result(result, inst)
    if a is None:
        return {"status": "NO_BASE_SOLUTION"}
    cells = [(e, d) for (e, d), s in sorted(a.items()) if s is not None and (e, d) not in inst.fixed]
    truncated = len(cells) > max_scenarios
    cells = cells[:max_scenarios]
    counts = {"success": 0, "failure": 0, "unresolved": 0}
    scenarios = []
    for e, d in cells:
        sc = copy.deepcopy(inst)
        sc.baseline = dict(a)
        sc.unavailable = set(sc.unavailable) | {(e, d)}
        sc.params.time_limit_ms = time_limit_ms
        r = solve(sc, "REPAIR", with_diagnosis=False)
        if r["status"] in ("OPTIMAL", "FEASIBLE") and r["validation_passed"]:
            key, c = "success", r["solution_metrics"]["C"]
        elif r["status"] == "INFEASIBLE":
            key, c = "failure", None
        else:
            key, c = "unresolved", None
        counts[key] += 1
        scenarios.append({"employee": e, "date": d, "status": r["status"], "outcome": key, "changes": c})
    n = len(cells)
    return {
        "total": n, **counts,
        "success_rate": round(counts["success"] / n, 4) if n else None,
        "truncated": truncated,
        "scenarios": scenarios,
        "note": "단일 결근 재배정 성공률. 미결(UNKNOWN 등)은 성공·실패와 분리 집계",
    }


def binomial_risk(n: int, m: int, p: float) -> dict:
    """N~Binomial(n,1−p): 위험 P(N<m), 기대 부족 E[(m−N)+]. p는 가정값 (개인 추정 금지)."""
    q = 1 - p
    pmf = [math.comb(n, j) * q ** j * p ** (n - j) for j in range(n + 1)]
    return {
        "n": n, "m": m, "p": p,
        "risk": sum(pmf[j] for j in range(min(m, n + 1))),
        "expected_shortage": sum(max(0, m - j) * pmf[j] for j in range(n + 1)),
    }


def staffing_risk(inst: Instance, result: dict, p: float = 0.05) -> list[dict]:
    a = assignment_from_result(result, inst)
    if a is None:
        return []
    out = []
    for d in inst.dates:
        for s in inst.shift_ids:
            m = inst.min_staff.get((d, s), 0)
            if m <= 0:
                continue
            n = sum(1 for e in inst.employee_ids if a[e, d] == s)
            out.append({"date": d, "shift": s, **binomial_risk(n, m, p)})
    return out
