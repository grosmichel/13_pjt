"""기록을 남기지 않는 격리 DB에서 HTTP 계약과 조율 전이를 검증한다."""

from datetime import date, datetime, time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
from django.utils import timezone
from rest_framework.test import APIClient

from . import models as m
from .services import planned_assignments
from .solver_payload import ECHO

pytestmark = pytest.mark.django_db


def sample_office():
    """API와 브라우저에서 공통으로 쓰는 하루짜리 2인 합성 근무 환경."""
    w = m.Workplace.objects.create(
        name="테스트", industry="제조", headcount=2, work_system="교대", revision=0
    )
    owner = m.User.objects.create_user(username="owner")
    m.Membership.objects.create(workplace=w, user=owner, is_active=True, role="manager")
    day = date(2027, 1, 4)
    s = m.Schedule.objects.create(
        workplace=w, start_date=day, end_date=day, status="draft"
    )
    shift = m.ShiftType.objects.create(
        workplace=w,
        code="D",
        start_time=time(6),
        end_time=time(14),
        break_minutes=60,
        break_start=time(10),
        cross_midnight=False,
    )
    m.StaffingDemand.objects.create(
        workplace=w,
        shift=shift,
        work_date=day,
        minimum_staff=1,
        target_staff=2,
        skill_requirements={},
    )
    staff, rows, prefs = [], [], []
    for i in range(2):
        user = m.User.objects.create_user(username=f"staff{i}")
        mm = m.Membership.objects.create(
            workplace=w, user=user, is_active=True, role="employee"
        )
        employee = m.Employee.objects.create(
            workplace=w,
            membership=mm,
            employee_code=str(i),
            name="비공개",
            skill_codes=[],
            is_active=True,
        )
        m.EmploymentContract.objects.create(
            employee=employee,
            weekly_minutes=2400,
            employment_type="regular",
            effective_from=day,
        )
        pref = m.WorkPreference.objects.create(
            employee=employee,
            shift=shift,
            work_date=day,
            request_type="prefer_shift",
            weight=1,
            relaxable=True,
        )
        staff.append(user)
        rows.append(
            dict(employee_id=employee.id, work_date=str(day), shift_id=shift.id)
        )
        prefs.append(pref.id)
    return w, owner, s, staff, rows, prefs


@pytest.fixture
def scenario(settings, monkeypatch):
    settings.APP_MODE = "demo"
    settings.AI_MOCK = False
    settings.AI_INTERNAL_TOKEN = "test-only"
    settings.AI_SERVER_URL = "http://127.0.0.1:8001"
    w, owner, s, staff, rows, prefs = sample_office()
    client = APIClient()
    base = f"/api/v1/workplaces/{w.id}/"

    def post(path, code=201, actor=owner, rev=0, key=None, **body):
        client.force_authenticate(actor)
        response = client.post(
            base + path + "/",
            dict(request_id=key or path, expected_revision=rev, **body),
            format="json",
        )
        assert response.status_code == code, response.content
        return response.data

    def get(path, actor=owner, code=200):
        client.force_authenticate(actor)
        res = client.get(base + path + "/")
        assert res.status_code == code, res.content
        return res.data.get("results")

    ctx = SimpleNamespace(
        post=post,
        get=get,
        w=w,
        staff=staff,
        s=s,
        rows=rows,
        prefs=prefs,
        generate=f"schedules/{s.id}/generate",
        result={},
    )

    def external(url, json, headers, timeout, allow_redirects):
        assert (
            "name" not in json["employees"][0]
            and "membership_id" not in json["employees"][0]
        )
        assert headers["Authorization"].startswith("Bearer ") and timeout == (3, 45)
        assert url.endswith("/internal/v1/solve") and not allow_redirects
        echo = {k: json[k] for k in ECHO}
        result = dict(
            echo,
            status="FEASIBLE",
            mock=False,
            solver_run=True,
            assignments=rows[:1],
            validation={"pass": True},
            relax_preference_ids=[],
        )
        result.update(ctx.result)
        return Mock(status_code=200, json=lambda: result)

    monkeypatch.setattr(requests, "post", external)
    return ctx


def test_confirm_and_scope(scenario):
    c = scenario
    v = c.post(c.generate)
    assert (
        v["finalizable"]
        and v["metrics"]["D"] == 1
        and v["assignments"][0]["minutes"] == 420
    )
    assert c.post(c.generate, 200)["id"] == v["id"]
    versions = f"schedules/{c.s.id}/versions"
    c.get(versions, c.staff[0], 403)
    confirm = f"{versions}/{v['id']}/confirm"
    c.post(confirm, 409, key=c.generate)
    c.post(confirm, 409, rev=1)
    assert c.post(confirm, 200)["status"] == "confirmed"
    assert c.post(confirm, 200)["status"] == "confirmed"
    assert len(c.get("my-schedule", c.staff[0])) == 1 and not c.get(
        "my-schedule", c.staff[1]
    )
    c.post(c.generate, 409, key="new", rev=1)
    assert (
        m.ScheduleVersion.objects.count() == 1
        and c.get(versions)[0]["status"] == "confirmed"
    )


def test_discard_version_preserves_history_and_receipt(scenario):
    c = scenario
    version = c.post(c.generate)
    versions = f"schedules/{c.s.id}/versions"
    url = f"/api/v1/workplaces/{c.w.id}/{versions}/{version['id']}/"
    client = APIClient()
    client.force_authenticate(c.staff[0])
    assert client.delete(url, {"expected_revision": 0}, format="json").status_code == 403
    client.force_authenticate(m.User.objects.get(username="owner"))
    assert client.delete(url, {"expected_revision": 1}, format="json").status_code == 409
    assert client.delete(url, {"expected_revision": 0}, format="json").status_code == 204
    assert client.delete(url, {"expected_revision": 0}, format="json").status_code == 204
    assert m.ScheduleVersion.objects.get(pk=version["id"]).status == "discarded"
    assert m.ShiftAssignment.objects.filter(version_id=version["id"]).count() == 1
    assert not c.get(versions)
    c.post(c.generate, 409)
    active = c.post(c.generate, key="replacement")
    c.post(f"{versions}/{active['id']}/confirm", 200)
    confirmed_url = f"/api/v1/workplaces/{c.w.id}/{versions}/{active['id']}/"
    assert client.delete(
        confirmed_url, {"expected_revision": 1}, format="json",
    ).status_code == 409
    assert [row["status"] for row in c.get(versions)] == ["confirmed"]


def test_personal_calendar_shows_only_own_published_assignments(scenario):
    c = scenario
    version = c.post(c.generate)
    client = APIClient()
    url = f"/api/v1/workplaces/{c.w.id}/my-calendar/?month=2027-01-01"
    client.force_authenticate(c.staff[0])
    assert client.get(url).data == {
        "assignments": [], "periods": [], "leaves": [], "shifts": [],
    }
    c.post(f"schedules/{c.s.id}/versions/{version['id']}/confirm", 200)
    result = client.get(url).json()
    assert len(result["assignments"]) == 1
    assert result["assignments"][0]["employee_id"] == c.rows[0]["employee_id"]
    assert result["shifts"][0]["start_time"] == "06:00:00"
    client.force_authenticate(c.staff[1])
    other = client.get(url).json()
    assert not other["assignments"] and not other["shifts"]
    assert other["periods"] == [{"start": "2027-01-04", "end": "2027-01-04"}]
    assert client.get(url.replace("01-01", "01-02")).status_code == 400
    assert client.get(url.replace(f"/{c.w.id}/", "/999/")).status_code == 404


def test_latest_overlapping_calendar_clears_old_assignment_on_day_off(scenario):
    c = scenario
    version = c.post(c.generate)
    c.post(f"schedules/{c.s.id}/versions/{version['id']}/confirm", 200)
    newer = m.Schedule.objects.create(
        workplace=c.w, start_date=c.s.start_date, end_date=date(2027, 1, 5), status="confirmed",
    )
    m.ScheduleVersion.objects.create(
        schedule=newer, version_number=1, status="confirmed", solver_status="FEASIBLE",
        input_snapshot={}, applied_rule_snapshot={}, metrics={},
    )
    client = APIClient()
    client.force_authenticate(c.staff[0])
    base = f"/api/v1/workplaces/{c.w.id}/"
    result = client.get(base + "my-calendar/?month=2027-01-01").json()
    assert not result["assignments"]
    assert result["periods"] == [{"start": "2027-01-04", "end": "2027-01-05"}]
    assert not client.get(base + "my-schedule/").data["results"]
    start = timezone.make_aware(datetime.combine(c.s.start_date, time(6)))
    end = timezone.make_aware(datetime.combine(c.s.start_date, time(14)))
    assert not planned_assignments(m.Employee.objects.get(pk=c.rows[0]["employee_id"]), start, end).exists()
    assert m.ShiftAssignment.objects.filter(version_id=version["id"]).exists()


def test_result_integrity(scenario):
    c = scenario
    v = c.post(c.generate)
    m.ShiftAssignment.objects.all().delete()
    c.post(f"schedules/{c.s.id}/versions/{v['id']}/confirm", 409)
    assert not m.ScheduleVersion.objects.filter(status="confirmed").exists()


@pytest.mark.parametrize(
    "invalid",
    [
        {"input_hash": "changed"},
        {"revision": False},
        {"assignments": []},
        {"assignments": [{}]},
        {"mock": True},
        {"validation": {"pass": False}},
        {"validation": {"pass": True, "violations": ["MIN_STAFF"]}},
        {"assignments": [dict(employee_id=999, shift_id=999, work_date="2027-01-04")]},
    ],
)
def test_bad_response(scenario, invalid):
    scenario.result = invalid
    scenario.post(scenario.generate, 502)
    assert not m.ScheduleVersion.objects.exists()


@pytest.mark.parametrize(
    ("failure", "code"),
    [(requests.ConnectionError, 503), (requests.Timeout, 504), (ValueError, 502)],
)
def test_network_errors(scenario, monkeypatch, failure, code):
    monkeypatch.setattr(requests, "post", Mock(side_effect=failure))
    scenario.post(scenario.generate, code)
    assert not m.ScheduleVersion.objects.exists()


def test_stale_after_calculation(scenario, monkeypatch):
    original = requests.post

    def race(*args, **kwargs):
        m.Workplace.objects.filter(pk=scenario.w.pk).update(revision=1)
        return original(*args, **kwargs)

    monkeypatch.setattr(requests, "post", race)
    scenario.post(scenario.generate, 409)
    assert not m.ScheduleVersion.objects.exists()


def test_unknown_is_not_infeasible(scenario):
    c = scenario
    c.result = dict(status="UNKNOWN", assignments=[], validation={"pass": False})
    v = c.post(c.generate)
    assert v["status"] == "failed" and v["solver_status"] == "UNKNOWN"
    c.post("adjustments", 409, event_type="initial", base_version_id=v["id"])


def test_mock_and_law_block(scenario, settings):
    c = scenario
    settings.AI_MOCK = True
    v = c.post(c.generate)
    assert v["mock"] and not v["finalizable"] and not v["assignments"]
    c.post(f"schedules/{c.s.id}/versions/{v['id']}/confirm", 409)
    settings.APP_MODE = "production"
    c.post(c.generate, 409, key="prod")


def request_proposal(c):
    v = c.post(c.generate)
    c.post(f"schedules/{c.s.id}/versions/{v['id']}/confirm", 200)
    a = c.post(
        "adjustments",
        rev=1,
        base_version_id=v["id"],
        event_type="absence",
        event_parameters={
            "employee_id": c.rows[0]["employee_id"],
            "work_date": c.rows[0]["work_date"],
        },
    )
    url = f"adjustments/{a['id']}"
    candidate = dict(assignments=c.rows[1:], relax_preference_ids=[])
    c.result = dict(
        proposals=[candidate, dict(candidate, relax_preference_ids=c.prefs)]
    )
    option = c.post(url + "/calculate", rev=1)["proposals"][0]
    assert option["changed_assignments"] == 2
    route = url + f"/proposals/{option['id']}"
    c.post(route + "/select", 200, rev=1)
    return route, option["proposal_hash"]


@pytest.mark.parametrize(("engine_status", "outcome"), [
    ("OPTIMAL", "unchanged"), ("INFEASIBLE", "infeasible"), ("UNKNOWN", "undetermined"),
])
def test_repair_reports_calculation_without_fabricating_a_proposal(
    scenario, settings, monkeypatch, engine_status, outcome,
):
    c = scenario
    version = c.post(c.generate)
    c.post(f"schedules/{c.s.id}/versions/{version['id']}/confirm", 200)
    adjustment = c.post("adjustments", rev=1, base_version_id=version["id"], event_type="repair")
    settings.AI_CONTRACT = "engine"
    row = c.rows[0]
    response = {
        "status": engine_status, "mode": "REPAIR", "demo_only": True,
        "assignments": [
            {"emp_id": str(row["employee_id"]), "date": row["work_date"], "shift_code": "D"},
        ] if engine_status == "OPTIMAL" else [],
        "conflicts": [{"message": "최소 인원 부족"}] if engine_status == "INFEASIBLE" else [],
    }
    monkeypatch.setattr("requests.Session.post", Mock(return_value=Mock(
        status_code=200, json=lambda: response,
    )))
    result = c.post(f"adjustments/{adjustment['id']}/calculate", 200, rev=1)
    assert result["calculation"]["outcome"] == outcome
    assert result["calculation"]["reasons"] == (["최소 인원 부족"] if outcome == "infeasible" else [])
    assert result["status"] == "pending" and not result["proposals"]
    assert m.ScheduleVersion.objects.get(pk=version["id"]).status == "confirmed"


def test_repair_requires_all_consents(scenario):
    c = scenario
    url, h = request_proposal(c)
    c.post(url + "/consent", 409, c.staff[0], decision="accepted", proposal_hash="bad")
    c.post(url + "/consent", 200, c.staff[0], decision="accepted", proposal_hash=h)
    c.post(url + "/finalize", 409, rev=1, proposal_hash=h)
    assert len(c.get("my-consents", c.staff[1])[0]["changes"]) == 1
    c.post(url + "/consent", 200, c.staff[1], decision="accepted", proposal_hash=h)
    c.result = dict(assignments=c.rows[1:])
    assert c.post(url + "/finalize", rev=1, proposal_hash=h)["status"] == "finalized"
    assert list(
        m.ScheduleVersion.objects.order_by("id").values_list("status", flat=True)
    ) == ["superseded", "confirmed"]


def test_reject_invalidates(scenario):
    c = scenario
    url, h = request_proposal(c)
    c.post(url + "/consent", 200, c.staff[0], decision="rejected", proposal_hash=h)
    c.post(url + "/finalize", 409, rev=1, proposal_hash=h)
    assert m.AdjustmentProposal.objects.filter(status="invalidated").count() == 1


def test_changed_condition_requires_new_consent(scenario):
    c = scenario
    url, h = request_proposal(c)
    for actor in c.staff:
        c.post(url + "/consent", 200, actor, decision="accepted", proposal_hash=h)
    c.result = dict(assignments=c.rows[1:], relax_preference_ids=c.prefs[:1])
    revised = c.post(url + "/finalize", rev=1, proposal_hash=h)
    assert (
        revised["status"] == "proposed"
        and revised["proposals"][-1]["proposal_hash"] != h
    )
    assert m.ScheduleVersion.objects.count() == 1


def test_manual_history_integrity(scenario):
    c = scenario
    previous = dict(c.rows[0], work_date="2027-01-03")
    c.post(c.generate, 400, historical_assignments=[previous])
    m.EmploymentContract.objects.update(effective_from=date(2026, 12, 1))
    for rows in (
        [previous, previous],
        [dict(previous, employee_id=-1)],
        c.rows,
        [dict(previous, shift_id=-1)],
    ):
        c.post(c.generate, 400, historical_assignments=rows)
    v = c.post(c.generate, historical_assignments=[previous])
    assert m.ScheduleVersion.objects.get().input_snapshot["historical_assignments"] == [
        previous
    ]
    assert (
        c.post(f"schedules/{c.s.id}/versions/{v['id']}/confirm", 200)["status"]
        == "confirmed"
    )


@pytest.mark.parametrize(
    "issue", ["too_many", "failed_check", "contradiction", "bad_validation"]
)
def test_proposal_contract_rejection(scenario, issue):
    c = scenario
    c.result = dict(status="INFEASIBLE", assignments=[], validation={"pass": False})
    v = c.post(c.generate)
    request = c.post("adjustments", event_type="initial", base_version_id=v["id"])
    first = dict(assignments=c.rows[:1], relax_preference_ids=c.prefs[:1])
    second = dict(assignments=c.rows[1:], relax_preference_ids=c.prefs[1:])
    proposals = [first, second]
    if issue == "too_many":
        proposals.append(dict(assignments=c.rows, relax_preference_ids=c.prefs))
    elif issue == "failed_check":
        second["validation"] = {"pass": False}
    elif issue == "contradiction":
        second["validation"] = {"pass": True, "violations": ["MIN_STAFF"]}
    else:
        second["validation"] = "true"
    c.result = dict(proposals=proposals, assignments=[])
    c.post(f"adjustments/{request['id']}/calculate", 502)
    assert not m.AdjustmentProposal.objects.exists()
    assert m.AdjustmentRequest.objects.get().status == "pending"


def test_leave_ledger_integrity(scenario):
    from datetime import datetime, timedelta
    from django.utils import timezone
    from django.db import transaction
    from .solver import verify_leave_ledger
    from .common import Conflict

    employee = m.Employee.objects.get(pk=scenario.rows[0]["employee_id"])
    start = timezone.make_aware(datetime(2027, 1, 4, 6))
    leave = m.LeaveRequest.objects.create(
        employee=employee,
        start_at=start,
        end_at=start + timedelta(hours=8),
        requested_minutes=420,
        leave_type="annual",
        status="approved",
    )
    grant = m.LeaveGrant.objects.create(
        employee=employee,
        granted_minutes=840,
        granted_date=start.date(),
        expiry_date=start.date() + timedelta(days=30),
    )
    with transaction.atomic():
        with pytest.raises(Conflict):
            verify_leave_ledger(leave)
        entry = m.LeaveTransaction.objects.create(
            grant=grant, request=leave, amount_minutes=-420, transaction_type="use"
        )
        verify_leave_ledger(leave)
        verify_leave_ledger(leave)
        assert m.LeaveTransaction.objects.filter(request=leave).count() == 1
        entry.amount_minutes = -421
        entry.save(update_fields=["amount_minutes"])
        with pytest.raises(Conflict):
            verify_leave_ledger(leave)
