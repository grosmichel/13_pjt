"""AI_CONTRACT=engine: 웹 스냅샷을 팀장 FastAPI 엔진 형식으로 변환해 실제 엔진(in-process)으로 계산한다."""

from datetime import date, time, timedelta
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from engine.api.main import app

from . import models as m
from .common import Conflict
from .solver_payload import BadResponse, payload, solve

pytestmark = pytest.mark.django_db
START = date(2027, 1, 4)


@pytest.fixture
def engine(settings, monkeypatch):
    settings.AI_MOCK = False
    settings.AI_CONTRACT = "engine"
    settings.AI_INTERNAL_TOKEN = "test-token"
    client = TestClient(app)
    sent = []

    def post(url, json, **kwargs):
        sent.append(json)
        return client.post("/internal/v1/solve", json=json)

    monkeypatch.setattr("planner.solver_payload.requests.post", post)
    return sent


@pytest.fixture
def schedule():
    w = m.Workplace.objects.create(
        name="엔진", industry="test", headcount=6, work_system="2교대", revision=0
    )
    shifts = [
        m.ShiftType.objects.create(
            workplace=w, code=code, start_time=s, end_time=e,
            break_minutes=60, break_start=b, cross_midnight=False,
        )
        for code, s, e, b in [
            ("D", time(9), time(18), time(12)),
            ("E", time(13), time(22), time(17)),
        ]
    ]
    for i in range(6):
        e = m.Employee.objects.create(
            workplace=w, employee_code=f"E{i}", name=f"직원{i}",
            skill_codes=["general"], is_active=True,
        )
        m.EmploymentContract.objects.create(
            employee=e, weekly_minutes=2400, employment_type="full_time",
            effective_from=date(2027, 1, 1),
        )
    for d in range(7):
        for s in shifts:
            m.StaffingDemand.objects.create(
                workplace=w, shift=s, work_date=START + timedelta(d),
                minimum_staff=2, target_staff=2, skill_requirements={},
            )
    for kind, args in [
        ("ONE_SHIFT_PER_DAY", {"max": 1}),
        ("DAILY_MAX", {"minutes": 480}),
        ("MIN_REST", {"minutes": 660}),
        ("MAX_CONSECUTIVE_DAYS", {"days": 6}),
        ("MIN_STAFF", {}),
    ]:
        m.ConstraintRule.objects.create(
            workplace=w, rule_type=kind, parameters=args,
            priority="hard", relaxable=False, status="demo_only",
        )
    return m.Schedule.objects.create(
        workplace=w, start_date=START, end_date=START + timedelta(6), status="draft"
    )


def test_generate_through_real_engine(engine, schedule):
    data = payload(schedule, 0, "k1")
    result = solve(data)
    assert result["status"] in ("OPTIMAL", "FEASIBLE")
    assert result["mock"] is False and result["solver_run"] is True
    assert result["validation"] == {"pass": True, "violations": []}
    assert result["request_id"] == "k1" and result["input_hash"] == data["input_hash"]
    # 7일 x 2교대 모두 최소 2명 (엔진은 공평성을 위해 목표를 넘겨 배정할 수 있다)
    counts = {}
    for a in result["assignments"]:
        key = (a["work_date"], a["shift_id"])
        counts[key] = counts.get(key, 0) + 1
    assert len(counts) == 14 and min(counts.values()) >= 2
    sent = engine[0]
    assert sent["rules"]["min_rest_minutes"] == 660
    assert sent["rules"]["max_daily_minutes"] == 480
    assert sent["shifts"][0] == {
        "code": "D", "start_minute": 540, "end_minute": 1080, "break_minutes": 60
    }
    assert {e["max_weekly_minutes"] for e in sent["employees"]} == {2400}


def test_unavailable_day_is_not_assigned(engine, schedule):
    e = m.Employee.objects.filter(workplace=schedule.workplace).first()
    m.WorkPreference.objects.create(
        employee=e, work_date=START, request_type="unavailable_day",
        weight=0, relaxable=False,
    )
    result = solve(payload(schedule, 0, "k2"))
    assert result["status"] in ("OPTIMAL", "FEASIBLE")
    assert not [
        a for a in result["assignments"]
        if a["employee_id"] == e.id and a["work_date"] == START.isoformat()
    ]
    assert START.isoformat() not in {
        a["date"] for a in engine[0]["availability"] if a["emp_id"] == str(e.id)
    }


def test_staff_shortage_is_infeasible_without_assignments(engine, schedule):
    # 직원 2명만 남기면 하드 제약 안에서 수요를 못 채워 엔진이 INFEASIBLE(DEMAND_SHORTAGE)을 준다.
    m.Employee.objects.filter(workplace=schedule.workplace).exclude(
        employee_code__in=["E0", "E1"]
    ).update(is_active=False)
    result = solve(payload(schedule, 0, "k3"))
    assert result["status"] == "INFEASIBLE"
    assert result["assignments"] == [] and result["validation"] == {"pass": False}
    assert result["conflicts"] and result["engine"]["shortages"]


def test_non_generate_operation_is_blocked(engine, schedule):
    data = dict(payload(schedule, 0, "k4"), operation="calculate")
    with pytest.raises(Conflict):
        solve(data)
    assert engine == []


def test_engine_error_status_is_bad_response(engine, schedule, monkeypatch):
    monkeypatch.setattr(
        "planner.solver_payload.requests.post",
        Mock(return_value=Mock(status_code=422)),
    )
    with pytest.raises(BadResponse, match="422"):
        solve(payload(schedule, 0, "k5"))
