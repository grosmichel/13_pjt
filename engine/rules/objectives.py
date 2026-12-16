"""소프트 목표(목적함수 항). 사전식(lexicographic) 순서로 하나씩 최소화된다.

D: 목표 부족   = 부족 인원 수 + 필수 자격자 부재 슬롯 수
P: 선호 위반   = 선호 근무가 지정된 날에 선호하지 않은 근무로 배정된 건수
F: 공평성      = 직원 간 총 실근로 분의 (최댓값 - 최솟값)
O: 목표 초과   = 필요 인원을 넘겨 배정된 인원 수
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
        model.Add(over >= sum(idx["x"][k] for k in keys) - demand["required_count"])
        terms.append(over)
    # 수요가 정의되지 않은 슬롯 배정은 전부 초과로 본다
    terms += [idx["x"][k] for k in idx["no_demand_keys"]]
    return sum(terms)


def build_generate_objectives(model, idx):
    """GENERATE 우선순위: D -> P -> F -> O"""
    return [
        ("D", build_shortage_term(model, idx)),
        ("P", build_preference_term(idx)),
        ("F", build_fairness_term(model, idx)),
        ("O", build_overstaff_term(model, idx)),
    ]
