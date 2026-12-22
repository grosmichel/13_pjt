from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from . import models as m
from .solver_payload import digest
from .test_solver import sample_office

pytestmark = pytest.mark.django_db


def test_failed_engine_suggestion_review_is_saved_without_changing_assignments(monkeypatch):
    workplace, owner, schedule, _, assignments, _ = sample_office()
    expected = {"summary": "해결안을 확인했습니다.", "findings": [], "recommendations": []}
    review = Mock(return_value=expected.copy())
    monkeypatch.setattr("planner.solver.review_engine_schedule", review)
    suggestion = {"assignments": assignments, "remaining_shortages": []}
    version = m.ScheduleVersion.objects.create(
        schedule=schedule, version_number=1, status="failed", solver_status="INFEASIBLE",
        input_snapshot={"saved": True}, applied_rule_snapshot={},
        metrics={"solver_contract": "engine", "result_hash": digest([]), "suggestion": suggestion},
    )
    client = APIClient()
    client.force_authenticate(owner)
    url = f"/api/v1/workplaces/{workplace.pk}/schedules/{schedule.pk}/versions/{version.pk}/review/"
    response = client.post(url, {}, format="json")
    assert response.status_code == 200, response.data
    version.refresh_from_db()
    assert version.metrics["llm_review"] == response.data
    assert version.metrics["llm_review"]["target"] == "suggestion"
    assert version.status == "failed" and not version.shiftassignment_set.exists()
    review.assert_called_once_with(
        {"saved": True}, assignments, {"conflicts": [], "suggestion": suggestion},
    )


def test_engine_generate_saves_preview_with_distinct_target(settings, monkeypatch):
    settings.AI_MOCK = False
    settings.AI_CONTRACT = "engine"
    settings.AI_SERVER_URL = "http://127.0.0.1:8001"
    settings.AI_INTERNAL_TOKEN = ""
    w, owner, schedule, _, rows, _ = sample_office()
    m.WorkPreference.objects.all().delete()
    for kind, parameters in (("MIN_REST", {"minutes": 660}), ("MAX_CONSECUTIVE_DAYS", {"days": 6})):
        m.ConstraintRule.objects.create(
            workplace=w, rule_type=kind, parameters=parameters,
            priority="hard", relaxable=False, status="demo_only",
        )
    client = APIClient()
    client.force_authenticate(owner)
    base = f"/api/v1/workplaces/{w.pk}/schedules/{schedule.pk}/"
    body = {"expected_revision": 0, "request_id": "engine-test"}
    post = Mock()
    monkeypatch.setattr("requests.Session.post", post)
    m.LeaveRequest.objects.create(
        employee_id=rows[0]["employee_id"],
        start_at=timezone.make_aware(datetime.fromisoformat("2027-01-04T06:00")),
        end_at=timezone.make_aware(datetime.fromisoformat("2027-01-04T14:00")),
        requested_minutes=420, leave_type="annual", status="approved",
    )
    answer = {
        "mode": "GENERATE", "demo_only": True, "status": "OPTIMAL",
        "assignments": [
            {"emp_id": str(rows[1]["employee_id"]), "date": rows[1]["work_date"], "shift_code": "D"}
        ],
    }
    post.return_value = Mock(status_code=200, json=lambda: answer)
    response = client.post(base + "generate/", body, format="json")
    assert response.status_code == 201, response.data
    assert response.data["metrics"]["solver_contract"] == "engine"
    assert response.data["finalizable"]
    assert m.ShiftAssignment.objects.count() == 1
    sent = post.call_args.kwargs["json"]
    assert sent["demands"][0]["required_count"] == 1
    employee_windows = next(item["windows"] for item in sent["availability"]
                            if item["emp_id"] == str(rows[0]["employee_id"]))
    assert employee_windows == [
        {"start_minute": 0, "end_minute": 360},
        {"start_minute": 840, "end_minute": 1440},
    ]
    assert not any("name" in e for e in sent["employees"])
    response = client.post(base + f"versions/{response.data['id']}/confirm/", {
        "expected_revision": 0, "request_id": "engine-confirm",
    }, format="json")
    assert response.status_code == 200
    assert m.ScheduleVersion.objects.get().status == "confirmed"


def test_confirmed_history_is_visible_to_the_workplace_manager():
    workplace, manager, schedule, staff, rows, _ = sample_office()
    day = schedule.start_date - timedelta(days=1)
    previous = m.Schedule.objects.create(
        workplace=workplace, start_date=day, end_date=day, status="confirmed",
    )
    version = m.ScheduleVersion.objects.create(
        schedule=previous, version_number=1, status="confirmed",
        solver_status="FEASIBLE", input_snapshot={}, metrics={}, applied_rule_snapshot={},
    )
    m.ShiftAssignment.objects.create(
        version=version, employee_id=rows[0]["employee_id"],
        shift_id=rows[0]["shift_id"], work_date=day, is_locked=False,
    )
    client = APIClient()
    location = f"/api/v1/workplaces/{workplace.pk}/schedules/{schedule.pk}/planning-history/"
    client.force_authenticate(staff[0])
    assert client.get(location).status_code == 403
    client.force_authenticate(manager)
    response = client.get(location)
    assert response.status_code == 200
    assert response.data["assignments"] == [
        {"employee_id": rows[0]["employee_id"], "work_date": day}
    ]


def test_engine_diagnostics_are_bound_to_demand_and_are_read_only(settings, monkeypatch):
    settings.AI_MOCK = False
    settings.AI_CONTRACT = "engine"
    settings.AI_SERVER_URL = "http://127.0.0.1:8001"
    workplace, owner, schedule, _, rows, _ = sample_office()
    m.WorkPreference.objects.all().delete()
    m.StaffingDemand.objects.update(target_staff=1)
    for kind, parameters in (("MIN_REST", {"minutes": 660}), ("MAX_CONSECUTIVE_DAYS", {"days": 6})):
        m.ConstraintRule.objects.create(
            workplace=workplace, rule_type=kind, parameters=parameters,
            priority="hard", relaxable=False, status="demo_only",
        )
    shortage = {
        "date": rows[0]["work_date"], "shift_code": "D",
        "required_count": 1, "assigned_count": 0, "missing_count": 1, "missing_role": "",
    }
    answer = {
        "mode": "GENERATE", "demo_only": True, "status": "INFEASIBLE",
        "assignments": [], "shortages": [shortage],
        "suggestion": {"status": "FEASIBLE", "extra_assignments": [
            {"emp_id": str(rows[0]["employee_id"]), "date": shortage["date"], "shift_code": "D"},
        ]},
    }
    monkeypatch.setattr("requests.Session.post", Mock(return_value=Mock(
        status_code=200, json=lambda: answer,
    )))
    client = APIClient()
    client.force_authenticate(owner)
    url = f"/api/v1/workplaces/{workplace.pk}/schedules/{schedule.pk}/generate/"
    response = client.post(url, {"expected_revision": 0, "request_id": "diagnostics"}, format="json")
    assert response.status_code == 201, response.data
    assert response.data["status"] == "failed" and not response.data["finalizable"]
    assert response.data["metrics"]["engine_diagnostics"] == {
        "shortages": [{
            "work_date": shortage["date"], "shift_id": rows[0]["shift_id"],
            "required": 1, "assigned": 0, "missing": 1,
        }],
        "suggestion_counts": {"released_assignments": 0, "extra_assignments": 1, "shift_adjustments": 0},
    }
    shortage["missing_count"] = 2
    malformed = client.post(url, {"expected_revision": 0, "request_id": "bad-diagnostics"}, format="json")
    assert malformed.status_code == 502
    assert m.ScheduleVersion.objects.count() == 1
    assert not m.ShiftAssignment.objects.exists() and not m.AdjustmentProposal.objects.exists()
