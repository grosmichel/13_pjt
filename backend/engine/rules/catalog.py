"""근무표 제약 규칙 카탈로그. 규칙 종류·매개변수·엔진 필드·기본값은 이 파일에서만 정의한다.

읽는 곳
- Django: 규칙 입력 검증(planner/serializers.py), 엔진 요청 변환(planner/engine_adapter.py),
  독립 검증(planner/validators.py), 이력 조회 범위(planner/solver_payload.py), 법령 연결 승인(lawreview/services.py)
- 엔진: 기본값(rules/solver.py), 요청 스키마 설명(api/schemas.py), 법령 변환(rules/law.py)

법령·회사 규정의 "값"이 바뀌면 이 파일이 아니라 DB 를 바꾼다.
- 법령 규칙(LawRule): 전 사업장 공통. law_params 가 있는 종류만 둘 수 있다.
- 사내 규정 규칙(ConstraintRule): 사업장별. 같은 종류가 법령에도 있으면 둘 중 엄격한 값이 적용된다.
새 "규칙 종류"를 추가할 때만 이 파일과 엔진 제약(rules/constraints.py), 독립 검증을 함께 고친다.
외부 패키지를 import 하지 않는다 (Django 와 엔진이 함께 읽는다).
"""

# 엔진 Rules 필드 기본값. 모두 None: 사업장 규칙(DB)이 승인되어 들어올 때만 적용한다.
# 법령·회사 규정 값은 엔진에 두지 않는다. 근무 겹침 금지와 1인 1일 1근무는 규칙과 무관하게 항상 적용된다.
ENGINE_DEFAULTS = {
    "min_rest_minutes": None,
    "max_consecutive_days": None,
    "max_daily_minutes": None,
    "max_weekly_minutes": None,
    "break_tiers": None,
    "weekly_rest_min_days": None,
    "break_coverage_min": None,
}

# 같은 종류의 규칙이 여럿이면 가장 엄격한 값을 쓴다. upper: 상한(작을수록 엄격), lower: 하한(클수록 엄격)
STRICTEST = {"upper": min, "lower": max}


def _int(label, minimum=0, maximum=None):
    return {"int": (minimum, maximum), "label": label}


def _fixed(value):
    """현재 계약에서 이 값만 지원한다. 생략하면 이 값으로 본다."""
    return {"fixed": value}


def _map(label, key):
    """직원·교대별 매핑 (key: employee|shift). 형식은 입력 검증과 독립 검증에서 확인한다."""
    return {"map": key, "label": label}


LABOR_STANDARDS_ACT = "001872"  # 근로기준법 (lawreview.client.TARGETS)

# 하드 규칙. 어떤 경우에도 완화하지 않는다.
# params: 허용 매개변수와 형식
# engine: (엔진 Rules 필드, 값 매개변수, upper|lower) 또는 문자열(엔진 입력의 다른 자리로 표현되는 규칙)
# law_key: 법령 파라미터 JSON 키 (rules/law.py)
# law_params: 전 사업장 공통 법령 규칙으로 둘 수 있는 매개변수 (없으면 사내 규정 전용)
# law_articles: 관련 법령 조회용 (법령 ID, 조문 번호)
# law_linkable: 법령 조문에 연결해 승인할 수 있는 규칙 (lawreview 검증 경로가 있는 것만)
HARD_RULES = {
    "DAILY_MAX": dict(
        label="1일 최대 실근로",
        params={"minutes": _int("분", 1)},
        engine=("max_daily_minutes", "minutes", "upper"),
        law_key="daily_work_limit",
        law_params=("minutes",),
        law_articles=((LABOR_STANDARDS_ACT, "50"),),
    ),
    "WEEKLY_MAX": dict(
        label="주 최대 실근로",
        params={"minutes": _int("분", 1), "week_start": _fixed("MON")},
        engine=("max_weekly_minutes", "minutes", "upper"),
        law_key="weekly_work_limit",
        law_params=("minutes",),
        law_articles=((LABOR_STANDARDS_ACT, "50"),),
    ),
    "WEEKLY_REST": dict(
        label="주 최소 휴무일",
        params={"min_days_off": _int("일", 0, 7), "paid_rest_weekday_by_employee": _map("직원별 유급휴일 요일", "employee")},
        engine=("weekly_rest_min_days", "min_days_off", "lower"),
        law_key="weekly_rest_min_days",
        law_params=("min_days_off",),
        law_articles=((LABOR_STANDARDS_ACT, "55"),),
    ),
    "BREAK_MIN": dict(
        label="근무 유형별 최소 휴게",
        params={"at_240_minutes": _int("4시간 근무 시 휴게(분)"), "at_480_minutes": _int("8시간 근무 시 휴게(분)"),
                "waiver_supported": _fixed(False)},
        engine="break_tiers",
        law_key="break_rules",
        law_params=("at_240_minutes", "at_480_minutes"),
        law_articles=((LABOR_STANDARDS_ACT, "54"),),
        law_linkable=True,
    ),
    "MIN_REST": dict(
        label="근무 간 최소 휴식",
        params={"minutes": _int("분")},
        engine=("min_rest_minutes", "minutes", "lower"),
    ),
    "MAX_CONSECUTIVE_DAYS": dict(
        label="최대 연속 근무일",
        params={"days": _int("일", 1)},
        engine=("max_consecutive_days", "days", "upper"),
    ),
    "BREAK_COVERAGE": dict(
        label="휴게 중 근무군 최소 인원",
        params={"minimum_present_by_family": _int("명", 1), "shift_families": _map("교대별 근무군", "shift")},
        engine=("break_coverage_min", "minimum_present_by_family", "lower"),
    ),
    "ONE_SHIFT_PER_DAY": dict(
        label="1인 1일 1근무",
        params={"max": _fixed(1)},
        engine="always",
    ),
    "CONTRACT_WEEKLY_MAX": dict(label="계약 주 소정근로", params={}, engine="employees.max_weekly_minutes"),
    "APPROVED_LEAVE": dict(label="승인 휴가", params={}, engine="availability"),
    "MIN_STAFF": dict(label="최소 인원", params={}, engine="demands"),
    "SKILL_REQUIREMENT": dict(label="자격 요건", params={}, engine="demands.required_role"),
}

# 선택 규칙. 엔진 목표 함수로 반영되고 매개변수가 없다.
SOFT_RULES = {
    "PREFERENCE": "직원 선호 (목표 P)",
    "FAIRNESS": "근무 형평 (목표 F)",
}


def allowed_params(kind):
    return set(HARD_RULES[kind]["params"]) if kind in HARD_RULES else set()


def fixed_mismatch(kind, args):
    """지원하지 않는 고정값이 들어 있으면 True. 생략은 지원값으로 본다."""
    for name, spec in HARD_RULES[kind]["params"].items():
        if "fixed" in spec:
            value = args.get(name, spec["fixed"])
            if type(value) is not type(spec["fixed"]) or value != spec["fixed"]:
                return True
    return False


def int_params(kind):
    """[(매개변수, 최솟값, 최댓값 또는 None)]"""
    return [(name, *spec["int"]) for name, spec in HARD_RULES[kind]["params"].items() if "int" in spec]


def engine_field(kind):
    """단순 수치 규칙의 (엔진 필드, 값 매개변수, 엄격 방향). 아니면 None."""
    engine = HARD_RULES.get(kind, {}).get("engine")
    return engine if isinstance(engine, tuple) else None


def editable(kind):
    """사내 규정 화면에서 값을 입력하는 규칙 (int 또는 매핑 매개변수가 있는 것)."""
    return any("int" in spec or "map" in spec for spec in HARD_RULES[kind]["params"].values())


def catalog_data():
    """규칙 수정 화면용 JSON."""
    rows = []
    for kind, spec in HARD_RULES.items():
        bound = engine_field(kind)
        rows.append({
            "rule_type": kind,
            "label": spec["label"],
            "editable": editable(kind),
            "law": bool(spec.get("law_params")),
            "law_params": list(spec.get("law_params", ())),
            "law_articles": [{"law_id": law, "number": number} for law, number in spec.get("law_articles", ())],
            "stricter": bound[2] if bound else None,
            "params": [
                {"name": name, "label": item.get("label", name),
                 "type": "int" if "int" in item else "map" if "map" in item else "fixed",
                 "min": item["int"][0] if "int" in item else None,
                 "max": item["int"][1] if "int" in item else None,
                 "map": item.get("map"), "fixed": item.get("fixed")}
                for name, item in spec["params"].items()
            ],
        })
    return {"hard": rows, "soft": [{"rule_type": k, "label": v} for k, v in SOFT_RULES.items()]}
