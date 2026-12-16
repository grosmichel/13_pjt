"""INFEASIBLE 원인 분석.

현재 하드 제약은 모두 상한(<=) 형태라, 비확정 배정을 전부 0 으로 두면 항상 만족된다.
따라서 INFEASIBLE 은 "확정 배정(fixed_assignments)끼리 하드 제약을 위반"할 때만 생기며,
아래 check_* 함수가 제약별로 확정 배정만 검사해 위반을 빠짐없이 찾는다.

향후 하한 제약(최소 근무시간 등)이 추가돼 위 성질이 깨지면 check_* 로는 원인이 안 잡힐 수 있다.
그때는 find_conflicts_by_assumptions() 가 CP-SAT assumption 으로 충돌하는 확정 배정 집합을 찾는다
(제약 이름은 알 수 없으므로 constraint="UNKNOWN").
"""
from datetime import timedelta

from ortools.sat.python import cp_model


def fixed_ref(idx, key):
    e, d, code = key
    return {"date": idx["dates"][d].isoformat(), "emp_id": idx["employees"][e]["emp_id"], "shift_code": code}


def make_conflict(constraint, emp_id, refs, actual, limit, message):
    return {
        "constraint": constraint,
        "emp_id": emp_id,
        "fixed_assignments": refs,
        "actual_value": actual,
        "limit_value": limit,
        "message": message,
    }


def group_fixed(idx, key_func_name):
    """확정 배정을 (e, d) 또는 (e, week) 또는 e 로 묶는다."""
    groups = {}
    for key in sorted(set(idx["fixed_keys"])):
        e, d, _ = key
        if key_func_name == "emp_day":
            group = (e, d)
        elif key_func_name == "emp_week":
            group = (e, (idx["dates"][d] - timedelta(days=idx["dates"][d].weekday())).isoformat())
        else:
            group = e
        groups.setdefault(group, []).append(key)
    return groups


# 1) 1인 1일 1근무
def check_one_shift_per_day(idx):
    conflicts = []
    for (e, d), keys in group_fixed(idx, "emp_day").items():
        if len(keys) > 1:
            emp_id = idx["employees"][e]["emp_id"]
            codes = ", ".join(k[2] for k in keys)
            conflicts.append(make_conflict(
                "ONE_SHIFT_PER_DAY", emp_id, [fixed_ref(idx, k) for k in keys], len(keys), 1,
                f"{emp_id} 의 {idx['dates'][d].isoformat()} 에 확정 근무가 {len(keys)}건({codes})입니다 (1인 1일 1근무).",
            ))
    return conflicts


# 2) 주간 최대 근로시간
def check_weekly_minutes(idx):
    conflicts = []
    for (e, week), keys in group_fixed(idx, "emp_week").items():
        total = sum(idx["worked"][k[2]] for k in keys)
        limit = idx["employees"][e]["max_weekly_minutes"]
        if total > limit:
            emp_id = idx["employees"][e]["emp_id"]
            conflicts.append(make_conflict(
                "WEEKLY_MINUTES", emp_id, [fixed_ref(idx, k) for k in keys], total, limit,
                f"{emp_id} 의 {week} 주 확정 근로시간이 {total}분으로 최대 {limit}분을 초과합니다.",
            ))
    return conflicts


# 3) 최소 휴식
def check_min_rest(idx):
    conflicts = []
    min_rest = idx["rules"]["min_rest_minutes"]
    by_emp_day = group_fixed(idx, "emp_day")
    for (e, d), today in by_emp_day.items():
        tomorrow = by_emp_day.get((e, d + 1), [])
        for k1 in today:
            for k2 in tomorrow:
                rest = idx["shifts"][k2[2]]["start_minute"] + 24 * 60 - idx["shifts"][k1[2]]["end_minute"]
                if rest < min_rest:
                    emp_id = idx["employees"][e]["emp_id"]
                    conflicts.append(make_conflict(
                        "MIN_REST", emp_id, [fixed_ref(idx, k1), fixed_ref(idx, k2)], rest, min_rest,
                        f"{emp_id} 의 {idx['dates'][d].isoformat()} {k1[2]} → 다음날 {k2[2]} 확정 근무 사이 휴식이 "
                        f"{rest}분으로 최소 {min_rest}분 미만입니다.",
                    ))
    return conflicts


# 4) 최대 연속 근무일: 한도를 넘는 연속 구간마다 1건
def check_max_consecutive_days(idx):
    conflicts = []
    limit = idx["rules"]["max_consecutive_days"]
    for e, keys in group_fixed(idx, "emp").items():
        days = sorted({k[1] for k in keys})
        run = [days[0]]
        runs = []
        for d in days[1:]:
            if d == run[-1] + 1:
                run.append(d)
            else:
                runs.append(run)
                run = [d]
        runs.append(run)
        for run in runs:
            if len(run) > limit:
                emp_id = idx["employees"][e]["emp_id"]
                run_keys = [k for k in keys if run[0] <= k[1] <= run[-1]]
                conflicts.append(make_conflict(
                    "MAX_CONSECUTIVE_DAYS", emp_id, [fixed_ref(idx, k) for k in run_keys], len(run), limit,
                    f"{emp_id} 의 {idx['dates'][run[0]].isoformat()}~{idx['dates'][run[-1]].isoformat()} 확정 근무가 "
                    f"{len(run)}일 연속으로 최대 {limit}일을 초과합니다.",
                ))
    return conflicts


def check_fixed_conflicts(idx):
    return (
        check_one_shift_per_day(idx)
        + check_weekly_minutes(idx)
        + check_min_rest(idx)
        + check_max_consecutive_days(idx)
    )


def find_conflicts_by_assumptions(model, idx, time_limit_seconds):
    """확정 배정 고정 제약 없이 만든 model 에 확정 배정을 assumption 으로 넣어 충돌 집합을 찾는다."""
    fixed = sorted(set(idx["fixed_keys"]))
    if not fixed:
        return []
    by_index = {idx["x"][k].Index(): k for k in fixed}
    model.AddAssumptions([idx["x"][k] for k in fixed])
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = 1  # assumption 코어 추출은 단일 워커에서만 보장된다
    if solver.Solve(model) != cp_model.INFEASIBLE:
        return []
    core = [by_index[i] for i in solver.SufficientAssumptionsForInfeasibility() if i in by_index]
    if not core:
        return []
    return [make_conflict(
        "UNKNOWN", "", [fixed_ref(idx, k) for k in sorted(core)], None, None,
        f"확정 배정 {len(core)}건을 동시에 만족할 수 없습니다 (제약 종류 미상, 아래 배정 중 일부 조정 필요).",
    )]
