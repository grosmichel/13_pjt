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


def rest_violations(idx, keys_by_emp_day):
    """(앞 근무 key, 뒤 근무 key, 휴식 분) 중 최소 휴식 미만이거나 겹치는 쌍.
    야간 근무(종료 > 1440)가 있으므로 다음 날뿐 아니라 그 이후 날짜까지, 휴식이 부족할 수 있는 범위를 모두 본다."""
    min_rest = idx["rules"]["min_rest_minutes"] or 0  # 규칙이 없으면 겹치는 근무만 금지
    shifts = idx["shifts"]
    day = 24 * 60
    latest_end = max((s["end_minute"] for s in shifts.values()), default=0)
    max_gap = max(1, -(-(latest_end + min_rest) // day))  # 이 날짜 차이를 넘으면 항상 충분히 쉰다
    for (e, d), earlier in keys_by_emp_day.items():
        for gap in range(1, max_gap + 1):
            for k1 in earlier:
                for k2 in keys_by_emp_day.get((e, d + gap), []):
                    rest = shifts[k2[2]]["start_minute"] + gap * day - shifts[k1[2]]["end_minute"]
                    if rest < min_rest or rest < 0:
                        yield k1, k2, rest


# 4) 근무 사이 최소 휴식 (야간 근무는 실제 종료 시각 기준, 겹치는 근무는 항상 금지)
def add_min_rest(model, idx):
    for k1, k2, _ in rest_violations(idx, idx["keys_by_emp_day"]):
        model.AddBoolOr([idx["x"][k1].Not(), idx["x"][k2].Not()])


# 5) 최대 연속 근무일
def add_max_consecutive_days(model, idx):
    limit = idx["rules"]["max_consecutive_days"]
    n_days = len(idx["dates"])
    if not limit or limit >= n_days:  # 규칙이 없으면 미적용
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


# 7) 주휴일: 주(월~일)마다 근무일 <= 7 - weekly_rest_min_days (1인 1일 1근무이므로 배정 수 = 근무일 수)
def add_weekly_rest(model, idx):
    days_off = idx["rules"].get("weekly_rest_min_days")
    if not days_off:
        return
    for keys in idx["keys_by_emp_week"].values():
        model.Add(sum(idx["x"][k] for k in keys) <= 7 - days_off)


# 8) 직원별 지정 휴무 요일에는 배정 금지
def add_rest_weekday(model, idx):
    for (e, d, _), var in idx["x"].items():
        if idx["employees"][e].get("rest_weekday") == idx["dates"][d].weekday():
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
    add_weekly_rest(model, idx)
    add_rest_weekday(model, idx)
