"""사업장 권한, 불변 이력, 교차 FK 및 revision 롤백 회귀 테스트."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from . import models as m

pytestmark = pytest.mark.django_db


@pytest.fixture
def site():
    manager = m.User.objects.create_user(username="owner")
    staff = m.User.objects.create_user(username="staff")
    workplace = m.Workplace.objects.create(
        name="1호점", industry="서비스", headcount=1, work_system="2교대", revision=0
    )
    manager_member = m.Membership.objects.create(
        user=manager, workplace=workplace, role="manager", is_active=True
    )
    staff_member = m.Membership.objects.create(
        user=staff, workplace=workplace, role="employee", is_active=True
    )
    employee = m.Employee.objects.create(
        workplace=workplace,
        membership=staff_member,
        name="직원",
        employee_code="A",
        skill_codes=[],
        is_active=True,
    )
    client = APIClient()
    client.force_authenticate(manager)

    def call(method, path, expected_status, **data):
        url = f"/api/v1/workplaces/{workplace.pk}/{path}/"
        rev = workplace.revision
        if method != "get":
            data.setdefault("expected_revision", rev)
        response = getattr(client, method)(url, data, format="json")
        assert response.status_code == expected_status, response.content
        workplace.refresh_from_db()
        assert workplace.revision == rev + int(
            expected_status < 300 and method != "get"
        )
        return response.data

    return call, workplace, client, manager_member, staff, employee


SHIFT = dict(
    code="D1",
    start_time="06:00",
    end_time="14:00",
    break_minutes=60,
    break_start="11:00",
    cross_midnight=False,
)


def test_roles_and_account_lock(site):
    call, _, client, manager, staff, employee = site
    call("delete", f"memberships/{manager.id}", 400)
    call("patch", f"memberships/{manager.id}", 400, role="employee")
    call("patch", f"memberships/{manager.id}", 400, user_id=staff.id)
    call("patch", f"employees/{employee.id}", 400, membership_id=None)
    call("post", "memberships", 400, user_id=staff.id, role="manager")
    call("post", "employees", 201, name="직원2", employee_code="B")
    assert call("get", "employees", 200, q="직원2")["count"] == 1
    client.force_authenticate(staff)
    for path in ("schedules", "memberships", "demands"):
        call("get", path, 403)
    call("post", "shifts", 403, **SHIFT)
    assert call("get", "employees", 200)["count"] == 1
    client.force_authenticate(manager.user)
    call("delete", f"memberships/{employee.membership_id}", 200)
    client.force_authenticate(staff)
    call("get", "employees", 404)


def test_recurring_availability_is_scoped_and_rejects_overlap(site):
    call, _, client, manager, staff, employee = site
    values = dict(weekday=0, start_time="08:00", end_time="16:00", effective_from="2027-01-01")
    client.force_authenticate(staff)
    call("post", "availability", 403, employee_id=employee.pk, **values)
    pattern = call("post", "availability", 201, **values)
    assert pattern["employee_id"] == employee.pk
    call("post", "availability", 400, **values)
    assert call("get", "availability", 200)["count"] == 1
    client.force_authenticate(manager.user)
    call("patch", f"availability/{pattern['id']}", 200, end_time="17:00")
    call("delete", f"availability/{pattern['id']}", 204)


def test_scope_and_fk(site):
    call, workplace, client, _, staff, emp = site
    other = m.Workplace.objects.create(
        name="2호점", industry="서비스", headcount=1, work_system="2교대", revision=0
    )
    foreign = m.Membership.objects.create(
        workplace=other, user=staff, role="employee", is_active=True
    )
    shift = m.ShiftType.objects.create(workplace=other, **SHIFT)
    call(
        "post",
        "employees",
        404,
        name="외부",
        employee_code="B",
        membership_id=foreign.id,
    )
    call(
        "post",
        "demands",
        404,
        shift_id=shift.pk,
        work_date="2027-01-01",
        minimum_staff=1,
        target_staff=1,
    )
    call("get", f"shifts/{shift.id}", 404)
    call(
        "post",
        "preferences",
        404,
        employee_id=emp.pk,
        shift_id=shift.pk,
        work_date="2027-01-01",
        request_type="prefer_shift",
        relaxable=True,
        weight=1,
    )
    assert client.get(f"/api/v1/workplaces/{other.pk}/employees/").status_code == 404


def test_contracts_and_schedules(site):
    call, _, _, _, _, emp = site
    path = f"employees/{emp.pk}/contracts"
    contract = dict(
        weekly_minutes=2400,
        employment_type="regular",
        effective_from="2027-01-01",
        effective_to="2027-01-31",
    )
    first = call("post", path, 201, **contract)
    call(
        "post",
        path,
        400,
        **{**contract, "effective_from": "2027-01-15", "effective_to": "2027-02-15"},
    )
    call(
        "post",
        path,
        400,
        **{**contract, "effective_from": "2027-01-31", "effective_to": None},
    )
    call(
        "post",
        path,
        201,
        **{**contract, "effective_from": "2027-02-01", "effective_to": None},
    )
    call("patch", path + f"/{first['id']}", 400, effective_to=None)
    call("patch", path + f"/{first['id']}", 200, effective_to="2027-01-30")
    call("delete", path + f"/{first['id']}", 405)
    dates = dict(start_date="2027-01-01", end_date="2027-01-31")
    call("post", "schedules", 400, **dates, status="confirmed")
    schedule = call("post", "schedules", 201, **dates)
    assert schedule["status"] == "draft"
    call("post", "schedules", 400, start_date="2027-01-31", end_date="2027-02-15")
    call("patch", f"schedules/{schedule['id']}", 405, status="confirmed")


def test_archive_draft_with_multiple_versions_and_recreate_period(site):
    call, workplace, _, _, _, _ = site
    dates = {"start_date": "2027-01-08", "end_date": "2027-01-10"}
    schedule_id = call("post", "schedules", 201, **dates)["id"]
    for number, state in enumerate(("draft", "failed", "discarded", "confirmed"), 1):
        m.ScheduleVersion.objects.create(
            schedule_id=schedule_id, version_number=number, status=state,
            solver_status="OPTIMAL" if state != "failed" else "INFEASIBLE",
            input_snapshot={}, applied_rule_snapshot={}, metrics={},
        )
    call("delete", f"schedules/{schedule_id}", 409)
    m.ScheduleVersion.objects.filter(schedule_id=schedule_id, status="confirmed").update(status="draft")
    call("delete", f"schedules/{schedule_id}", 204)
    assert m.Schedule.objects.get(pk=schedule_id, workplace=workplace).status == "archived"
    assert m.ScheduleVersion.objects.filter(schedule_id=schedule_id, status="discarded").count() == 4
    assert call("get", "schedules", 200)["count"] == 0
    call("get", f"schedules/{schedule_id}/versions", 404)
    assert call("post", "schedules", 201, **dates)["id"] != schedule_id


def test_shift_and_demand(site):
    call, *_ = site
    call("post", "shifts", 409, expected_revision=123, **SHIFT)
    for bad in (
        {"end_time": "06:00"},
        {"break_start": "05:00"},
        {"break_start": "13:30"},
        {"cross_midnight": True},
    ):
        call("post", "shifts", 400, **{**SHIFT, **bad})
    shift = call("post", "shifts", 201, **SHIFT)
    assert shift["working_minutes"] == 420
    demand = dict(
        shift_id=shift["id"], work_date="2027-01-01", minimum_staff=1, target_staff=2
    )
    call("post", "demands", 400, **{**demand, "target_staff": 0})
    call("post", "demands", 400, **demand, skill_requirements={"general": -1})
    obj = call("post", "demands", 201, **demand)
    call("post", "demands", 400, **demand)
    call("patch", f"shifts/{shift['id']}", 400, end_time="15:00")
    call("delete", f"shifts/{shift['id']}", 409)
    call("delete", f"demands/{obj['id']}", 204)
    call("delete", f"shifts/{shift['id']}", 204)


def test_preferences(site):
    call, _, client, _, staff, emp = site
    client.force_authenticate(staff)
    pref = dict(
        request_type="unavailable_day",
        relaxable=False,
        weight=1,
        work_date="2027-01-04",
    )
    call("post", "preferences", 403, **pref, employee_id=emp.id)
    call("post", "preferences", 400, **{**pref, "relaxable": True})
    call("post", "preferences", 400, **{**pref, "request_type": "prefer_shift"})
    obj = call("post", "preferences", 201, **pref)
    assert obj["employee_id"] == emp.id
    call("patch", f"preferences/{obj['id']}", 400, relaxable=True)


def test_policy_approval(site, settings):
    settings.APP_MODE = "demo"
    call, _, client, manager, staff, _ = site
    fields = dict(title="내규", content="휴식 규정", effective_date="2027-01-01")
    assert call("post", "company-policies", 201, **fields)["version"] == 1
    policy = call("post", "company-policies", 201, **fields)
    assert policy["version"] == 2
    rule = dict(
        rule_type="MIN_REST",
        parameters={"minutes": 660},
        company_policy_id=policy["id"],
        priority="hard",
        relaxable=False,
    )
    call("post", "rules", 400, **{**rule, "relaxable": True})
    call(
        "post",
        "rules",
        400,
        **{
            **rule,
            "rule_type": "BREAK_COVERAGE",
            "parameters": {"minimum_present_by_family": 1, "shift_families": [1]},
        },
    )
    call("post", "rules", 400, **rule, status="approved")
    obj = call("post", "rules", 201, **rule)
    path = f"rules/{obj['id']}/approve"
    client.force_authenticate(staff)
    call("post", path, 403)
    client.force_authenticate(manager.user)
    approved = call("post", path, 200)
    assert (
        approved["parameters"]["demo_only"]
        and approved["approved_by_id"] == manager.user_id
    )
    call("post", path, 409)


def test_policy_and_pending_rule_lifecycle_preserves_calculation_history(site, settings):
    settings.APP_MODE = "demo"
    call, workplace, client, manager, staff, _ = site
    today = timezone.localdate()
    fields = dict(title="내규", content="초안", effective_date=today.isoformat())
    unused = call("post", "company-policies", 201, **fields)
    detail = f"company-policies/{unused['id']}"
    assert call("patch", detail, 200, content="수정한 초안")["content"] == "수정한 초안"
    call("delete", detail, 204)
    policy = call("post", "company-policies", 201, **fields)
    detail = f"company-policies/{policy['id']}"
    rule = call("post", "rules", 201, rule_type="MIN_REST", parameters={"minutes": 660},
                company_policy_id=policy["id"], priority="hard", relaxable=False)
    rule_path = f"rules/{rule['id']}"
    assert call("patch", rule_path, 200, parameters={"minutes": 600})["parameters"] == {"minutes": 600}
    call("patch", rule_path, 400, relaxable=True)
    call("patch", detail, 409, content="변경하면 안 되는 규정")
    call("delete", detail, 409)
    call("delete", rule_path, 204)
    schedule = m.Schedule.objects.create(workplace=workplace, status="confirmed", start_date=today, end_date=today)
    snapshot = {"company_policies": [{"id": policy["id"], "version": 1}]}
    version = m.ScheduleVersion.objects.create(schedule=schedule, version_number=1, status="confirmed",
        solver_status="FEASIBLE", input_snapshot=snapshot, applied_rule_snapshot=snapshot, metrics={})
    call("delete", detail, 409)
    client.force_authenticate(staff)
    call("post", detail + "/end", 403, end_date=today.isoformat())
    client.force_authenticate(manager.user)
    call("post", detail + "/end", 400, end_date=(today - timedelta(days=1)).isoformat())
    closed = call("post", detail + "/end", 200, end_date=today.isoformat())
    assert closed["end_date"] == today.isoformat()
    call("patch", detail, 409, content="지나간 규정")
    version.refresh_from_db()
    assert version.applied_rule_snapshot == snapshot


def test_json_references_and_private_rest_days(site):
    call, _, client, manager, staff, employee = site
    shift = call("post", "shifts", 201, **SHIFT)
    shift_id = shift["id"]
    call(
        "post",
        "rules",
        201,
        rule_type="BREAK_COVERAGE",
        priority="hard",
        relaxable=False,
        parameters={
            "minimum_present_by_family": 1,
            "shift_families": {str(shift_id): "D"},
        },
    )
    call("patch", f"shifts/{shift_id}", 400, end_time="15:00")
    call("delete", f"shifts/{shift_id}", 409)
    rule = call(
        "post",
        "rules",
        201,
        rule_type="WEEKLY_REST",
        priority="hard",
        relaxable=False,
        parameters={
            "min_days_off": 2,
            "paid_rest_weekday_by_employee": {str(employee.id): 3},
        },
    )
    client.force_authenticate(staff)
    public = call("get", f"rules/{rule['id']}", 200)
    assert "paid_rest_weekday_by_employee" not in public["parameters"]
    assert "approved_by_id" not in public


def test_overnight_and_roster_change(site):
    call, _, client, _, _, _ = site
    shift = call(
        "post",
        "shifts",
        201,
        code="N",
        start_time="22:00",
        end_time="06:00",
        break_minutes=60,
        break_start="02:00",
        cross_midnight=True,
    )
    assert shift["working_minutes"] == 420
    day = dict(
        work_date="2027-01-03", shift_id=shift["id"], minimum_staff=1, target_staff=1
    )
    call("post", "demands", 400, **{**day, "target_staff": 10**20})
    demand = call("post", "demands", 201, **day)
    call("patch", f"demands/{demand['id']}", 200, target_staff=2)
    assert (
        call("get", "demands", 200, work_date="2027-01-03")["results"][0][
            "target_staff"
        ]
        == 2
    )
    assert call("get", "demands", 200, work_date="2027-01-04")["count"] == 0
    call("get", "demands", 400, work_date="invalid")


def test_unsupported_rules_are_never_approved(site):
    call, *_ = site
    for rule, params in [
        ("UNKNOWN", {}),
        ("WEEKLY_MAX", {"minutes": 2400, "week_start": "SUN"}),
        ("ONE_SHIFT_PER_DAY", {"max": 2}),
        ("APPROVED_LEAVE", {"skip": True}),
        (
            "BREAK_MIN",
            {"at_240_minutes": 30, "at_480_minutes": 60, "waiver_supported": True},
        ),
    ]:
        call(
            "post",
            "rules",
            400,
            rule_type=rule,
            parameters=params,
            priority="hard",
            relaxable=False,
        )
    assert not m.ConstraintRule.objects.exists()


def test_session_workplace_to_schedule():
    from secrets import token_urlsafe

    client = APIClient(enforce_csrf_checks=True)

    def post(url, expected=201, **fields):
        response = client.post(
            "/api/v1/" + url,
            fields,
            format="json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        assert response.status_code == expected, response.content
        return response.data

    client.get("/api/v1/auth/csrf/")
    password = token_urlsafe(24)
    operator = post(
        "auth/signup/",
        username="testmanager",
        email="web@example.invalid",
        password=password,
        password_confirm=password,
    )
    site = post(
        "workplaces/",
        name="테스트",
        industry="테스트",
        headcount=1,
        work_system="1교대",
    )
    path = f"workplaces/{site['id']}/"
    memberships = client.get("/api/v1/" + path + "memberships/").data["results"]
    assert memberships[0]["user_id"] == operator["id"]
    emp = post(
        path + "employees/",
        expected_revision=0,
        name="직원",
        employee_code="A",
        membership_id=memberships[0]["id"],
    )
    day = "2027-04-05"
    post(
        path + f"employees/{emp['id']}/contracts/",
        expected_revision=1,
        weekly_minutes=2400,
        employment_type="regular",
        effective_from=day,
    )
    shift = post(path + "shifts/", expected_revision=2, **SHIFT)
    post(
        path + "demands/",
        expected_revision=3,
        shift_id=shift["id"],
        work_date=day,
        minimum_staff=1,
        target_staff=1,
        skill_requirements={},
    )
    url = "/api/v1/" + path + "schedules/"
    data = dict(expected_revision=4, start_date=day, end_date=day)
    assert client.post(url, data, format="json").status_code == 403
    assert post(path + "schedules/", **data)["status"] == "draft"
    assert client.get("/api/v1/" + path).data["revision"] == 5


def test_environment_atomic_and_empty_draft(site):
    call, w, client, *_ = site
    call("patch", "environment", 400, shifts=[SHIFT, SHIFT])
    assert not m.ShiftType.objects.exists()
    first = call("patch", "environment", 200, shifts=[SHIFT])
    shift_id = first["shifts"][0]["id"]
    row = dict(
        shift_id=shift_id, minimum_staff=1, target_staff=2, work_date="2027-01-08"
    )
    call(
        "patch",
        "environment",
        400,
        demands=[row, dict(row, work_date="2027-01-09", minimum_staff=3)],
    )
    assert not m.StaffingDemand.objects.exists()
    call("patch", "environment", 200, demands=[row])
    assert call("get", "environment", 200)["demands"][0]["minimum_staff"] == 1
    s = call("post", "schedules", 201, start_date="2027-01-01", end_date="2027-01-10")
    call("delete", f"schedules/{s['id']}", 204)
