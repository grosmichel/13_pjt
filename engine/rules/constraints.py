"""하드 제약 조건. 어떤 경우에도 완화하지 않는다.

모든 함수는 model 과 build_index() 가 만든 idx(dict)를 받아 제약만 추가한다.
x 변수의 키는 (e, d, shift_code) 이며, 가용 시간대에 들어가는 조합만 변수로 만들어지므로
"근무 가능 시간 밖 배정 금지" 제약은 변수 생성 단계에서 이미 강제된다.
"""


# 1) 1인 1일 1근무
def add_one_shift_per_day(model, idx):
    for keys in idx["keys_by_emp_day"].values():
        if len(keys) > 1:
            model.AddAtMostOne([idx["x"][k] for k in keys])


# 2) 확정·완료된 배정은 고정
def add_fixed_assignments(model, idx):
    for key in idx["fixed_keys"]:
        model.Add(idx["x"][key] == 1)


def weekly_limit(idx, e):
    """직원별 상한과 법정 주 상한(rules.max_weekly_minutes, 승인 규칙일 때만 존재) 중 작은 값."""
    limit = idx["employees"][e]["max_weekly_minutes"]
    law_limit = idx["rules"].get("max_weekly_minutes")
    return min(limit, law_limit) if law_limit else limit


# 3) 주간(월~일) 최대 근로시간. 휴게 제외 실근로 분 기준
def add_weekly_minutes(model, idx):
    for (e, week), keys in idx["keys_by_emp_week"].items():
        limit = weekly_limit(idx, e)
        terms = [idx["worked"][k[2]] * idx["x"][k] for k in keys]
        model.Add(sum(terms) <= limit)


# 4) 연속된 두 날짜 사이 최소 휴식
def add_min_rest(model, idx):
    min_rest = idx["rules"]["min_rest_minutes"]
    shifts = idx["shifts"]
    for e in range(len(idx["employees"])):
        for d in range(len(idx["dates"]) - 1):
            today = idx["keys_by_emp_day"].get((e, d), [])
            tomorrow = idx["keys_by_emp_day"].get((e, d + 1), [])
            for k1 in today:
                for k2 in tomorrow:
                    rest = shifts[k2[2]]["start_minute"] + 24 * 60 - shifts[k1[2]]["end_minute"]
                    if rest < min_rest:
                        model.AddBoolOr([idx["x"][k1].Not(), idx["x"][k2].Not()])


# 5) 최대 연속 근무일
def add_max_consecutive_days(model, idx):
    limit = idx["rules"]["max_consecutive_days"]
    n_days = len(idx["dates"])
    if limit >= n_days:
        return
    for e in range(len(idx["employees"])):
        for start in range(n_days - limit):
            window = []
            for d in range(start, start + limit + 1):
                window += [idx["x"][k] for k in idx["keys_by_emp_day"].get((e, d), [])]
            if window:
                model.Add(sum(window) <= limit)


# 6) 1일 최대 실근로. 한도를 넘는 근무 유형은 배정 불가 (규칙이 없으면 미적용)
def add_max_daily_minutes(model, idx):
    limit = idx["rules"].get("max_daily_minutes")
    if not limit:
        return
    for key, var in idx["x"].items():
        if idx["worked"][key[2]] > limit:
            model.Add(var == 0)


def add_hard_constraints(model, idx, include_fixed=True):
    """include_fixed=False 는 해제 제안(suggest_releases) 용: 확정 배정을 하드 제약 대신 해제 비용으로 다루기 위해 뺀다."""
    add_one_shift_per_day(model, idx)
    if include_fixed:
        add_fixed_assignments(model, idx)
    add_weekly_minutes(model, idx)
    add_min_rest(model, idx)
    add_max_consecutive_days(model, idx)
    add_max_daily_minutes(model, idx)
