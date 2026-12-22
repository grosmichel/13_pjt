"""GENERATE 모드 계약 테스트. 실행: python -m pytest engine -q"""
import copy
import json
from datetime import date
from operator import itemgetter
from pathlib import Path

from fastapi.testclient import TestClient

from engine.api.main import app
from engine.api.schemas import SolveRequest
from engine.rules.solver import solve_generate

SAMPLE = json.loads((Path(__file__).resolve().parent / "sample_generate_request.json").read_text(encoding="utf-8"))
client = TestClient(app)

SHIFT_D = {"code": "D", "start_minute": 420, "end_minute": 900, "break_minutes": 60}
SHIFT_E = {"code": "E", "start_minute": 840, "end_minute": 1320, "break_minutes": 60}
FULL_DAY = [{"start_minute": 420, "end_minute": 1320}]


def tiny_request(**overrides):
    """직원 1명, 2일짜리 최소 요청."""
    request = {
        "mode": "GENERATE",
        "law_version": {"id": "TEST", "confirmed": True},
        "horizon": {"start_date": "2026-12-28", "end_date": "2026-12-29"},
        "rules": {"approved": True},
        "shifts": [SHIFT_D, SHIFT_E],
        "employees": [{"emp_id": "A", "role": "STAFF"}],
        "demands": [],
        "availability": [],
        "fixed_assignments": [],
        "time_limit_seconds": 5,
    }
    request.update(overrides)
    return request


def normalized(request):
    """API 와 동일하게 기본값을 채운 dict 로 변환 (솔버는 정규화된 입력을 받는다)."""
    return SolveRequest(**request).model_dump(mode="json")


# ---- 샘플 데이터: 하드 제약 전부 만족하는지

def test_sample_is_optimal_and_respects_hard_constraints():
    result = solve_generate(copy.deepcopy(SAMPLE))
    assert result["status"] == "OPTIMAL"
    assert result["demo_only"] is True  # 법령 미확정 샘플

    shifts = {s["code"]: s for s in SAMPLE["shifts"]}
    windows = {(a["emp_id"], a["date"]): a["windows"] for a in SAMPLE["availability"]}
    limits = {e["emp_id"]: e["max_weekly_minutes"] for e in SAMPLE["employees"]}
    by_emp = {}
    for a in result["assignments"]:
        s = shifts[a["shift_code"]]
        assert any(w["start_minute"] <= s["start_minute"] and s["end_minute"] <= w["end_minute"]
                   for w in windows[(a["emp_id"], a["date"])]), a
        by_emp.setdefault(a["emp_id"], []).append(a)

    for emp_id, rows in by_emp.items():
        dates = [r["date"] for r in rows]
        assert len(dates) == len(set(dates))  # 1인 1일 1근무
        assert sum(r["worked_minutes"] for r in rows) <= limits[emp_id]
        rows.sort(key=itemgetter("date"))
        for prev, nxt in zip(rows, rows[1:]):
            if day_gap(prev["date"], nxt["date"]) == 1:
                rest = shifts[nxt["shift_code"]]["start_minute"] + 1440 - shifts[prev["shift_code"]]["end_minute"]
                assert rest >= 660


def day_gap(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# ---- 소프트 목표 / 상태

def test_shortage_is_infeasible_with_cause():
    request = tiny_request(
        demands=[{"date": "2026-12-28", "shift_code": "D", "required_count": 2, "required_role": "MANAGER"}],
        availability=[{"emp_id": "A", "date": "2026-12-28", "windows": FULL_DAY}],
    )
    result = solve_generate(normalized(request))
    assert result["status"] == "INFEASIBLE" and result["objective"] is None
    assert result["shortages"][0]["missing_role"] == "MANAGER"
    conflict = result["conflicts"][0]
    assert conflict["constraint"] == "DEMAND_SHORTAGE" and conflict["date"] == "2026-12-28"
    assert (conflict["actual_value"], conflict["limit_value"]) == (1, 2)
    assert result["suggestion"]["objective"]["D"] == 2  # 직원이 1명뿐이라 추가 근무 요청으로도 못 채움


def test_min_rest_blocks_evening_then_morning():
    request = tiny_request(
        demands=[
            {"date": "2026-12-28", "shift_code": "E", "required_count": 1},
            {"date": "2026-12-29", "shift_code": "D", "required_count": 1},
        ],
        availability=[
            {"emp_id": "A", "date": "2026-12-28", "windows": FULL_DAY},
            {"emp_id": "A", "date": "2026-12-29", "windows": FULL_DAY},
        ],
    )
    result = solve_generate(normalized(request))
    assert result["status"] == "INFEASIBLE"
    assert len(result["suggestion"]["assignments"]) == 1  # E(22:00 종료) -> D(07:00 시작) 휴식 540분 < 660분
    assert result["conflicts"][0]["constraint"] == "DEMAND_SHORTAGE"


def test_preference_respected_when_free():
    request = tiny_request(
        demands=[{"date": "2026-12-28", "shift_code": "D", "required_count": 1},
                 {"date": "2026-12-28", "shift_code": "E", "required_count": 1}],
        employees=[{"emp_id": "A"}, {"emp_id": "B"}],
        availability=[
            {"emp_id": "A", "date": "2026-12-28", "windows": FULL_DAY, "preferred_shift_codes": ["E"]},
            {"emp_id": "B", "date": "2026-12-28", "windows": FULL_DAY, "preferred_shift_codes": ["D"]},
        ],
    )
    result = solve_generate(normalized(request))
    got = {a["emp_id"]: a["shift_code"] for a in result["assignments"]}
    assert got == {"A": "E", "B": "D"}
    assert result["objective"]["P"] == 0


def test_conflicting_fixed_assignments_are_infeasible():
    request = tiny_request(fixed_assignments=[
        {"date": "2026-12-28", "emp_id": "A", "shift_code": "D"},
        {"date": "2026-12-28", "emp_id": "A", "shift_code": "E"},
    ])
    result = solve_generate(normalized(request))
    assert result["status"] == "INFEASIBLE"
    assert result["assignments"] == [] and result["objective"] is None


def test_demo_only_false_when_law_confirmed_and_rules_approved():
    assert solve_generate(normalized(tiny_request()))["demo_only"] is False


# ---- HTTP 계약

def test_api_generate_ok():
    res = client.post("/internal/v1/solve", json=SAMPLE)
    assert res.status_code == 200
    assert res.json()["status"] in ("OPTIMAL", "FEASIBLE")


def test_api_other_modes_not_implemented():
    res = client.post("/internal/v1/solve", json=tiny_request(mode="REPAIR"))
    assert res.status_code == 501


def test_api_unknown_reference_is_422():
    res = client.post("/internal/v1/solve", json=tiny_request(
        demands=[{"date": "2026-12-28", "shift_code": "X", "required_count": 1}]))
    assert res.status_code == 422


def test_api_bad_date_is_422():
    res = client.post("/internal/v1/solve", json=tiny_request(horizon={"start_date": "2026/12/28", "end_date": "x"}))
    assert res.status_code == 422


# ---- INFEASIBLE 원인 분석 (conflicts)

def fixed(*rows):
    return [{"date": d, "emp_id": e, "shift_code": s} for d, e, s in rows]


def conflicts_of(**overrides):
    result = solve_generate(normalized(tiny_request(**overrides)))
    assert result["status"] == "INFEASIBLE"
    return result["conflicts"]


def test_conflict_one_shift_per_day():
    found = conflicts_of(fixed_assignments=fixed(("2026-12-28", "A", "D"), ("2026-12-28", "A", "E")))
    assert [c["constraint"] for c in found] == ["ONE_SHIFT_PER_DAY"]
    assert found[0]["actual_value"] == 2 and len(found[0]["fixed_assignments"]) == 2


def test_conflict_weekly_minutes():
    found = conflicts_of(
        employees=[{"emp_id": "A", "max_weekly_minutes": 420}],
        fixed_assignments=fixed(("2026-12-28", "A", "D"), ("2026-12-29", "A", "D")),
    )
    assert [c["constraint"] for c in found] == ["WEEKLY_MINUTES"]
    assert (found[0]["actual_value"], found[0]["limit_value"]) == (840, 420)


def test_conflict_min_rest():
    found = conflicts_of(fixed_assignments=fixed(("2026-12-28", "A", "E"), ("2026-12-29", "A", "D")))
    assert [c["constraint"] for c in found] == ["MIN_REST"]
    assert (found[0]["actual_value"], found[0]["limit_value"]) == (540, 660)


def test_conflict_max_consecutive_days():
    found = conflicts_of(
        horizon={"start_date": "2026-12-28", "end_date": "2026-12-30"},
        rules={"max_consecutive_days": 2, "approved": True},
        fixed_assignments=fixed(("2026-12-28", "A", "D"), ("2026-12-29", "A", "D"), ("2026-12-30", "A", "D")),
    )
    assert [c["constraint"] for c in found] == ["MAX_CONSECUTIVE_DAYS"]
    assert found[0]["actual_value"] == 3


def test_multiple_conflicts_all_reported():
    found = conflicts_of(
        employees=[{"emp_id": "A", "max_weekly_minutes": 420}],
        fixed_assignments=fixed(("2026-12-28", "A", "E"), ("2026-12-29", "A", "D")),
    )
    assert sorted(c["constraint"] for c in found) == ["MIN_REST", "WEEKLY_MINUTES"]


def test_infeasible_sample_file_reports_weekly_conflict():
    path = Path(__file__).resolve().parent / "sample_infeasible_request.json"
    result = solve_generate(normalized(json.loads(path.read_text(encoding="utf-8"))))
    assert result["status"] == "INFEASIBLE"
    assert [c["constraint"] for c in result["conflicts"]] == ["WEEKLY_MINUTES"]
    assert result["conflicts"][0]["emp_id"] == "EMP_02"


def test_feasible_result_has_no_conflicts():
    assert solve_generate(copy.deepcopy(SAMPLE))["conflicts"] == []


def test_api_infeasible_includes_conflicts():
    res = client.post("/internal/v1/solve", json=tiny_request(
        fixed_assignments=fixed(("2026-12-28", "A", "E"), ("2026-12-29", "A", "D"))))
    body = res.json()
    assert res.status_code == 200 and body["status"] == "INFEASIBLE"
    assert body["conflicts"][0]["constraint"] == "MIN_REST"


# ---- 해결책 제안 (suggestion)

def suggestion_of(**overrides):
    result = solve_generate(normalized(tiny_request(**overrides)))
    assert result["status"] == "INFEASIBLE" and result["assignments"] == []  # 제안은 자동 적용되지 않는다
    return result["suggestion"]


def test_suggestion_releases_minimum_count():
    # 주 상한 840분(2회)에 확정 3회 -> 1건만 해제하면 된다
    sug = suggestion_of(
        horizon={"start_date": "2026-12-28", "end_date": "2026-12-30"},
        employees=[{"emp_id": "A", "max_weekly_minutes": 840}],
        fixed_assignments=fixed(("2026-12-28", "A", "D"), ("2026-12-29", "A", "D"), ("2026-12-30", "A", "D")),
    )
    assert len(sug["released_assignments"]) == 1
    assert len(sug["assignments"]) == 2


def test_suggestion_one_release_fixes_two_conflicts():
    # 휴식(12/28 E->12/29 D)과 주 상한(840분) 두 충돌. 12/28 E 또는 12/29 D 중 1건만 풀면 둘 다 해소.
    # 12/30 E 를 풀면 휴식 충돌이 남으므로 답이 될 수 없다.
    sug = suggestion_of(
        horizon={"start_date": "2026-12-28", "end_date": "2026-12-30"},
        employees=[{"emp_id": "A", "max_weekly_minutes": 840}],
        fixed_assignments=fixed(("2026-12-28", "A", "E"), ("2026-12-29", "A", "D"), ("2026-12-30", "A", "E")),
    )
    assert len(sug["released_assignments"]) == 1
    assert sug["released_assignments"][0]["date"] in ("2026-12-28", "2026-12-29")


def test_suggestion_prefers_release_that_keeps_demand_covered():
    # D 수요가 있는 날의 배정은 남기고, 수요 없는 쪽을 해제해야 D(부족)가 0
    sug = suggestion_of(
        demands=[{"date": "2026-12-29", "shift_code": "D", "required_count": 1}],
        fixed_assignments=fixed(("2026-12-28", "A", "E"), ("2026-12-29", "A", "D")),
    )
    assert sug["released_assignments"] == [{"date": "2026-12-28", "emp_id": "A", "shift_code": "E"}]
    assert sug["objective"]["D"] == 0


def test_suggestion_respects_locked():
    rows = fixed(("2026-12-28", "A", "E"), ("2026-12-29", "A", "D"))
    rows[0]["is_locked"] = True
    sug = suggestion_of(fixed_assignments=rows)
    assert sug["released_assignments"] == [{"date": "2026-12-29", "emp_id": "A", "shift_code": "D"}]


def test_no_suggestion_when_locked_conflict():
    rows = fixed(("2026-12-28", "A", "E"), ("2026-12-29", "A", "D"))
    for r in rows:
        r["is_locked"] = True
    assert suggestion_of(fixed_assignments=rows) is None


def test_feasible_result_has_no_suggestion():
    assert solve_generate(copy.deepcopy(SAMPLE))["suggestion"] is None


def test_suggestion_releases_assignment_outside_availability_first():
    path = Path(__file__).resolve().parent / "sample_infeasible_request.json"
    result = solve_generate(json.loads(path.read_text(encoding="utf-8")))
    # EMP_02 는 12-29 근무 가능 제출이 없으므로, 1건 해제 시 12-29 를 푼다
    assert result["suggestion"]["released_assignments"] == [{"date": "2026-12-29", "emp_id": "EMP_02", "shift_code": "E"}]


def test_suggestion_includes_employee_summary():
    path = Path(__file__).resolve().parent / "sample_infeasible_request.json"
    suggestion = solve_generate(json.loads(path.read_text(encoding="utf-8")))["suggestion"]
    totals = {}
    for a in suggestion["assignments"]:
        totals[a["emp_id"]] = totals.get(a["emp_id"], 0) + a["worked_minutes"]
    summary = {s["emp_id"]: s["worked_minutes"] for s in suggestion["employee_summary"]}
    assert summary["EMP_02"] == 840 and all(summary[e] == m for e, m in totals.items())


# ---- 주휴일 / 지정 휴무 요일

WEEK = {"start_date": "2026-12-28", "end_date": "2027-01-03"}  # 월~일
WEEK_DAYS = ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03"]


def full_week_request(**overrides):
    base = dict(
        horizon=WEEK,
        rules={"approved": True, "max_consecutive_days": 7},
        demands=[{"date": d, "shift_code": "D", "required_count": 1} for d in WEEK_DAYS],
        availability=[{"emp_id": "A", "date": d, "windows": FULL_DAY} for d in WEEK_DAYS],
    )
    base.update(overrides)
    return tiny_request(**base)


def test_weekly_rest_leaves_days_off():
    rules = {"approved": True, "max_consecutive_days": 7, "weekly_rest_min_days": 1}
    result = solve_generate(normalized(full_week_request(rules=rules)))
    plan = result["suggestion"]["assignments"] if result["status"] == "INFEASIBLE" else result["assignments"]
    assert len(plan) == 6  # 7일 수요여도 하루는 쉰다


def test_without_weekly_rest_all_seven_days_assigned():
    assert len(solve_generate(normalized(full_week_request()))["assignments"]) == 7


def test_rest_weekday_is_never_assigned():
    result = solve_generate(normalized(full_week_request(employees=[{"emp_id": "A", "rest_weekday": 2}])))
    plan = result["suggestion"]["assignments"] if result["status"] == "INFEASIBLE" else result["assignments"]
    assert "2026-12-30" not in {a["date"] for a in plan} and len(plan) == 6


def test_conflict_weekly_rest():
    found = conflicts_of(
        horizon=WEEK,
        rules={"approved": True, "max_consecutive_days": 7, "weekly_rest_min_days": 1},
        fixed_assignments=fixed(*[(d, "A", "D") for d in WEEK_DAYS]),
    )
    assert [c["constraint"] for c in found] == ["WEEKLY_REST"]
    assert (found[0]["actual_value"], found[0]["limit_value"]) == (7, 6)


def test_conflict_rest_weekday_and_suggestion_releases_it():
    request = tiny_request(
        employees=[{"emp_id": "A", "rest_weekday": 0}],
        fixed_assignments=fixed(("2026-12-28", "A", "D")),
    )
    result = solve_generate(normalized(request))
    assert [c["constraint"] for c in result["conflicts"]] == ["REST_WEEKDAY"]
    assert result["suggestion"]["released_assignments"] == [{"date": "2026-12-28", "emp_id": "A", "shift_code": "D"}]


def test_api_rejects_bad_rest_values():
    assert client.post("/internal/v1/solve", json=tiny_request(employees=[{"emp_id": "A", "rest_weekday": 7}])).status_code == 422
    assert client.post("/internal/v1/solve", json=tiny_request(rules={"weekly_rest_min_days": 8})).status_code == 422


# ---- 자정을 넘는 교대 (시작일 기준)

SHIFT_N = {"code": "N", "start_minute": 1320, "end_minute": 1800, "break_minutes": 60}  # 22:00~다음날 06:00
ALL_DAY = [{"start_minute": 0, "end_minute": 1440}]


def night_request(**overrides):
    base = dict(shifts=[SHIFT_D, SHIFT_E, SHIFT_N])
    base.update(overrides)
    return tiny_request(**base)


def test_night_shift_assigned_and_counted_on_start_day():
    result = solve_generate(normalized(night_request(
        demands=[{"date": "2026-12-28", "shift_code": "N", "required_count": 1}],
        availability=[{"emp_id": "A", "date": d, "windows": ALL_DAY} for d in ("2026-12-28", "2026-12-29")],
    )))
    assert result["status"] == "OPTIMAL"
    assert result["assignments"] == [
        {"date": "2026-12-28", "emp_id": "A", "shift_code": "N", "worked_minutes": 420, "is_fixed": False}
    ]


def test_night_shift_needs_next_day_availability():
    result = solve_generate(normalized(night_request(
        demands=[{"date": "2026-12-28", "shift_code": "N", "required_count": 1}],
        availability=[
            {"emp_id": "A", "date": "2026-12-28", "windows": ALL_DAY},
            {"emp_id": "A", "date": "2026-12-29", "windows": [{"start_minute": 420, "end_minute": 1440}]},
        ],
    )))
    assert result["status"] == "INFEASIBLE"  # 12/29 00:00~06:00 이 근무 가능 시간 밖


def test_night_shift_on_last_day_checks_only_start_day():
    result = solve_generate(normalized(night_request(
        demands=[{"date": "2026-12-29", "shift_code": "N", "required_count": 1}],
        availability=[{"emp_id": "A", "date": "2026-12-29", "windows": ALL_DAY}],
    )))
    assert result["status"] == "OPTIMAL" and len(result["assignments"]) == 1


def test_min_rest_after_night_shift_uses_real_end():
    # N(12/28 22:00~12/29 06:00) -> D(12/29 07:00): 휴식 60분 < 660분
    found = conflicts_of(
        shifts=[SHIFT_D, SHIFT_E, SHIFT_N],
        fixed_assignments=fixed(("2026-12-28", "A", "N"), ("2026-12-29", "A", "D")),
    )
    assert [c["constraint"] for c in found] == ["MIN_REST"]
    assert (found[0]["actual_value"], found[0]["limit_value"]) == (60, 660)


def test_min_rest_checks_two_days_later_for_long_night_shift():
    long_night = {"code": "L", "start_minute": 1380, "end_minute": 2820, "break_minutes": 120}  # 23:00~다다음날 23:00 전
    found = conflicts_of(
        horizon={"start_date": "2026-12-28", "end_date": "2026-12-30"},
        shifts=[SHIFT_D, long_night],
        fixed_assignments=fixed(("2026-12-28", "A", "L"), ("2026-12-30", "A", "D")),
    )
    # L 종료 12/29 23:00(2820) -> 12/30 D 07:00: 420 + 2880 - 2820 = 480분 < 660분
    assert [c["constraint"] for c in found] == ["MIN_REST"] and found[0]["actual_value"] == 480


def test_overlapping_shifts_blocked_even_without_rest_rule():
    request = night_request(
        rules={"approved": True, "min_rest_minutes": 0},
        fixed_assignments=fixed(("2026-12-28", "A", "N"), ("2026-12-29", "A", "D")),
    )
    assert solve_generate(normalized(request))["status"] == "OPTIMAL"  # 06:00 종료 -> 07:00 시작은 겹치지 않음
    overlap = {"code": "O", "start_minute": 0, "end_minute": 480, "break_minutes": 60}  # 다음날 00:00 시작 -> N 과 겹침
    found = conflicts_of(
        shifts=[SHIFT_N, overlap],
        rules={"approved": True, "min_rest_minutes": 0},
        fixed_assignments=fixed(("2026-12-28", "A", "N"), ("2026-12-29", "A", "O")),
    )
    assert [c["constraint"] for c in found] == ["MIN_REST"] and found[0]["actual_value"] == -360


def test_api_rejects_shift_longer_than_24h_and_accepts_night():
    too_long = {"code": "X", "start_minute": 600, "end_minute": 2100, "break_minutes": 60}
    assert client.post("/internal/v1/solve", json=night_request(shifts=[too_long])).status_code == 422
    assert client.post("/internal/v1/solve", json=night_request()).status_code == 200


# ---- 휴게 중 근무군 재실 인원 (break_coverage_min)

D1 = {"code": "D1", "start_minute": 480, "end_minute": 960, "break_minutes": 60, "family": "D", "break_start_minute": 600}
D2 = {"code": "D2", "start_minute": 480, "end_minute": 960, "break_minutes": 60, "family": "D", "break_start_minute": 720}


def coverage_request(n_emp, coverage, **overrides):
    emps = [f"E{i}" for i in range(n_emp)]
    base = dict(
        horizon={"start_date": "2026-12-28", "end_date": "2026-12-28"},
        rules={"approved": True, "break_coverage_min": coverage},
        shifts=[D1, D2],
        employees=[{"emp_id": e} for e in emps],
        demands=[{"date": "2026-12-28", "shift_code": c, "required_count": 1} for c in ("D1", "D2")],
        availability=[{"emp_id": e, "date": "2026-12-28", "windows": ALL_DAY} for e in emps],
    )
    base.update(overrides)
    return tiny_request(**base)


def test_break_coverage_staffs_each_break_slot():
    # 최소 수요는 1+1 이지만, D1 휴게 중에는 D2 만, D2 휴게 중에는 D1 만 남으므로 각각 2명이 필요하다
    result = solve_generate(normalized(coverage_request(4, 2)))
    assert result["status"] == "OPTIMAL"
    codes = sorted(a["shift_code"] for a in result["assignments"])
    assert codes == ["D1", "D1", "D2", "D2"]


def test_break_coverage_shortage_is_reported():
    result = solve_generate(normalized(coverage_request(3, 2)))
    assert result["status"] == "INFEASIBLE"
    gaps = [s for s in result["shortages"] if s["shift_code"] == "D1+D2"]
    assert gaps and (gaps[0]["required_count"], gaps[0]["assigned_count"]) == (2, 1)
    assert any("휴게 중" in c["message"] for c in result["conflicts"])


def test_without_break_coverage_minimum_demand_is_enough():
    # 직원 2명: 규칙이 없으면 D1·D2 각 1명으로 충분하고, 규칙(2명 재실)이 있으면 부족
    assert solve_generate(normalized(coverage_request(2, None, rules={"approved": True})))["status"] == "OPTIMAL"
    assert solve_generate(normalized(coverage_request(2, 2)))["status"] == "INFEASIBLE"


def test_api_rejects_break_outside_shift():
    bad = dict(D1, break_start_minute=930)
    assert client.post("/internal/v1/solve", json=coverage_request(2, 2, shifts=[bad, D2])).status_code == 422


# ---- 최소 인원 / 권장 인원

def target_request(n_emp, minimum, target):
    emps = [f"E{i}" for i in range(n_emp)]
    return tiny_request(
        horizon={"start_date": "2026-12-28", "end_date": "2026-12-28"},
        employees=[{"emp_id": e} for e in emps],
        shifts=[SHIFT_D],
        demands=[{"date": "2026-12-28", "shift_code": "D", "required_count": minimum, "target_count": target}],
        availability=[{"emp_id": e, "date": "2026-12-28", "windows": FULL_DAY} for e in emps],
    )


def test_target_is_filled_when_staff_allows():
    result = solve_generate(normalized(target_request(5, 1, 3)))
    assert result["status"] == "OPTIMAL" and len(result["assignments"]) >= 3
    assert result["objective"]["D"] == 0 and result["objective"]["T"] == 0


def test_target_shortfall_is_not_infeasible():
    # 최소 1명은 채웠고 목표 3명엔 2명 모자람 -> 근무표는 나오고 T 로만 보고
    result = solve_generate(normalized(target_request(1, 1, 3)))
    assert result["status"] == "OPTIMAL" and len(result["assignments"]) == 1
    assert (result["objective"]["D"], result["objective"]["T"]) == (0, 2)


def test_minimum_shortfall_is_still_infeasible():
    result = solve_generate(normalized(target_request(1, 2, 3)))
    assert result["status"] == "INFEASIBLE"


def test_overstaff_counts_only_above_target():
    result = solve_generate(normalized(target_request(5, 1, 3)))
    assert result["objective"]["O"] == len(result["assignments"]) - 3


def test_api_rejects_target_below_minimum():
    assert client.post("/internal/v1/solve", json=target_request(2, 2, 1)).status_code == 422


# ---- 교대 회피 / 휴무 선호

def two_person_request(a_extra, b_extra=None):
    return tiny_request(
        horizon={"start_date": "2026-12-28", "end_date": "2026-12-28"},
        employees=[{"emp_id": "A"}, {"emp_id": "B"}],
        demands=[{"date": "2026-12-28", "shift_code": "D", "required_count": 1},
                 {"date": "2026-12-28", "shift_code": "E", "required_count": 1}],
        availability=[
            dict({"emp_id": "A", "date": "2026-12-28", "windows": FULL_DAY}, **a_extra),
            dict({"emp_id": "B", "date": "2026-12-28", "windows": FULL_DAY}, **(b_extra or {})),
        ],
    )


def test_avoided_shift_is_not_assigned_when_possible():
    result = solve_generate(normalized(two_person_request({"avoided_shift_codes": ["D"]})))
    assert {a["emp_id"]: a["shift_code"] for a in result["assignments"]} == {"A": "E", "B": "D"}
    assert result["objective"]["P"] == 0


def test_prefer_off_day_is_respected_when_possible():
    request = two_person_request({"prefer_off": True})
    request["employees"].append({"emp_id": "C"})
    request["availability"].append({"emp_id": "C", "date": "2026-12-28", "windows": FULL_DAY})
    result = solve_generate(normalized(request))
    assert "A" not in {a["emp_id"] for a in result["assignments"]}


def test_preferences_yield_to_minimum_staffing():
    # 둘 다 D 회피여도 D 최소 1명은 채운다 (선호보다 최소 인원이 먼저) -> 위반 1건
    result = solve_generate(normalized(two_person_request({"avoided_shift_codes": ["D"]}, {"avoided_shift_codes": ["D"]})))
    assert result["status"] == "OPTIMAL" and result["objective"]["P"] == 1


# ---- 수요 부족 해결안: 조정 가능한 휴가일만 후보

def leave_shortage_request(**overrides):
    """D 근무에 2명이 필요한데 A만 가능하다. B는 휴가, C는 근무 불가 (availability 없음)."""
    base = {
        "employees": [{"emp_id": e, "role": "STAFF"} for e in "ABC"],
        "demands": [{"date": "2026-12-28", "shift_code": "D", "required_count": 2}],
        "availability": [{"emp_id": "A", "date": "2026-12-28", "windows": FULL_DAY}],
    }
    return tiny_request(**dict(base, **overrides))


def test_shortage_suggests_leave_adjustment_only():
    request = leave_shortage_request(
        adjustable_leave=[{"emp_id": "B", "date": "2026-12-28", "windows": FULL_DAY}]
    )
    result = solve_generate(normalized(request))
    assert result["status"] == "INFEASIBLE"
    suggestion = result["suggestion"]
    assert suggestion["extra_assignments"] == [{"date": "2026-12-28", "emp_id": "B", "shift_code": "D"}]
    assert suggestion["objective"]["D"] == 0 and suggestion["shortages"] == []


def test_shortage_without_adjustable_leave_means_hiring():
    result = solve_generate(normalized(leave_shortage_request()))
    suggestion = result["suggestion"]
    assert suggestion["extra_assignments"] == []  # 근무 불가 제출(C)에는 요청하지 않는다
    assert suggestion["objective"]["D"] == 1


def test_partial_leave_counts_only_leave_hours():
    """오후 반차: 평소 가능한 오전 근무는 요청 대상이 아니고, 휴가로 막힌 근무만 요청이다."""
    morning = [{"start_minute": 420, "end_minute": 900}]
    request = leave_shortage_request(
        availability=[
            {"emp_id": "A", "date": "2026-12-28", "windows": FULL_DAY},
            {"emp_id": "B", "date": "2026-12-28", "windows": morning},
        ],
        demands=[{"date": "2026-12-28", "shift_code": "E", "required_count": 2}],
        adjustable_leave=[{"emp_id": "B", "date": "2026-12-28", "windows": FULL_DAY}],
    )
    result = solve_generate(normalized(request))
    assert result["suggestion"]["extra_assignments"] == [{"date": "2026-12-28", "emp_id": "B", "shift_code": "E"}]


def test_adjustable_leave_reference_is_validated():
    request = leave_shortage_request(adjustable_leave=[{"emp_id": "Z", "date": "2026-12-28", "windows": FULL_DAY}])
    from engine.rules.solver import SolveInputError

    try:
        solve_generate(normalized(request))
    except SolveInputError as e:
        assert "adjustable_leave[0]" in str(e.args)
    else:
        raise AssertionError("없는 직원 참조가 통과됨")
