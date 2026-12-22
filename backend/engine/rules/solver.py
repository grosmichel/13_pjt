"""GENERATE 모드 CP-SAT 솔버.

입력 스냅샷(dict, api/solve_request.json 규격)만으로 계산해 응답 dict(api/solve_response.json 규격)를 만든다.
DB 에는 접근하지 않는다. 모든 시간은 정수 분.

사전식 최적화: 목표 항을 우선순위대로 하나씩 최소화하고, 얻은 최적값을 상한 제약으로 고정한 뒤 다음 항으로 넘어간다.
"""
import copy
import time
from datetime import date, timedelta

from ortools.sat.python import cp_model

from engine.rules.catalog import ENGINE_DEFAULTS
from engine.rules.constraints import add_hard_constraints
from engine.rules.diagnostics import (
    check_fixed_conflicts,
    check_shift_breaks,
    fixed_ref,
    required_break,
)
from engine.rules.objectives import build_generate_objectives, target_of

# 기본값은 rules/catalog.py 에서만 정의한다 (Django 독립 검증도 같은 값을 쓴다).
DEFAULT_RULES = ENGINE_DEFAULTS
DEFAULT_TIME_LIMIT_SECONDS = 60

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
        if s["end_minute"] - s["start_minute"] > 24 * 60:
            errors.append(f"근무 {s['code']}: 근무 길이는 24시간을 넘을 수 없습니다.")
        if s["end_minute"] - s["start_minute"] <= s["break_minutes"]:
            errors.append(f"근무 {s['code']}: 휴게시간이 근무시간 이상입니다.")
        bs = s.get("break_start_minute")
        if bs is not None and not (s["start_minute"] <= bs and bs + s["break_minutes"] <= s["end_minute"]):
            errors.append(f"근무 {s['code']}: 휴게가 근무 시간 밖에 있습니다.")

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
        if dm.get("target_count") is not None and dm["target_count"] < dm["required_count"]:
            errors.append(f"demands[{i}]: 권장 인원은 최소 인원 이상이어야 합니다.")

    for i, av in enumerate(request.get("availability", [])):
        if av["emp_id"] not in emp_ids:
            errors.append(f"availability[{i}]: 없는 직원 {av['emp_id']}")
        if av["date"] not in in_horizon:
            errors.append(f"availability[{i}]: 기간 밖 날짜 {av['date']}")
        for code in av.get("preferred_shift_codes", []) + av.get("avoided_shift_codes", []):
            if code not in shift_codes:
                errors.append(f"availability[{i}]: 없는 선호·회피 근무 코드 {code}")
        for code in av.get("blocked_shift_codes", []):
            if code not in shift_codes:
                errors.append(f"availability[{i}]: 없는 배정 금지 근무 코드 {code}")

    for i, lv in enumerate(request.get("adjustable_leave", [])):
        if lv["emp_id"] not in emp_ids:
            errors.append(f"adjustable_leave[{i}]: 없는 직원 {lv['emp_id']}")
        if lv["date"] not in in_horizon:
            errors.append(f"adjustable_leave[{i}]: 기간 밖 날짜 {lv['date']}")
        for code in lv.get("blocked_shift_codes", []):
            if code not in shift_codes:
                errors.append(f"adjustable_leave[{i}]: 없는 배정 금지 근무 코드 {code}")

    for i, ref in enumerate(request.get("baseline", [])):
        if ref["emp_id"] not in emp_ids:
            errors.append(f"baseline[{i}]: 없는 직원 {ref['emp_id']}")
        if ref["shift_code"] not in shift_codes:
            errors.append(f"baseline[{i}]: 없는 근무 코드 {ref['shift_code']}")
        if ref["date"] not in in_horizon:
            errors.append(f"baseline[{i}]: 기간 밖 날짜 {ref['date']}")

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

def fits(start, end, windows):
    return any(w["start_minute"] <= start and end <= w["end_minute"] for w in windows)


def shift_fits_windows(shift, windows, next_windows=None):
    """next_windows: 다음 날 windows. None 이면 다음 날이 기간 밖이라 당일 부분만 본다."""
    day = 24 * 60
    if not fits(shift["start_minute"], min(shift["end_minute"], day), windows):
        return False
    if shift["end_minute"] <= day or next_windows is None:
        return True
    return fits(0, shift["end_minute"] - day, next_windows)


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

    baseline_keys = {
        (emp_pos[b["emp_id"]], date_pos[b["date"]], b["shift_code"])
        for b in request.get("baseline", [])
    }

    # 가용 시간대 안에 완전히 들어가는 근무만 후보 변수로 만든다 (+ 고정 배정은 항상 포함)
    available_keys = set()
    non_preferred_keys = []
    for (e, d), av in avail_by_emp_day.items():
        preferred = set(av.get("preferred_shift_codes", []))
        avoided = set(av.get("avoided_shift_codes", []))
        wants_off = av.get("prefer_off", False)
        blocked = set(av.get("blocked_shift_codes", []))
        for code, shift in shifts.items():
            if code in blocked:
                continue
            if d + 1 < len(dates):
                next_av = avail_by_emp_day.get((e, d + 1))
                next_windows = next_av.get("windows", []) if next_av else []
            else:
                next_windows = None
            if shift_fits_windows(shift, av.get("windows", []), next_windows):
                available_keys.add((e, d, code))
                if (preferred and code not in preferred) or code in avoided or wants_off:
                    non_preferred_keys.append((e, d, code))
    candidate_keys = available_keys | set(fixed_keys)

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
    coverage = coverage_groups(shifts, dates, demand_by_slot, keys_by_slot, rules.get("break_coverage_min"))

    return {
        "dates": dates,
        "employees": employees,
        "shifts": shifts,
        "worked": worked,
        "rules": rules,
        "x": x,
        "fixed_keys": fixed_keys,
        "locked_keys": locked_keys,
        "baseline_keys": baseline_keys,
        "unavailable_fixed_keys": sorted(set(fixed_keys) - available_keys),
        "keys_by_emp_day": keys_by_emp_day,
        "keys_by_emp_week": keys_by_emp_week,
        "keys_by_slot": keys_by_slot,
        "keys_by_emp": keys_by_emp,
        "demand_by_slot": demand_by_slot,
        "week_of_day": [(day - timedelta(days=day.weekday())).isoformat() for day in dates],
        "non_preferred_keys": non_preferred_keys,
        "no_demand_keys": no_demand_keys,
        "max_possible_minutes": len(dates) * max(worked.values(), default=0),
        "coverage": coverage,
    }


def working_intervals(shift):
    """근무 시간 중 휴게를 뺀 구간들."""
    bs = shift.get("break_start_minute")
    if bs is None or not shift["break_minutes"]:
        return [(shift["start_minute"], shift["end_minute"])]
    return [(shift["start_minute"], bs), (bs + shift["break_minutes"], shift["end_minute"])]


def coverage_groups(shifts, dates, demand_by_slot, keys_by_slot, minimum):
    """휴게 중 근무군 인원 조건. 반환: [{d, family, codes, required, segments: [[(e,d,code) key...] ...]}]
    수요가 있는 근무군 근무만 세고, 근무군 근무 시간을 출퇴근·휴게 경계로 나눈 구간마다 재실 인원을 센다."""
    if not minimum:
        return []
    groups = []
    for d in range(len(dates)):
        by_family = {}
        for code, shift in shifts.items():
            if shift.get("family") and (d, code) in demand_by_slot:
                by_family.setdefault(shift["family"], []).append(code)
        for family, codes in sorted(by_family.items()):
            bounds = sorted({p for c in codes for iv in working_intervals(shifts[c]) for p in iv})
            segments = []
            for a, b in zip(bounds, bounds[1:]):
                present = [c for c in codes if any(x <= a and b <= y for x, y in working_intervals(shifts[c]))]
                segments.append([k for c in present for k in keys_by_slot.get((d, c), [])])
            groups.append({"d": d, "family": family, "codes": sorted(codes), "required": minimum, "segments": segments})
    return groups


# ---------------------------------------------------------------- 사전식 최적화

def add_solution_hints(model, solver, idx):
    model.ClearHints()
    for var in idx["x"].values():
        model.AddHint(var, solver.Value(var))


def solve_lexicographic(model, idx, stages, time_limit_seconds):
    """stages: [(name, expr)] -> (status 이름, 마지막으로 해를 낸 solver 또는 None)
    시간 배분: 남은 시간을 남은 단계 수로 나눈다. 일찍 최적이 증명된 단계의 남는 시간은 뒤 단계가 쓴다."""
    deadline = time.perf_counter() + time_limit_seconds
    overall = "OPTIMAL"
    best_solver = None
    for position, (name, expr) in enumerate(stages):
        model.Minimize(expr)
        solver = cp_model.CpSolver()
        remaining = deadline - time.perf_counter()
        solver.parameters.max_time_in_seconds = max(remaining / (len(stages) - position), 0.5)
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

def build_release_term(model, idx):
    """해제(=배정하지 않음)되는 비잠금 확정 배정 수. 잠금(is_locked) 배정은 하드 고정."""
    for key in idx["locked_keys"]:
        model.Add(idx["x"][key] == 1)
    releasable = sorted(set(idx["fixed_keys"]) - idx["locked_keys"])
    return sum(1 - idx["x"][k] for k in releasable)


def build_unavailable_kept_term(idx):
    """유지되는 확정 배정 중 직원의 근무 가능 시간대를 벗어난 건수 (해제 대상 동점 시 이쪽을 먼저 푼다)."""
    return sum(idx["x"][k] for k in idx["unavailable_fixed_keys"])


def suggest_releases(request, time_limit_seconds):
    """확정 배정을 최소 건수만 해제해 해를 만드는 제안. 우선순위: R(해제 수) -> D -> A(가능 시간대 밖 유지 수) -> P -> F -> O.
    법정 하드 제약은 그대로 유지한다. 잠금 배정끼리 충돌하면 제안 불가(None)."""
    model = cp_model.CpModel()
    idx = build_index(model, request)
    add_hard_constraints(model, idx, include_fixed=False)
    objectives = build_generate_objectives(model, idx)
    stages = [("R", build_release_term(model, idx)), objectives[0], ("A", build_unavailable_kept_term(idx))] + objectives[1:]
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
        "shift_adjustments": [],
        "extra_assignments": [],
        "objective": plan["objective"],
        "assignments": plan["assignments"],
        "shortages": plan["shortages"],
        "employee_summary": plan["employee_summary"],
    }


def adjust_shift_breaks(shifts, tiers):
    """근무 시작·종료 시각은 그대로 두고, 원래 실근로에 해당하는 법정 휴게로 늘린다 (실근로가 줄어든다).
    휴게를 1분씩만 늘려 실근로를 기준선 아래로 내리는 식의 '기준 회피' 보정은 하지 않는다.
    -> (전체 근무 유형, 바뀐 근무 유형만)"""
    adjusted, changed = [], []
    for s in shifts:
        span = s["end_minute"] - s["start_minute"]
        brk = max(s["break_minutes"], required_break(span - s["break_minutes"], tiers))
        while brk < span and brk < required_break(span - brk, tiers):  # 안전장치 (기준이 단조가 아닐 때)
            brk += 1
        new = dict(s, break_minutes=brk)
        adjusted.append(new)
        if brk != s["break_minutes"]:
            changed.append(new)
    return adjusted, changed


def suggest_shift_adjustments(request, tiers, time_limit_seconds):
    """휴게를 고친 근무 유형으로 다시 계산한 최선 근무표 (부족이 남으면 휴가 조정 요청 포함). 해가 없으면 None."""
    adjusted, changed = adjust_shift_breaks(request["shifts"], tiers)
    adjusted_request = dict(request, shifts=adjusted)
    plan = best_plan(adjusted_request, time_limit_seconds, solve_core(adjusted_request, time_limit_seconds))
    if plan is not None:
        plan["shift_adjustments"] = changed
    return plan


def add_leave_availability(request):
    """조정 가능한 휴가일(adjustable_leave)을 휴가가 없을 때의 근무 가능 시간으로 되돌린 사본."""
    probe = copy.deepcopy(request)
    by_pair = {(a["emp_id"], a["date"]): a for a in probe.setdefault("availability", [])}
    for leave in request.get("adjustable_leave", []):
        pair = (leave["emp_id"], leave["date"])
        if pair in by_pair:
            by_pair[pair]["windows"] = leave["windows"]
        else:
            by_pair[pair] = {"emp_id": pair[0], "date": pair[1], "windows": leave["windows"],
                             "preferred_shift_codes": [], "avoided_shift_codes": [], "prefer_off": False,
                             "blocked_shift_codes": leave.get("blocked_shift_codes", [])}
            probe["availability"].append(by_pair[pair])
    return probe


def suggest_extra_staffing(request, time_limit_seconds, base_response):
    """부족(D>0)을 메우기 위한 최소 휴가 조정 요청. 법정·정책 하드 제약은 그대로 유지한다.
    후보는 adjustable_leave 의 휴가일 근무뿐이다 (근무 불가 제출·패턴 밖 시간은 바꾸지 않는다).
    우선순위: D(부족) -> R(휴가 조정 요청 수) -> P -> F -> O
    탐색 축소: 후보는 본 계산에서 부족이 난 (날짜, 근무) 슬롯으로만 두고, 본 계산 해를 시작점(hint)으로 쓴다."""
    if not request.get("adjustable_leave"):
        return None
    probe = add_leave_availability(request)
    normal_keys = set(build_index(cp_model.CpModel(), request)["x"])
    model = cp_model.CpModel()
    idx = build_index(model, probe)
    add_hard_constraints(model, idx)

    short_slots = {(s["date"], code) for s in base_response["shortages"] for code in s["shift_code"].split("+")}
    base_keys = {(a["emp_id"], a["date"], a["shift_code"]) for a in base_response["assignments"]}
    extra_keys = []
    for k, var in idx["x"].items():
        emp_id, day, code = idx["employees"][k[0]]["emp_id"], idx["dates"][k[1]].isoformat(), k[2]
        if k not in normal_keys:
            if (day, code) in short_slots:
                extra_keys.append(k)
            else:
                model.Add(var == 0)
        model.AddHint(var, int((emp_id, day, code) in base_keys))

    objectives = build_generate_objectives(model, idx)
    stages = [objectives[0], ("R", sum(idx["x"][k] for k in extra_keys))] + objectives[1:]
    status, solver = solve_lexicographic(model, idx, stages, time_limit_seconds)
    if solver is None:
        return None
    plan = build_response(probe, idx, status, solver, 0)
    return {
        "status": status,
        "extra_assignments": [fixed_ref(idx, k) for k in sorted(extra_keys) if solver.Value(idx["x"][k])],
        "objective": plan["objective"],
        "assignments": plan["assignments"],
        "shortages": plan["shortages"],
        "employee_summary": plan["employee_summary"],
    }


def best_plan(request, time_limit_seconds, base_response):
    """하드 제약을 지키는 최선 근무표. 부족이 남으면 휴가 조정 요청을 최소로 더한 안. 해가 없으면 None."""
    if base_response["objective"] is None:
        return None
    plan = {
        "status": base_response["status"],
        "released_assignments": [],
        "shift_adjustments": [],
        "extra_assignments": [],
        "objective": base_response["objective"],
        "assignments": base_response["assignments"],
        "shortages": base_response["shortages"],
        "employee_summary": base_response["employee_summary"],
    }
    if base_response["objective"]["D"] > 0:
        staffing = suggest_extra_staffing(request, time_limit_seconds, base_response)
        if staffing is not None:
            plan.update(staffing)
    return plan


def demand_conflicts(shortages):
    """부족 슬롯마다 DEMAND_SHORTAGE 원인 1건."""
    conflicts = []
    for s in shortages:
        parts = []
        if s["kind"] == "break_coverage":
            parts.append(f"휴게 중에도 근무군 {s['required_count']}명 재실이 필요하지만 {s['assigned_count']}명만 가능"
                         f"({s['missing_count']}명 부족)")
        elif s["missing_count"]:
            parts.append(f"필요 {s['required_count']}명 중 {s['assigned_count']}명만 배정 가능({s['missing_count']}명 부족)")
        if s["missing_role"]:
            parts.append(f"필수 자격 {s['missing_role']} 보유자 배정 불가")
        conflicts.append({
            "constraint": "DEMAND_SHORTAGE",
            "emp_id": "",
            "fixed_assignments": [],
            "actual_value": s["assigned_count"],
            "limit_value": s["required_count"],
            "message": f"{s['date']} {s['shift_code']} 근무: {', '.join(parts)}.",
            "shift_code": s["shift_code"],
            "date": s["date"],
        })
    return conflicts


def shortage_infeasible(request, base_response, time_limit_seconds):
    """하드 제약(법령·정책)을 지키면 수요를 다 채울 수 없음 -> INFEASIBLE + 원인 + 최선 해결책."""
    response = build_response(request, None, "INFEASIBLE", None, 0, demand_conflicts(base_response["shortages"]),
                              best_plan(request, time_limit_seconds, base_response))
    response["shortages"] = base_response["shortages"]
    return response


def build_response(request, idx, status, solver, elapsed_ms, conflicts=None, suggestion=None):
    response = {
        "mode": request.get("mode", "GENERATE"),
        "status": status,
        "objective": None,
        "assignments": [],
        "shortages": [],
        "employee_summary": [],
        "conflicts": conflicts or [],
        "suggestion": suggestion,
        "warnings": [],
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

    d_value, t_value, o_value = 0, 0, 0
    for (d, code), demand in sorted(idx["demand_by_slot"].items()):
        assigned = count_by_slot.get((d, code), 0)
        role = demand.get("required_role") or ""
        role_missing = bool(role) and role not in role_by_slot.get((d, code), [])
        missing = max(0, demand["required_count"] - assigned)
        target = target_of(demand)
        d_value += missing + int(role_missing)
        if target > demand["required_count"]:
            t_value += max(0, target - assigned)
        o_value += max(0, assigned - target)
        if missing or role_missing:
            response["shortages"].append({
                "date": idx["dates"][d].isoformat(),
                "shift_code": code,
                "required_count": demand["required_count"],
                "assigned_count": assigned,
                "missing_count": missing,
                "missing_role": role if role_missing else "",
                "kind": "demand",
            })
    for (d, code), cnt in count_by_slot.items():
        if (d, code) not in idx["demand_by_slot"]:
            o_value += cnt

    chosen_keys = set(chosen)
    for g in idx["coverage"]:
        present = min((sum(1 for k in keys if k in chosen_keys) for keys in g["segments"]), default=g["required"])
        if present < g["required"]:
            d_value += g["required"] - present
            response["shortages"].append({
                "date": idx["dates"][g["d"]].isoformat(),
                "shift_code": "+".join(g["codes"]),
                "required_count": g["required"],
                "assigned_count": present,
                "missing_count": g["required"] - present,
                "missing_role": "",
                "kind": "break_coverage",
            })

    chosen_set = set(chosen)
    p_value = sum(1 for k in idx["non_preferred_keys"] if k in chosen_set)
    totals = [minutes_by_emp.get(e, 0) for e in range(len(idx["employees"]))]
    f_value = (max(totals) - min(totals)) if totals else 0
    c_value = len(idx["baseline_keys"] - chosen_set) + len(chosen_set - idx["baseline_keys"])
    response["objective"] = {"D": d_value, "C": c_value, "T": t_value, "P": p_value, "F": f_value, "O": o_value}

    for e, emp in enumerate(idx["employees"]):
        response["employee_summary"].append({
            "emp_id": emp["emp_id"],
            "worked_minutes": minutes_by_emp.get(e, 0),
            "assigned_days": days_by_emp.get(e, 0),
        })
    return response


# ---------------------------------------------------------------- 진입점

def solve_core(request, time_limit):
    """한 번 계산. 부족이 있어도 최선 근무표(OPTIMAL/FEASIBLE + shortages)를 그대로 돌려준다 (내부용)."""
    model = cp_model.CpModel()
    idx = build_index(model, request)
    add_hard_constraints(model, idx)
    stages = build_generate_objectives(model, idx)
    status, solver = solve_lexicographic(model, idx, stages, time_limit)
    conflicts, suggestion = [], None
    if status == "INFEASIBLE":
        conflicts = check_fixed_conflicts(idx)
        suggestion = suggest_releases(request, time_limit)
    return build_response(request, idx, status, solver, 0, conflicts, suggestion)


def solve_generate(request):
    """하드 제약(법령·정책)을 어기지 않고는 근무표를 완성할 수 없으면 INFEASIBLE + 원인(conflicts) + 최선 해결책(suggestion).
    1) 근무 유형이 법정 휴게 기준 위반 -> MIN_BREAK, 해결책: 휴게 보정 근무 유형과 그 근무표
    2) 확정 배정끼리 충돌 -> ONE_SHIFT_PER_DAY 등, 해결책: 최소 해제안
    3) 수요를 다 채울 수 없음 -> DEMAND_SHORTAGE, 해결책: 최소 휴가 조정 요청안"""
    started = time.perf_counter()
    validate_request(request)
    time_limit = request.get("time_limit_seconds") or DEFAULT_TIME_LIMIT_SECONDS
    tiers = (request.get("rules") or {}).get("break_tiers")
    break_conflicts = check_shift_breaks(request["shifts"], tiers)
    if break_conflicts:
        suggestion = suggest_shift_adjustments(request, tiers, time_limit)
        response = build_response(request, None, "INFEASIBLE", None, 0, break_conflicts, suggestion)
    else:
        response = solve_core(request, time_limit)
        if response["objective"] is not None and response["objective"]["D"] > 0:
            response = shortage_infeasible(request, response, time_limit)
    response["solve_time_ms"] = int((time.perf_counter() - started) * 1000)
    return response
