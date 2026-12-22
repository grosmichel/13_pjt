"""INFEASIBLE 원인 분석.

현재 하드 제약은 모두 상한(<=) 형태라, 비확정 배정을 전부 0 으로 두면 항상 만족된다.
따라서 INFEASIBLE 은 "확정 배정(fixed_assignments)끼리 하드 제약을 위반"할 때만 생기며,
아래 check_* 함수가 제약별로 확정 배정만 검사해 위반을 빠짐없이 찾는다.

향후 하한 제약(최소 근무시간 등)이 추가돼 위 성질이 깨지면 check_* 로는 원인이 안 잡힐 수 있다
(그때는 해당 제약용 check_* 를 추가한다).
"""
from datetime import timedelta

from engine.rules.constraints import rest_violations, weekly_limit


def fixed_ref(idx, key):
    e, d, code = key
    return {"date": idx["dates"][d].isoformat(), "emp_id": idx["employees"][e]["emp_id"], "shift_code": code}


def who(emp_id):
    """메시지 속 직원 표기. 엔진 입력에는 이름이 없으므로 EMP<직원 ID>로 쓰고 웹 화면이 이름으로 바꾼다."""
    return f"EMP{emp_id}"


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
                f"{who(emp_id)}의 {idx['dates'][d].isoformat()} 고정된 근무가 {len(keys)}건({codes})입니다 (1인 1일 1근무).",
            ))
    return conflicts


# 2) 주간 최대 근로시간
def check_weekly_minutes(idx):
    conflicts = []
    for (e, week), keys in group_fixed(idx, "emp_week").items():
        total = sum(idx["worked"][k[2]] for k in keys)
        limit = weekly_limit(idx, e)
        if total > limit:
            emp_id = idx["employees"][e]["emp_id"]
            conflicts.append(make_conflict(
                "WEEKLY_MINUTES", emp_id, [fixed_ref(idx, k) for k in keys], total, limit,
                f"{who(emp_id)}의 {week} 주 고정된 근무 시간이 {total}분으로 최대 {limit}분을 초과합니다.",
            ))
    return conflicts


# 3) 최소 휴식
def check_min_rest(idx):
    conflicts = []
    min_rest = idx["rules"]["min_rest_minutes"] or 0
    for k1, k2, rest in rest_violations(idx, group_fixed(idx, "emp_day")):
        emp_id = idx["employees"][k1[0]]["emp_id"]
        conflicts.append(make_conflict(
            "MIN_REST", emp_id, [fixed_ref(idx, k1), fixed_ref(idx, k2)], rest, min_rest,
            f"{who(emp_id)}의 {idx['dates'][k1[1]].isoformat()} {k1[2]} → {idx['dates'][k2[1]].isoformat()} {k2[2]} "
            f"고정된 근무 사이 휴식이 {rest}분으로 최소 {min_rest}분 미만입니다.",
        ))
    return conflicts


# 4) 최대 연속 근무일: 한도를 넘는 연속 구간마다 1건
def check_max_consecutive_days(idx):
    conflicts = []
    limit = idx["rules"]["max_consecutive_days"]
    if not limit:
        return conflicts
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
                    f"{who(emp_id)}의 {idx['dates'][run[0]].isoformat()}~{idx['dates'][run[-1]].isoformat()} 고정된 근무가 "
                    f"{len(run)}일 연속으로 최대 {limit}일을 초과합니다.",
                ))
    return conflicts


# 5) 1일 최대 실근로
def check_max_daily_minutes(idx):
    conflicts = []
    limit = idx["rules"].get("max_daily_minutes")
    if not limit:
        return conflicts
    for key in sorted(set(idx["fixed_keys"])):
        worked = idx["worked"][key[2]]
        if worked > limit:
            emp_id = idx["employees"][key[0]]["emp_id"]
            conflicts.append(make_conflict(
                "MAX_DAILY_MINUTES", emp_id, [fixed_ref(idx, key)], worked, limit,
                f"{who(emp_id)}의 {idx['dates'][key[1]].isoformat()} 고정된 근무 {key[2]} 실근로 {worked}분이 "
                f"1일 최대 {limit}분을 초과합니다.",
            ))
    return conflicts


# 6) 주휴일
def check_weekly_rest(idx):
    conflicts = []
    days_off = idx["rules"].get("weekly_rest_min_days")
    if not days_off:
        return conflicts
    limit = 7 - days_off
    for (e, week), keys in group_fixed(idx, "emp_week").items():
        days = len({k[1] for k in keys})
        if days > limit:
            emp_id = idx["employees"][e]["emp_id"]
            conflicts.append(make_conflict(
                "WEEKLY_REST", emp_id, [fixed_ref(idx, k) for k in keys], days, limit,
                f"{who(emp_id)}의 {week} 주 고정된 근무일이 {days}일로 주휴일 {days_off}일을 보장하는 최대 {limit}일을 초과합니다.",
            ))
    return conflicts


# 7) 지정 휴무 요일
def check_rest_weekday(idx):
    conflicts = []
    for key in sorted(set(idx["fixed_keys"])):
        e, d, code = key
        weekday = idx["employees"][e].get("rest_weekday")
        if weekday is not None and idx["dates"][d].weekday() == weekday:
            emp_id = idx["employees"][e]["emp_id"]
            conflicts.append(make_conflict(
                "REST_WEEKDAY", emp_id, [fixed_ref(idx, key)], weekday, weekday,
                f"{who(emp_id)}의 {idx['dates'][d].isoformat()}은 지정 휴무 요일인데 고정된 근무 {code}이(가) 있습니다.",
            ))
    return conflicts


def check_fixed_conflicts(idx):
    return (
        check_one_shift_per_day(idx)
        + check_max_daily_minutes(idx)
        + check_weekly_minutes(idx)
        + check_min_rest(idx)
        + check_max_consecutive_days(idx)
        + check_weekly_rest(idx)
        + check_rest_weekday(idx)
    )


# ---------------------------------------------------------------- 근무 유형 휴게 (법령 휴게 기준)

def required_break(worked, tiers):
    return max((t["break_minutes"] for t in tiers or [] if worked >= t["work_minutes"]), default=0)


def check_shift_breaks(shifts, tiers):
    """근무 유형별 휴게가 실근로에 맞는 법정 최소 휴게 이상인지. tiers 가 없으면 검사하지 않는다."""
    conflicts = []
    for s in shifts:
        worked = s["end_minute"] - s["start_minute"] - s["break_minutes"]
        required = required_break(worked, tiers)
        if s["break_minutes"] < required:
            conflict = make_conflict(
                "MIN_BREAK", "", [], s["break_minutes"], required,
                f"근무 {s['code']}: 실근로 {worked}분에는 휴게 {required}분 이상이 필요하지만 {s['break_minutes']}분입니다.",
            )
            conflict["shift_code"] = s["code"]
            conflicts.append(conflict)
    return conflicts

