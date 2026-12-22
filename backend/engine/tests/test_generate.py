"""GENERATE 모드 계약 테스트. 실행: python -m pytest engine -q"""
import copy
import json
from datetime import date
from operator import itemgetter
from pathlib import Path

import pytest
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


@pytest.mark.parametrize("mode", ["REPAIR", "LEAVE_CHECK"])
def test_api_recalculation_preserves_feasible_baseline(mode):
    assignment = {"emp_id": "A", "date": "2026-12-28", "shift_code": "D"}
    res = client.post("/internal/v1/solve", json=tiny_request(
        mode=mode, baseline=[assignment],
        demands=[{"date": assignment["date"], "shift_code": "D", "required_count": 1}],
        availability=[{"emp_id": "A", "date": assignment["date"], "windows": FULL_DAY}],
    ))
    assert res.status_code == 200
    result = res.json()
    assert result["mode"] == mode and result["status"] in ("OPTIMAL", "FEASIBLE")
    assert [{key: row[key] for key in assignment} for row in result["assignments"]] == [assignment]


@pytest.mark.parametrize("mode", ["REPAIR", "LEAVE_CHECK"])
def test_api_recalculation_moves_assignment_when_worker_is_unavailable(mode):
    day = "2026-12-28"
    res = client.post("/internal/v1/solve", json=tiny_request(
        mode=mode,
        employees=[{"emp_id": emp_id, "role": "STAFF"} for emp_id in ("A", "B")],
        baseline=[{"emp_id": "A", "date": day, "shift_code": "D"}],
        demands=[{"date": day, "shift_code": "D", "required_count": 1}],
        availability=[{"emp_id": "B", "date": day, "windows": FULL_DAY}],
    ))
    assert res.status_code == 200
    result = res.json()
    assert result["status"] in ("OPTIMAL", "FEASIBLE")
    assert [(row["emp_id"], row["date"], row["shift_code"]) for row in result["assignments"]] == [
        ("B", day, "D"),
    ]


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
