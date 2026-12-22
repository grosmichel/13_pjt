"""휴가 API의 장부·권한·멱등성 회귀 검사."""

from datetime import date, time
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from .models import (
    Employee,
    EmploymentContract,
    LeaveGrant,
    LeaveRequest,
    LeaveReview,
    LeaveTransaction,
    Membership,
    Schedule,
    ScheduleVersion,
    ShiftAssignment,
    ShiftType,
    StaffingDemand,
    User,
    Workplace,
)

pytestmark = pytest.mark.django_db
DAY = date(2027, 1, 6)


@pytest.fixture
def office():
    site = Workplace.objects.create(
        name="테스트", industry="IT", work_system="D", revision=0, headcount=1
    )
    clients = []
    for role in ("manager", "employee", "outsider"):
        user = User.objects.create_user(username=role)
        client = APIClient()
        client.force_authenticate(user=user)
        clients.append(client)
        if role != "outsider":
            membership = Membership.objects.create(
                workplace=site, role=role, user=user, is_active=True
            )
    employee = Employee.objects.create(
        workplace=site,
        membership=membership,
        employee_code="E",
        name="예시",
        skill_codes=[],
        is_active=True,
    )
    EmploymentContract.objects.create(
        employee=employee,
        weekly_minutes=2400,
        employment_type="regular",
        effective_from=DAY,
    )
    schedule = Schedule.objects.create(
        workplace=site, start_date=DAY, end_date=DAY, status="confirmed"
    )
    version = ScheduleVersion.objects.create(
        schedule=schedule,
        version_number=1,
        solver_status="FEASIBLE",
        status="confirmed",
        input_snapshot={},
        metrics={},
        applied_rule_snapshot={},
    )
    shift = ShiftType.objects.create(
        workplace=site,
        code="D",
        start_time=time(8),
        end_time=time(17),
        break_minutes=60,
        break_start=time(12),
        cross_midnight=False,
    )
    StaffingDemand.objects.create(
        workplace=site,
        shift=shift,
        work_date=DAY,
        minimum_staff=1,
        target_staff=2,
        skill_requirements={},
    )
    ShiftAssignment.objects.create(
        version=version, employee=employee, shift=shift, work_date=DAY, is_locked=False
    )
    return SimpleNamespace(
        site=site,
        employee=employee,
        schedule=schedule,
        version=version,
        shift=shift,
        manager=clients[0],
        staff=clients[1],
        outsider=clients[2],
        url=f"/api/v1/workplaces/{site.pk}/",
    )


def submit(office, start="2027-01-06T08:00", end="2027-01-06T17:00", rev=0):
    return office.staff.post(
        office.url + "leaves/",
        dict(start_at=start, end_at=end, leave_type="annual", expected_revision=rev),
        format="json",
    )


def grant(office, amount=960, start=DAY, end=DAY):
    return LeaveGrant.objects.create(
        employee=office.employee,
        granted_minutes=amount,
        granted_date=start,
        expiry_date=end,
    )


def review(office, action, rev=1, key=None, reason="", client=None):
    leave = LeaveRequest.objects.first()
    return (client or office.manager).post(
        f"{office.url}leaves/{leave.pk}/{action}/",
        dict(request_id=key or action, expected_revision=rev, reason=reason),
        format="json",
    )


def test_approval_and_reversal_are_idempotent(office):
    grant(office)
    response = submit(office)
    assert response.status_code == 201
    assert response.data["requested_minutes"] == 480
    assert submit(office, rev=1).status_code == 409
    impact = review(office, "analyze")
    assert impact.data["analysis"]["shortage"] == 1
    assert impact.data["status"] == "pending"
    assert review(office, "approve", rev=0).status_code == 409
    first = review(office, "approve")
    assert first.data["balance_minutes"] == 480
    assert review(office, "approve").data == first.data
    assert review(office, "approve", key="other", rev=2).status_code == 409
    assert (
        review(office, "cancel", rev=2, key="approve", reason="중복").status_code == 409
    )
    assert LeaveTransaction.objects.count() == 1
    office.schedule.refresh_from_db()
    assert office.schedule.status == "needs_repair"
    assert ScheduleVersion.objects.get().status == "confirmed"
    assert review(office, "cancel", rev=2).status_code == 400
    for _ in range(2):
        assert (
            review(office, "cancel", rev=2, reason="취소").data["balance_minutes"]
            == 960
        )
    assert LeaveTransaction.objects.count() == 2
    assert LeaveReview.objects.count() == 3
    assert (
        office.staff.get(office.url + "leaves/").data["results"][0]["reason"] == "취소"
    )
    row = office.staff.get(office.url + "leave-grants/").data["results"][0]
    assert row["balance_minutes"] == 960 and len(row["transactions"]) == 2


def test_expiry_order_and_split(office):
    late = grant(office, 480, end=date(2027, 2, 1))
    early = grant(office, 240)
    submit(office)
    assert review(office, "approve").status_code == 200
    assert list(
        LeaveTransaction.objects.order_by("id").values_list(
            "grant_id", "amount_minutes"
        )
    ) == [(early.pk, -240), (late.pk, -240)]
    review(office, "cancel", rev=2, reason="복구")
    assert sorted(
        LeaveTransaction.objects.values_list("amount_minutes", flat=True)
    ) == [-240, -240, 240, 240]


def test_expired_and_short_balance(office):
    yesterday = date(2027, 1, 5)
    grant(office, 480, yesterday, yesterday)
    grant(office, 479)
    submit(office)
    assert review(office, "approve").status_code == 409
    assert not LeaveTransaction.objects.exists()
    assert LeaveRequest.objects.get().status == "pending"
    assert Workplace.objects.get().revision == 1


def test_permissions_and_rejection(office):
    post = dict(
        employee_id=office.employee.pk,
        granted_minutes=600,
        granted_date=str(DAY),
        expiry_date=str(DAY),
        expected_revision=0,
    )
    assert office.outsider.get(office.url + "leaves/").status_code == 404
    assert (
        office.staff.post(office.url + "leave-grants/", post, format="json").status_code
        == 403
    )
    assert (
        office.manager.post(
            office.url + "leave-grants/", post, format="json"
        ).status_code
        == 201
    )
    submit(office, rev=1)
    assert review(office, "approve", rev=2, client=office.staff).status_code == 403
    assert review(office, "reject", rev=2).status_code == 400
    assert review(office, "reject", rev=2, reason="일정 확인").status_code == 200
    assert not LeaveTransaction.objects.exists()
    assert LeaveRequest.objects.get().status == "rejected"


def test_missing_basis_and_partial_minutes(office):
    assert submit(office, "2027-01-06T12:00", "2027-01-06T13:00").status_code == 409
    assert (
        submit(office, "2027-01-06T12:30", "2027-01-06T14:00").data["requested_minutes"]
        == 60
    )


def test_rollback_on_review_failure(office, monkeypatch):
    grant(office)
    submit(office)

    def fail(*args, **kwargs):
        raise RuntimeError("검토 저장 실패")

    monkeypatch.setattr(LeaveReview, "save", fail)
    with pytest.raises(RuntimeError):
        review(office, "approve")
    assert not LeaveTransaction.objects.exists()
    assert LeaveRequest.objects.get().status == "pending"
    assert Schedule.objects.get().status == "confirmed"
    assert Workplace.objects.get().revision == 1


def test_overnight_grants_by_calendar_day(office):
    shift = office.shift
    shift.start_time, shift.end_time = time(22), time(6)
    shift.break_start, shift.cross_midnight = time(2), True
    shift.save()
    next_day = date(2027, 1, 7)
    grant(office, 480)
    grant(office, 300, next_day, next_day)
    assert (
        submit(office, "2027-01-06T22:00", "2027-01-07T06:00").data["requested_minutes"]
        == 420
    )
    assert review(office, "approve").status_code == 200
    assert list(
        LeaveTransaction.objects.order_by("id").values_list("amount_minutes", flat=True)
    ) == [-120, -300]


def test_demo_witness_only_in_demo(office, settings):
    ScheduleVersion.objects.update(
        status="draft",
        solver_status="NOT_RUN",
        input_snapshot={"data_origin": "synthetic"},
    )
    settings.APP_MODE = "production"
    assert submit(office).status_code == 409
    settings.APP_MODE = "demo"
    assert submit(office).status_code == 201
    assert review(office, "analyze").data["analysis"]["basis"] == "demo"


def test_withdraw_pending_only(office):
    submit(office)
    assert (
        review(office, "cancel", client=office.staff, reason="철회").status_code == 200
    )
    assert LeaveRequest.objects.get().status == "cancelled"
    assert not LeaveTransaction.objects.exists()


def test_cannot_cancel_approved_as_employee(office):
    grant(office)
    submit(office)
    review(office, "approve")
    response = review(office, "cancel", rev=2, client=office.staff, reason="철회")
    assert response.status_code == 403
    assert LeaveTransaction.objects.count() == 1


def test_adjustment_cancellation_restores_approved_leave_balance(office):
    from django.db import transaction
    from .services import cancel_for_adjustment, remaining

    allowance = grant(office)
    assert submit(office).status_code == 201
    assert review(office, "approve").status_code == 200
    leave = LeaveRequest.objects.get()
    reviewer = User.objects.get(username="manager")
    adjustment = SimpleNamespace(pk=1, base_version=office.version)
    proposal = SimpleNamespace(pk=1, metrics={"leave_request_ids": [leave.pk]})
    with transaction.atomic():
        cancel_for_adjustment(adjustment, proposal, reviewer, office.site.revision, {"key": "adjust"})
    leave.refresh_from_db()
    assert leave.status == "cancelled"
    assert remaining(allowance) == allowance.granted_minutes
    assert LeaveReview.objects.filter(request=leave, stage="cancel").exists()


def test_pending_scenarios_are_separate(office, settings, monkeypatch):
    from . import solver_payload

    settings.AI_MOCK = False
    submit(office)
    employee = Employee.objects.create(
        workplace=office.site,
        name="두번째",
        employee_code="E2",
        is_active=True,
        skill_codes=[],
    )
    EmploymentContract.objects.create(
        employee=employee,
        weekly_minutes=2400,
        employment_type="regular",
        effective_from=DAY,
    )
    first = LeaveRequest.objects.get()
    LeaveRequest.objects.create(
        employee=employee,
        start_at=first.start_at,
        end_at=first.end_at,
        requested_minutes=480,
        status="pending",
        leave_type="annual",
    )
    ShiftAssignment.objects.create(
        employee=employee,
        shift=office.shift,
        version=office.version,
        is_locked=False,
        work_date=DAY,
    )
    seen = {}

    def fake(data):
        assert data["mode"] == "LEAVE_CHECK"
        assert all("name" not in item for item in data["employees"])
        seen[data["event"]["parameters"]["scenario"]] = len(data["approved_leave"])
        return {"status": "UNKNOWN", "assignments": []}

    monkeypatch.setattr(solver_payload, "solve", fake)
    response = review(office, "analyze")
    assert response.status_code == 200
    assert response.data["analysis"]["shortage"] == 0
    assert response.data["analysis"]["combined_shortage"] == 1
    assert seen == {"individual": 1, "combined": 2}
    assert not LeaveTransaction.objects.exists()
    assert LeaveRequest.objects.filter(status="pending").count() == 2
    assert Workplace.objects.get().revision == 1


def test_another_employee_cannot_view_or_modify(office):
    other = User.objects.create_user(username="coworker")
    link = Membership.objects.create(
        workplace=office.site, user=other, role="employee", is_active=True
    )
    Employee.objects.create(
        workplace=office.site,
        name="동료",
        employee_code="E9",
        skill_codes=[],
        is_active=True,
        membership=link,
    )
    client = APIClient()
    client.force_authenticate(user=other)
    grant(office)
    assert submit(office).status_code == 201
    assert client.get(office.url + "leaves/").data["count"] == 0
    assert client.get(office.url + "leave-grants/").data["count"] == 0
    assert (
        review(office, "cancel", client=client, reason="무단 철회").status_code == 404
    )
    assert LeaveRequest.objects.get().status == "pending"
    assert Workplace.objects.get().revision == 1
    assert (
        client.post(
            office.url + "leaves/",
            {
                "employee_id": office.employee.pk,
                "requested_minutes": 100,
                "start_at": "2027-01-06T08:00",
                "end_at": "2027-01-06T17:00",
                "leave_type": "annual",
                "expected_revision": 1,
            },
            format="json",
        ).status_code
        == 400
    )


def test_change_during_analysis_rolls_back_review(office, monkeypatch):
    from . import leaves

    submit(office)

    def stale(*args):
        Workplace.objects.filter(pk=office.site.pk).update(revision=2)
        return {"status": "NOT_RUN"}

    monkeypatch.setattr(leaves, "simulate_pending", stale)
    assert review(office, "analyze").status_code == 409
    assert not LeaveReview.objects.exists()
    assert not LeaveTransaction.objects.exists()


def test_unplanned_span_is_not_approved_on_one_day_basis(office):
    response = submit(office, end="2027-02-10T17:00")
    assert response.status_code == 409
    assert not LeaveRequest.objects.exists()
    assert Workplace.objects.get().revision == 0
