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

def test_shortage_is_reported_not_infeasible():
    request = tiny_request(
        demands=[{"date": "2026-12-28", "shift_code": "D", "required_count": 2, "required_role": "MANAGER"}],
        availability=[{"emp_id": "A", "date": "2026-12-28", "windows": FULL_DAY}],
    )
    result = solve_generate(normalized(request))
    assert result["status"] == "OPTIMAL"
    assert result["objective"]["D"] == 2  # 인원 1명 부족 + 매니저 부재 1
    assert result["shortages"][0]["missing_role"] == "MANAGER"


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
    assert len(result["assignments"]) == 1  # E(22:00 종료) -> D(07:00 시작) 휴식 540분 < 660분
    assert result["objective"]["D"] == 1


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
