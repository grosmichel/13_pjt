"""검증된 초안 및 대기 휴가 조율. 엔진 응답은 test_solver의 HTTP 대역을 쓴다."""

import pytest
from rest_framework.test import APIClient

from . import models as m
from .test_solver import scenario

pytestmark = pytest.mark.django_db


def apply(c, provisional=True, revision=0, expected=201, **fields):
    client = APIClient()
    client.force_authenticate(c.staff[0])
    row = c.rows[0]
    data = dict(
        start_at="2027-01-04T06:00",
        end_at="2027-01-04T14:00",
        leave_type="annual",
        expected_revision=revision,
    )
    if provisional:
        data["provisional_shifts"] = [
            dict(work_date=row["work_date"], shift_id=row["shift_id"])
        ]
    data.update(fields)
    reply = client.post(f"/api/v1/workplaces/{c.w.id}/leaves/", data, format="json")
    assert reply.status_code == expected, reply.content
    return reply.data


def confirm_base(c, revision):
    version = c.post(c.generate, rev=revision)
    c.post(f"schedules/{c.s.id}/versions/{version['id']}/confirm", 200, rev=revision)
    return version["id"]


def propose(c, vid, lid, rev, pending=True):
    req = c.post(
        "adjustments",
        rev=rev,
        base_version_id=vid,
        event_type="leave",
        leave_request_id=lid,
        event_parameters={"review_pending": True} if pending else {},
    )
    url = f"adjustments/{req['id']}"
    c.result = {"assignments": [], "proposals": [{"assignments": c.rows[1:]}]}
    option = c.post(url + "/calculate", rev=rev)["proposals"][0]
    return url + f"/proposals/{option['id']}", option["proposal_hash"]


def prepare(c, provisional=True, approved=False):
    if provisional:
        leave = apply(c)
        vid = confirm_base(c, 1)
    else:
        vid = confirm_base(c, 0)
        leave = apply(c, False, 1)
    assert leave["requested_minutes"] == 420 and leave["estimated"] is provisional
    m.LeaveGrant.objects.create(
        employee_id=c.rows[0]["employee_id"],
        granted_minutes=480,
        granted_date=c.s.start_date,
        expiry_date=c.s.end_date,
    )
    if approved:
        c.post(f"leaves/{leave['id']}/approve", 200, rev=2)
    rev = 3 if approved else 2
    url, h = propose(c, vid, leave["id"], rev, not approved)
    c.post(url + "/select", 200, rev=rev, proposal_hash=h)
    for user in c.staff:
        c.post(
            url + "/consent", 200, user, rev=rev, decision="accepted", proposal_hash=h
        )
    c.result = {"assignments": c.rows[1:]}
    return url + "/finalize", dict(rev=rev, proposal_hash=h, approve_leave=not approved)


@pytest.mark.parametrize(
    "provisional,approved", [(True, False), (False, False), (False, True)]
)
def test_final_charge_once(scenario, provisional, approved):
    c = scenario
    path, args = prepare(c, provisional, approved)
    assert m.LeaveTransaction.objects.count() == int(approved)
    if not approved:
        c.post(path, 400, **dict(args, approve_leave=False))
    assert c.post(path, **args)["status"] == "finalized"
    assert c.post(path, 200, **args)["status"] == "finalized"
    assert m.LeaveRequest.objects.get().status == "approved"
    assert m.LeaveTransaction.objects.get().amount_minutes == -420
    assert m.LeaveReview.objects.filter(stage="approve").count() == 1
    assert (
        m.ScheduleVersion.objects.get(status="confirmed")
        .shiftassignment_set.get()
        .employee_id
        == c.rows[1]["employee_id"]
    )
    assert m.Workplace.objects.get().revision == args["rev"] + 1
    assert c.get("my-schedule", c.staff[0]) == []
    c.post(
        f"leaves/{m.LeaveRequest.objects.get().pk}/cancel",
        200,
        rev=args["rev"] + 1,
        reason="취소",
    )
    assert sum(m.LeaveTransaction.objects.values_list("amount_minutes", flat=True)) == 0


def test_rollback_after_charge(scenario, monkeypatch):
    c = scenario
    path, args = prepare(c)

    def fail(*args, **kwargs):
        assert m.LeaveTransaction.objects.get().amount_minutes == -420
        raise RuntimeError("버전 저장 실패")

    monkeypatch.setattr(m.ScheduleVersion, "save", fail)
    with pytest.raises(RuntimeError, match="버전 저장 실패"):
        c.post(path, **args)
    assert m.LeaveRequest.objects.get().status == "pending"
    assert not m.LeaveTransaction.objects.exists()
    assert not m.LeaveReview.objects.filter(stage="approve").exists()
    assert m.ScheduleVersion.objects.get().status == "confirmed"
    assert m.Workplace.objects.get().revision == 2
    assert m.AdjustmentRequest.objects.get().status == "selected"


def test_pending_blocked_on_short_balance_or_changed_answer(scenario):
    c = scenario
    path, args = prepare(c)
    m.LeaveGrant.objects.update(granted_minutes=30)
    c.post(path, 409, **args)
    c.result["relax_preference_ids"] = c.prefs[:1]
    assert c.post(path, **args)["status"] == "proposed"
    assert not m.LeaveTransaction.objects.exists()
    assert m.LeaveRequest.objects.get().status == "pending"


def test_provisional_draft_inspection_only(scenario):
    c = scenario
    leave = apply(c)
    assert c.get("leaves", c.staff[0])[0]["estimated"]
    c.post(f"leaves/{leave['id']}/approve", 409, rev=1)
    v = c.post(c.generate, rev=1)
    lid = leave["id"]
    path, h = propose(c, v["id"], lid, 1)
    c.post(path + "/select", 409, rev=1, proposal_hash=h)
    c.post(path + "/finalize", 409, rev=1, proposal_hash=h, approve_leave=True)
    assert c.get("my-schedule", c.staff[0]) == []
    assert not m.LeaveTransaction.objects.exists()
    assert m.ScheduleVersion.objects.get().status == "draft"


def test_no_schedule_or_fake_shift(scenario):
    c = scenario
    c.s.delete()
    apply(c, False, expected=409)
    apply(
        c,
        expected=400,
        provisional_shifts=[{"work_date": "2027-01-04", "shift_id": 999}],
    )
    apply(
        c,
        expected=400,
        provisional_shifts=[
            {"work_date": "2027-01-04", "shift_id": c.rows[0]["shift_id"]}
        ]
        * 2,
    )
    assert apply(c)["estimated"]
    apply(c, revision=1, expected=409)
    assert m.Workplace.objects.get().revision == 1
    assert m.LeaveRequest.objects.get().status == "pending"
    assert not m.ShiftAssignment.objects.exists()


def test_stale_after_employee_withdrawal(scenario):
    c = scenario
    path, args = prepare(c)
    c.post(
        f"leaves/{m.LeaveRequest.objects.get().pk}/cancel",
        200,
        c.staff[0],
        rev=2,
        reason="철회",
    )
    c.post(path, 409, **args)
    assert not m.LeaveTransaction.objects.exists()


def test_summary_access_and_scope(scenario):
    c = scenario
    client = APIClient()
    for path in ("planning-summary", "schedule-options"):
        client.force_authenticate(c.staff[0])
        url = f"/api/v1/workplaces/{c.w.id}/{path}/"
        assert client.get(url).status_code == 403
    client.force_authenticate(m.User.objects.get(username="owner"))
    assert (
        client.get(f"/api/v1/workplaces/{c.w.id}/planning-summary/").data["contracted"]
        == 2
    )
    c.post(c.generate)
    summary = c.get("schedule-options")[0]
    assert summary["finalizable"] and "assignments" not in summary


def test_absence_no_shift(scenario):
    c = scenario
    vid = confirm_base(c, 0)
    c.post(
        "adjustments",
        400,
        rev=1,
        base_version_id=vid,
        event_type="absence",
        event_parameters={
            "employee_id": c.rows[1]["employee_id"],
            "work_date": c.rows[1]["work_date"],
        },
    )


def test_estimate_visible_to_owner_and_manager_only(scenario):
    c = scenario
    leave = apply(c)
    assert leave["provisional_shifts"] == [
        {"work_date": "2027-01-04", "shift_id": c.rows[0]["shift_id"]}
    ]
    assert leave["daily_minutes"] == {"2027-01-04": 420}
    assert c.get("leaves", c.staff[1]) == []
    for result in (c.get("leaves")[0], c.get("leaves", c.staff[0])[0]):
        assert result["provisional_shifts"] == leave["provisional_shifts"]
        assert result["daily_minutes"] == leave["daily_minutes"]


def test_equal_minutes_different_shift_blocked(scenario):
    c = scenario
    leave = apply(c)
    shift = m.ShiftType.objects.get()
    shift.pk = None
    shift.code = "D2"
    shift.save()
    m.StaffingDemand.objects.update(shift=shift)
    c.rows[0]["shift_id"] = shift.id
    confirm_base(c, 1)
    m.LeaveGrant.objects.create(
        employee_id=c.rows[0]["employee_id"],
        granted_minutes=480,
        granted_date=c.s.start_date,
        expiry_date=c.s.end_date,
    )
    reply = c.post(f"leaves/{leave['id']}/approve", 409, rev=2)
    assert "확정표의 교대" in reply["message"]
    assert not m.LeaveTransaction.objects.exists()
    assert m.LeaveRequest.objects.get().status == "pending"


def test_overnight_estimate_and_draft_analysis(scenario):
    from datetime import time

    c = scenario
    m.ShiftType.objects.update(
        start_time=time(22), end_time=time(6), break_start=time(2), cross_midnight=True
    )
    leave = apply(c, start_at="2027-01-05T00:00", end_at="2027-01-05T06:00")
    assert leave["daily_minutes"] == {"2027-01-05": 300}
    version = c.post(c.generate, rev=1)
    c.result = {"assignments": c.rows[1:]}
    response = c.post(f"leaves/{leave['id']}/analyze", 200, rev=1)
    assert response["analysis"]["engine"]["base_version_id"] == version["id"]
    assert not m.LeaveTransaction.objects.exists()


def test_manager_summary_preserves_stale_state(scenario, django_assert_num_queries):
    c = scenario
    prepare(c)
    client = APIClient()
    client.force_authenticate(m.User.objects.get(username="owner"))
    url = f"/api/v1/workplaces/{c.w.id}/adjustments/?summary=1"
    for expected in ("selected", "invalidated"):
        with django_assert_num_queries(4):
            summary = client.get(url).data["results"][0]
        assert summary["status"] == expected == c.get("adjustments")[0]["status"]
        assert summary["proposal_count"] == 1 and "proposals" not in summary
        m.Workplace.objects.update(revision=3)
    client.force_authenticate(c.staff[1])
    assert client.get(url).status_code == 403


def test_existing_leave_adjustment_waits_for_approval(scenario, monkeypatch):
    """v4의 선등록 요청은 명시적인 승인 전 조율과 구분한다."""
    c = scenario
    version = confirm_base(c, 0)
    leave = apply(c, False, 1)
    manager = m.User.objects.get(username="owner")
    adjustment = m.AdjustmentRequest.objects.create(
        base_version_id=version,
        leave_request_id=leave["id"],
        created_by=manager,
        status="pending",
        event_type="leave",
        event_parameters={},
        user_request="",
    )
    client = APIClient()
    client.force_authenticate(manager)
    base = f"/api/v1/workplaces/{c.w.id}/adjustments/"
    detail = base + f"{adjustment.id}/"
    for row in (
        client.get(detail).data,
        client.get(base + "?summary=1").data["results"][0],
    ):
        assert row["leave_status"] == "pending"
        assert row["calculation_blocked_reason"]
    with monkeypatch.context() as patch:
        patch.setattr(
            "planner.solver.solve", lambda *_: pytest.fail("승인 전 외부 호출")
        )
        c.post(f"adjustments/{adjustment.id}/calculate", 409, rev=2)
    assert not m.LeaveTransaction.objects.exists()
    assert not m.AdjustmentProposal.objects.exists()
    m.LeaveGrant.objects.create(
        employee_id=c.rows[0]["employee_id"],
        granted_minutes=480,
        granted_date=c.s.start_date,
        expiry_date=c.s.end_date,
    )
    c.post(f"leaves/{leave['id']}/approve", 200, rev=2)
    response = client.get(detail).data
    assert (
        response["leave_status"] == "approved"
        and not response["calculation_blocked_reason"]
    )
    c.result = {"assignments": [], "proposals": [{"assignments": c.rows[1:]}]}
    assert (
        c.post(f"adjustments/{adjustment.id}/calculate", rev=3)["status"] == "proposed"
    )
    assert m.LeaveTransaction.objects.get().amount_minutes == -420
    c.post(f"leaves/{leave['id']}/cancel", 200, rev=3, reason="승인 취소")
    response = client.get(detail).data
    assert (
        response["leave_status"] == "cancelled" and response["status"] == "invalidated"
    )
