"""GENERATE 모드 CP-SAT 솔버.

입력 스냅샷(dict, api/solve_request.json 규격)만으로 계산해 응답 dict(api/solve_response.json 규격)를 만든다.
DB 에는 접근하지 않는다. 모든 시간은 정수 분.

사전식 최적화: 목표 항을 우선순위대로 하나씩 최소화하고, 얻은 최적값을 상한 제약으로 고정한 뒤 다음 항으로 넘어간다.
"""
import time
from datetime import date, timedelta

from ortools.sat.python import cp_model

from engine.rules.constraints import add_hard_constraints
from engine.rules.diagnostics import check_fixed_conflicts, find_conflicts_by_assumptions, fixed_ref
from engine.rules.objectives import build_generate_objectives

DEFAULT_RULES = {"min_rest_minutes": 11 * 60, "max_consecutive_days": 6}
DEFAULT_TIME_LIMIT_SECONDS = 10

STATUS_NAMES = {
    cp_model.OPTIMAL: "OPTIMAL",
    cp_model.FEASIBLE: "FEASIBLE",
    cp_model.INFEASIBLE: "INFEASIBLE",
    cp_model.MODEL_INVALID: "UNKNOWN",
    cp_model.UNKNOWN: "UNKNOWN",
}


class SolveInputError(ValueError):
    """입력 스냅샷의 참조 오류(없는 직원·근무 코드, 기간 밖 날짜 등)."""


# ---------------------------------------------------------------- 입력 검증

def date_range(start, end):
    days = (end - start).days
    return [start + timedelta(days=i) for i in range(days + 1)]


def validate_request(request):
    errors = []
    start = date.fromisoformat(request["horizon"]["start_date"])
    end = date.fromisoformat(request["horizon"]["end_date"])
    if end < start:
        errors.append("horizon.end_date 가 start_date 보다 빠릅니다.")
    in_horizon = {d.isoformat() for d in date_range(start, end)} if end >= start else set()

    shift_codes = set()
    for s in request["shifts"]:
        if s["code"] in shift_codes:
            errors.append(f"중복 근무 코드: {s['code']}")
        shift_codes.add(s["code"])
        if s["end_minute"] <= s["start_minute"]:
            errors.append(f"근무 {s['code']}: end_minute 은 start_minute 보다 커야 합니다.")
        if s["end_minute"] - s["start_minute"] <= s["break_minutes"]:
            errors.append(f"근무 {s['code']}: 휴게시간이 근무시간 이상입니다.")

    emp_ids = set()
    for e in request["employees"]:
        if e["emp_id"] in emp_ids:
            errors.append(f"중복 직원: {e['emp_id']}")
        emp_ids.add(e["emp_id"])

    for i, dm in enumerate(request.get("demands", [])):
        if dm["shift_code"] not in shift_codes:
            errors.append(f"demands[{i}]: 없는 근무 코드 {dm['shift_code']}")
        if dm["date"] not in in_horizon:
            errors.append(f"demands[{i}]: 기간 밖 날짜 {dm['date']}")

    for i, av in enumerate(request.get("availability", [])):
        if av["emp_id"] not in emp_ids:
            errors.append(f"availability[{i}]: 없는 직원 {av['emp_id']}")
        if av["date"] not in in_horizon:
            errors.append(f"availability[{i}]: 기간 밖 날짜 {av['date']}")
        for code in av.get("preferred_shift_codes", []):
            if code not in shift_codes:
                errors.append(f"availability[{i}]: 없는 선호 근무 코드 {code}")

    for i, fx in enumerate(request.get("fixed_assignments", [])):
        if fx["emp_id"] not in emp_ids:
            errors.append(f"fixed_assignments[{i}]: 없는 직원 {fx['emp_id']}")
        if fx["shift_code"] not in shift_codes:
            errors.append(f"fixed_assignments[{i}]: 없는 근무 코드 {fx['shift_code']}")
        if fx["date"] not in in_horizon:
            errors.append(f"fixed_assignments[{i}]: 기간 밖 날짜 {fx['date']}")

    if errors:
        raise SolveInputError(errors)


# ---------------------------------------------------------------- 인덱스 구성

def shift_fits_windows(shift, windows):
    for w in windows:
        if w["start_minute"] <= shift["start_minute"] and shift["end_minute"] <= w["end_minute"]:
            return True
    return False


def append_to(mapping, key, value):
    mapping.setdefault(key, []).append(value)


def build_index(model, request):
    start = date.fromisoformat(request["horizon"]["start_date"])
    end = date.fromisoformat(request["horizon"]["end_date"])
    dates = date_range(start, end)
    date_pos = {d.isoformat(): i for i, d in enumerate(dates)}
    employees = request["employees"]
    emp_pos = {e["emp_id"]: i for i, e in enumerate(employees)}
    shifts = {s["code"]: s for s in request["shifts"]}
    worked = {c: s["end_minute"] - s["start_minute"] - s["break_minutes"] for c, s in shifts.items()}

    avail_by_emp_day = {}
    for av in request.get("availability", []):
        avail_by_emp_day[(emp_pos[av["emp_id"]], date_pos[av["date"]])] = av

    fixed_keys = [
        (emp_pos[f["emp_id"]], date_pos[f["date"]], f["shift_code"])
        for f in request.get("fixed_assignments", [])
    ]
    locked_keys = {
        (emp_pos[f["emp_id"]], date_pos[f["date"]], f["shift_code"])
        for f in request.get("fixed_assignments", []) if f.get("is_locked")
    }

    # 가용 시간대 안에 완전히 들어가는 근무만 후보 변수로 만든다 (+ 고정 배정은 항상 포함)
    candidate_keys = set(fixed_keys)
    non_preferred_keys = []
    for (e, d), av in avail_by_emp_day.items():
        preferred = set(av.get("preferred_shift_codes", []))
        for code, shift in shifts.items():
            if shift_fits_windows(shift, av.get("windows", [])):
                candidate_keys.add((e, d, code))
                if preferred and code not in preferred:
                    non_preferred_keys.append((e, d, code))

    demand_by_slot = {(date_pos[dm["date"]], dm["shift_code"]): dm for dm in request.get("demands", [])}

    x = {}
    keys_by_emp_day, keys_by_emp_week, keys_by_slot, keys_by_emp = {}, {}, {}, {}
    no_demand_keys = []
    for key in sorted(candidate_keys):
        e, d, code = key
        x[key] = model.NewBoolVar(f"x_{e}_{d}_{code}")
        week = (dates[d] - timedelta(days=dates[d].weekday())).isoformat()
        append_to(keys_by_emp_day, (e, d), key)
        append_to(keys_by_emp_week, (e, week), key)
        append_to(keys_by_slot, (d, code), key)
        append_to(keys_by_emp, e, key)
        if (d, code) not in demand_by_slot:
            no_demand_keys.append(key)

    rules = dict(DEFAULT_RULES)
    rules.update({k: v for k, v in (request.get("rules") or {}).items() if k in DEFAULT_RULES and v is not None})

    return {
        "dates": dates,
        "employees": employees,
        "shifts": shifts,
        "worked": worked,
        "rules": rules,
        "x": x,
        "fixed_keys": fixed_keys,
        "locked_keys": locked_keys,
        "keys_by_emp_day": keys_by_emp_day,
        "keys_by_emp_week": keys_by_emp_week,
        "keys_by_slot": keys_by_slot,
        "keys_by_emp": keys_by_emp,
        "demand_by_slot": demand_by_slot,
        "non_preferred_keys": non_preferred_keys,
        "no_demand_keys": no_demand_keys,
        "max_possible_minutes": len(dates) * max(worked.values(), default=0),
    }


# ---------------------------------------------------------------- 사전식 최적화

def add_solution_hints(model, solver, idx):
    model.ClearHints()
    for var in idx["x"].values():
        model.AddHint(var, solver.Value(var))


def solve_lexicographic(model, idx, stages, time_limit_seconds):
    """stages: [(name, expr)] -> (status 이름, 마지막으로 해를 낸 solver 또는 None)"""
    per_stage = max(time_limit_seconds / len(stages), 0.5)
    overall = "OPTIMAL"
    best_solver = None
    for name, expr in stages:
        model.Minimize(expr)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = per_stage
        solver.parameters.num_search_workers = 8
        status = solver.Solve(model)

        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if best_solver is None:
                return STATUS_NAMES[status], None
            # 앞 단계 해는 유효하므로 그것을 유지하고 최적성 보장만 내려놓는다
            return "FEASIBLE", best_solver

        if status == cp_model.FEASIBLE:
            overall = "FEASIBLE"
        best_solver = solver
        if not isinstance(expr, int):  # 변수가 하나도 없는 항(상수 0)은 고정할 필요 없음
            model.Add(expr <= int(round(solver.ObjectiveValue())))
        add_solution_hints(model, solver, idx)
    return overall, best_solver


# ---------------------------------------------------------------- 응답 구성

def is_demo_only(request):
    law = request.get("law_version") or {}
    rules = request.get("rules") or {}
    return (not law.get("confirmed", False)) or (not rules.get("approved", False))


def diagnose_infeasibility(request, idx, time_limit_seconds):
    """INFEASIBLE 원인 목록. 규칙 검사로 못 찾으면 CP-SAT assumption 으로 충돌 집합을 찾는다."""
    conflicts = check_fixed_conflicts(idx)
    if conflicts:
        return conflicts
    model = cp_model.CpModel()
    probe_idx = build_index(model, request)
    add_hard_constraints(model, probe_idx, include_fixed=False)
    return find_conflicts_by_assumptions(model, probe_idx, time_limit_seconds)


def build_release_term(model, idx):
    """해제(=배정하지 않음)되는 비잠금 확정 배정 수. 잠금(is_locked) 배정은 하드 고정."""
    for key in idx["locked_keys"]:
        model.Add(idx["x"][key] == 1)
    releasable = sorted(set(idx["fixed_keys"]) - idx["locked_keys"])
    return sum(1 - idx["x"][k] for k in releasable)


def suggest_releases(request, time_limit_seconds):
    """확정 배정을 최소 건수만 해제해 해를 만드는 제안. 우선순위: R(해제 수) -> D -> P -> F -> O.
    법정 하드 제약은 그대로 유지한다. 잠금 배정끼리 충돌하면 제안 불가(None)."""
    model = cp_model.CpModel()
    idx = build_index(model, request)
    add_hard_constraints(model, idx, include_fixed=False)
    stages = [("R", build_release_term(model, idx))] + build_generate_objectives(model, idx)
    status, solver = solve_lexicographic(model, idx, stages, time_limit_seconds)
    if solver is None:
        return None

    plan = build_response(request, idx, status, solver, 0)
    released = [
        fixed_ref(idx, k) for k in sorted(set(idx["fixed_keys"]) - idx["locked_keys"])
        if not solver.Value(idx["x"][k])
    ]
    return {
        "status": status,
        "released_assignments": released,
        "objective": plan["objective"],
        "assignments": plan["assignments"],
        "shortages": plan["shortages"],
    }


def build_response(request, idx, status, solver, elapsed_ms, conflicts=None, suggestion=None):
    response = {
        "mode": "GENERATE",
        "status": status,
        "demo_only": is_demo_only(request),
        "objective": None,
        "assignments": [],
        "shortages": [],
        "employee_summary": [],
        "conflicts": conflicts or [],
        "suggestion": suggestion,
        "solve_time_ms": elapsed_ms,
    }
    if solver is None:
        return response

    fixed = set(idx["fixed_keys"])
    decorated = sorted(
        (k[1], k[2], idx["employees"][k[0]]["emp_id"], k) for k, var in idx["x"].items() if solver.Value(var)
    )
    chosen = [item[3] for item in decorated]

    count_by_slot, role_by_slot, minutes_by_emp, days_by_emp = {}, {}, {}, {}
    for e, d, code in chosen:
        emp = idx["employees"][e]
        response["assignments"].append({
            "date": idx["dates"][d].isoformat(),
            "emp_id": emp["emp_id"],
            "shift_code": code,
            "worked_minutes": idx["worked"][code],
            "is_fixed": (e, d, code) in fixed,
        })
        count_by_slot[(d, code)] = count_by_slot.get((d, code), 0) + 1
        append_to(role_by_slot, (d, code), emp["role"])
        minutes_by_emp[e] = minutes_by_emp.get(e, 0) + idx["worked"][code]
        days_by_emp[e] = days_by_emp.get(e, 0) + 1

    d_value, o_value = 0, 0
    for (d, code), demand in sorted(idx["demand_by_slot"].items()):
        assigned = count_by_slot.get((d, code), 0)
        role = demand.get("required_role") or ""
        role_missing = bool(role) and role not in role_by_slot.get((d, code), [])
        missing = max(0, demand["required_count"] - assigned)
        d_value += missing + int(role_missing)
        o_value += max(0, assigned - demand["required_count"])
        if missing or role_missing:
            response["shortages"].append({
                "date": idx["dates"][d].isoformat(),
                "shift_code": code,
                "required_count": demand["required_count"],
                "assigned_count": assigned,
                "missing_count": missing,
                "missing_role": role if role_missing else "",
            })
    for (d, code), cnt in count_by_slot.items():
        if (d, code) not in idx["demand_by_slot"]:
            o_value += cnt

    chosen_set = set(chosen)
    p_value = sum(1 for k in idx["non_preferred_keys"] if k in chosen_set)
    totals = [minutes_by_emp.get(e, 0) for e in range(len(idx["employees"]))]
    f_value = (max(totals) - min(totals)) if totals else 0
    response["objective"] = {"D": d_value, "P": p_value, "F": f_value, "O": o_value}

    for e, emp in enumerate(idx["employees"]):
        response["employee_summary"].append({
            "emp_id": emp["emp_id"],
            "worked_minutes": minutes_by_emp.get(e, 0),
            "assigned_days": days_by_emp.get(e, 0),
        })
    return response


# ---------------------------------------------------------------- 진입점

def solve_generate(request):
    started = time.perf_counter()
    validate_request(request)
    model = cp_model.CpModel()
    idx = build_index(model, request)
    add_hard_constraints(model, idx)
    stages = build_generate_objectives(model, idx)
    time_limit = request.get("time_limit_seconds") or DEFAULT_TIME_LIMIT_SECONDS
    status, solver = solve_lexicographic(model, idx, stages, time_limit)
    conflicts, suggestion = [], None
    if status == "INFEASIBLE":
        conflicts = diagnose_infeasibility(request, idx, time_limit)
        suggestion = suggest_releases(request, time_limit)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return build_response(request, idx, status, solver, elapsed_ms, conflicts, suggestion)
