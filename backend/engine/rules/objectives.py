"""소프트 목표(목적함수 항). 사전식(lexicographic) 순서로 하나씩 최소화된다.

D: 최소 부족   = 최소 인원 부족 수 + 필수 자격자 부재 슬롯 수 + 휴게 중 근무군 재실 부족 인원 수
T: 권장 부족   = 권장 인원이 최소보다 큰 슬롯에서 권장 인원까지 모자란 인원 수
P: 선호 위반   = 선호 외 근무·회피 근무·휴무 선호일 근무로 배정된 건수
F: 공평성      = 직원 간 총 실근로 분의 (최댓값 - 최솟값)
O: 권장 초과   = 권장 인원을 넘겨 배정된 인원 수
"""


def build_shortage_term(model, idx):
    terms = []
    for (d, code), demand in idx["demand_by_slot"].items():
        keys = idx["keys_by_slot"].get((d, code), [])
        assigned = sum(idx["x"][k] for k in keys)
        short = model.NewIntVar(0, demand["required_count"], f"short_{d}_{code}")
        model.Add(short >= demand["required_count"] - assigned)
        terms.append(short)

        role = demand.get("required_role") or ""
        if role:
            role_keys = [k for k in keys if idx["employees"][k[0]]["role"] == role]
            role_miss = model.NewBoolVar(f"role_miss_{d}_{code}")
            model.Add(role_miss >= 1 - sum(idx["x"][k] for k in role_keys))
            terms.append(role_miss)

    # 휴게 중 근무군 재실 인원 부족: (날짜, 근무군)마다 가장 부족한 구간의 인원 수
    for g in idx["coverage"]:
        gap = model.NewIntVar(0, g["required"], f"cover_{g['d']}_{g['family']}")
        for keys in g["segments"]:
            model.Add(gap >= g["required"] - sum(idx["x"][k] for k in keys))
        terms.append(gap)
    return sum(terms)


def target_of(demand):
    target = demand.get("target_count")
    return demand["required_count"] if target is None else max(target, demand["required_count"])


def build_target_term(model, idx):
    """권장 인원까지의 부족 수. 권장 인원이 최소보다 큰 슬롯만 센다 (최소 부족은 D 가 먼저 줄인다)."""
    terms = []
    for (d, code), demand in idx["demand_by_slot"].items():
        target = target_of(demand)
        if target <= demand["required_count"]:
            continue
        assigned = sum(idx["x"][k] for k in idx["keys_by_slot"].get((d, code), []))
        gap = model.NewIntVar(0, target, f"target_{d}_{code}")
        model.Add(gap >= target - assigned)
        terms.append(gap)
    return sum(terms)


def build_preference_term(idx):
    return sum(idx["x"][k] for k in idx["non_preferred_keys"])


def build_fairness_term(model, idx):
    totals = []
    for e in range(len(idx["employees"])):
        keys = idx["keys_by_emp"].get(e, [])
        totals.append(sum(idx["worked"][k[2]] * idx["x"][k] for k in keys))
    upper = idx["max_possible_minutes"]
    max_total = model.NewIntVar(0, upper, "max_total")
    min_total = model.NewIntVar(0, upper, "min_total")
    for total in totals:
        model.Add(max_total >= total)
        model.Add(min_total <= total)
    return max_total - min_total


def build_overstaff_term(model, idx):
    terms = []
    for (d, code), demand in idx["demand_by_slot"].items():
        keys = idx["keys_by_slot"].get((d, code), [])
        over = model.NewIntVar(0, len(idx["employees"]), f"over_{d}_{code}")
        model.Add(over >= sum(idx["x"][k] for k in keys) - target_of(demand))
        terms.append(over)
    # 수요가 정의되지 않은 슬롯 배정은 전부 초과로 본다
    terms += [idx["x"][k] for k in idx["no_demand_keys"]]
    return sum(terms)


def build_change_term(idx):
    """REPAIR·LEAVE_CHECK: baseline(기존 근무표)과 달라지는 배정 수 = 빠진 배정 + 새 배정.
    근무 불가가 되어 후보에서 빠진 baseline 배정은 반드시 바뀌므로 상수 1건씩 더한다."""
    baseline = idx["baseline_keys"]
    removed = sum(1 for k in baseline if k not in idx["x"])
    removed += sum(1 - idx["x"][k] for k in baseline if k in idx["x"])
    added = sum(var for k, var in idx["x"].items() if k not in baseline)
    return removed + added


def build_generate_objectives(model, idx):
    """GENERATE 우선순위: D -> T -> P -> F -> O. baseline 이 있으면(REPAIR·LEAVE_CHECK) D 다음에 C(변경 수)."""
    stages = [("D", build_shortage_term(model, idx))]
    if idx["baseline_keys"]:
        stages.append(("C", build_change_term(idx)))
    return stages + [
        ("T", build_target_term(model, idx)),
        ("P", build_preference_term(idx)),
        ("F", build_fairness_term(model, idx)),
        ("O", build_overstaff_term(model, idx)),
    ]
