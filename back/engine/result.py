"""모드별 사전식 목적 순서와 공통 결과 JSON(objective_version="v2")."""
from __future__ import annotations

from .model import Instance, confirmation_blockers
from .validator import OBJECTIVE_KEYS, check_assignment, compute_metrics

OBJECTIVE_VERSION = "v2"

MODE_ORDER = {
    "GENERATE": ["D", "P", "F", "O"],
    "LEAVE_CHECK": ["D", "C", "W", "P", "F", "O"],
    "REPAIR": ["C", "W", "D", "P", "F", "O"],
    "GENERATE_ROBUST": ["D", "P", "F", "R", "O"],   # P1 선택 실험
}

# 해가 반환될 수 있는 상태
SOLUTION_STATUSES = {"OPTIMAL", "FEASIBLE", "UNKNOWN_WITH_FALLBACK"}


def objective_order(inst: Instance, mode: str, order: list[str] | None = None) -> list[str]:
    if mode not in MODE_ORDER:
        raise ValueError(f"알 수 없는 mode: {mode}")
    seq = list(order) if order is not None else list(MODE_ORDER[mode])
    if inst.baseline is None:              # 기준 근무표 없으면 C,W 미적용
        seq = [k for k in seq if k not in ("C", "W")]
    return seq


def build_result(
    inst: Instance,
    mode: str,
    status: str,
    assign: dict | None,
    stages: list[dict],
    runtime_ms: int,
    solver: str,
    solver_version: str,
    order: list[str],
    extra: dict | None = None,
) -> dict:
    violations: list[str] = []
    metrics = None
    if assign is not None:
        violations = check_assignment(inst, assign)
        if not violations:
            metrics = compute_metrics(inst, assign)

    # 목적값: 실행된 단계 값만 채우고 미실행은 null
    objective_values = {k: None for k in OBJECTIVE_KEYS}
    for st in stages:
        if st["value"] is not None:
            objective_values[st["name"]] = st["value"]
            # 솔버가 보고한 단계 값과 독립 재계산 값이 다르면 검증 실패
            if metrics is not None and metrics[st["name"]] != st["value"]:
                violations.append(f"OBJECTIVE_MISMATCH {st['name']} solver={st['value']} check={metrics[st['name']]}")
    if not stages and metrics is not None:      # 휴리스틱/완전탐색: 순서에 든 지표를 계산값으로
        for k in order:
            objective_values[k] = metrics[k]

    validation_passed = status in SOLUTION_STATUSES and assign is not None and not violations
    blockers = confirmation_blockers(inst)
    if status == "UNKNOWN_WITH_FALLBACK":
        blockers = blockers + ["SEARCH_INCOMPLETE: 시간 초과로 이전 단계 해를 반환"]

    res = {
        "objective_version": OBJECTIVE_VERSION,
        "mode": mode,
        "status": status,
        "optimality_guaranteed": status == "OPTIMAL",
        "objective_order": order,
        "objective_values": objective_values,
        "stages": stages,
        "runtime_ms": runtime_ms,
        "validation_passed": validation_passed,
        "violations": violations,
        "confirmable": validation_passed and not blockers,
        "confirmation_blockers": blockers,
        "input_revision": inst.revision(),
        "run_parameters": {
            "solver": solver,
            "solver_version": solver_version,
            "seed": inst.params.seed,
            "time_limit_ms": inst.params.time_limit_ms,
            "gamma": inst.params.gamma,
        },
        # 불가능/검증 실패 결과는 배정 없음
        "assignments": None if not validation_passed else [
            {"employee": e, "date": d, "shift": assign[e, d]}
            for e in inst.employee_ids for d in inst.dates if assign[e, d] is not None
        ],
        "solution_metrics": metrics,
    }
    if extra:
        res.update(extra)
    return res


def assignment_from_result(res: dict, inst: Instance) -> dict | None:
    if res.get("assignments") is None:
        return None
    a = {(e, d): None for e in inst.employee_ids for d in inst.dates}
    for r in res["assignments"]:
        a[r["employee"], r["date"]] = r["shift"]
    return a
