"""임의(랜덤 시드 고정) 근무 가능 일자·시간대로 GENERATE 요청 샘플 JSON 을 만든다.
실행: python -m engine.experiments.make_sample_request
출력: engine/experiments/sample_generate_request.json
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

OUT_PATH = Path(__file__).resolve().parent / "sample_generate_request.json"
SEED = 20261228
START = date(2026, 12, 28)  # 월요일
DAYS = 7

SHIFTS = [
    {"code": "D", "start_minute": 7 * 60, "end_minute": 15 * 60, "break_minutes": 60},    # 07:00~15:00
    {"code": "M", "start_minute": 10 * 60, "end_minute": 19 * 60, "break_minutes": 60},   # 10:00~19:00
    {"code": "E", "start_minute": 14 * 60, "end_minute": 22 * 60, "break_minutes": 60},   # 14:00~22:00
]

# emp_id, name, role, max_weekly_minutes, 가용 패턴 가중치
EMPLOYEES = [
    ("EMP_01", "김매니저", "MANAGER", 52 * 60, {"FULL": 5, "MORNING": 3, "OFF": 1}),
    ("EMP_02", "이매니저", "MANAGER", 52 * 60, {"FULL": 4, "EVENING": 3, "OFF": 1}),
    ("EMP_03", "정매니저", "MANAGER", 40 * 60, {"MORNING": 4, "DAY": 3, "OFF": 2}),
    ("EMP_04", "박직원", "STAFF", 52 * 60, {"FULL": 5, "OFF": 1}),
    ("EMP_05", "최직원", "STAFF", 52 * 60, {"EVENING": 4, "FULL": 2, "OFF": 1}),
    ("EMP_06", "강직원", "STAFF", 40 * 60, {"MID": 3, "DAY": 3, "OFF": 2}),
    ("EMP_07", "조알바", "STAFF", 21 * 60, {"EVENING": 3, "OFF": 3}),
    ("EMP_08", "윤알바", "STAFF", 21 * 60, {"MORNING": 3, "MID": 2, "OFF": 3}),
]

# 근무 가능 시간대 패턴 (분)
PATTERNS = {
    "FULL": [(7 * 60, 22 * 60)],
    "MORNING": [(7 * 60, 15 * 60)],
    "EVENING": [(14 * 60, 22 * 60)],
    "MID": [(10 * 60, 19 * 60)],
    "DAY": [(7 * 60, 19 * 60)],
    "OFF": [],
}

# 패턴별로 선호 근무를 붙일 후보
PREFERENCE_CANDIDATES = {"FULL": ["D", "E"], "DAY": ["D", "M"]}


def build_demands(days):
    demands = []
    for day in days:
        weekend = day.weekday() >= 5
        demands.append({"date": day.isoformat(), "shift_code": "D", "required_count": 2, "required_role": "MANAGER"})
        if not weekend:
            demands.append({"date": day.isoformat(), "shift_code": "M", "required_count": 1, "required_role": ""})
        demands.append({"date": day.isoformat(), "shift_code": "E", "required_count": 2, "required_role": ""})
    return demands


def pick_pattern(rng, weights):
    names = list(weights)
    return rng.choices(names, weights=[weights[n] for n in names], k=1)[0]


def build_availability(rng, days):
    availability = []
    for emp_id, _, _, _, weights in EMPLOYEES:
        for day in days:
            pattern = pick_pattern(rng, weights)
            if pattern == "OFF":
                continue  # 항목이 없으면 그날은 근무 불가
            preferred = []
            if pattern in PREFERENCE_CANDIDATES and rng.random() < 0.5:
                preferred = [rng.choice(PREFERENCE_CANDIDATES[pattern])]
            availability.append({
                "emp_id": emp_id,
                "date": day.isoformat(),
                "windows": [{"start_minute": s, "end_minute": e} for s, e in PATTERNS[pattern]],
                "preferred_shift_codes": preferred,
            })
    return availability


def build_request():
    rng = random.Random(SEED)
    days = [START + timedelta(days=i) for i in range(DAYS)]
    return {
        "mode": "GENERATE",
        "law_version": {"id": "KR-LSA-DRAFT", "confirmed": False},
        "horizon": {"start_date": days[0].isoformat(), "end_date": days[-1].isoformat()},
        "rules": {"min_rest_minutes": 11 * 60, "max_consecutive_days": 6, "approved": False},
        "shifts": SHIFTS,
        "employees": [
            {"emp_id": e, "name": n, "role": r, "max_weekly_minutes": m} for e, n, r, m, _ in EMPLOYEES
        ],
        "demands": build_demands(days),
        "availability": build_availability(rng, days),
        "fixed_assignments": [],
        "time_limit_seconds": 10,
    }


if __name__ == "__main__":
    OUT_PATH.write_text(json.dumps(build_request(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"written: {OUT_PATH}")
