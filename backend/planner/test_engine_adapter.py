from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from . import models as m
from .test_solver import sample_office

pytestmark = pytest.mark.django_db


def test_engine_generate_saves_preview_and_rejects_unsupported_input(settings, monkeypatch):
    settings.AI_MOCK = False
    settings.AI_CONTRACT = "engine"
    settings.AI_SERVER_URL = "http://127.0.0.1:8001"
    settings.AI_INTERNAL_TOKEN = ""
    w, owner, schedule, _, rows, _ = sample_office()
    m.WorkPreference.objects.all().delete()
    for employee in m.Employee.objects.filter(workplace=w):
        m.AvailabilityPattern.objects.create(
            employee=employee, weekday=schedule.start_date.weekday(), start_time="00:00", end_time="00:00",
            effective_from=schedule.start_date,
        )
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
    demand = m.StaffingDemand.objects.first()
    demand.skill_requirements = {"a": 1, "b": 1}  # 수요마다 자격 한 종류만 지원
    demand.save()
    assert client.post(base + "generate/", body, format="json").status_code == 400
    post.assert_not_called()
    assert not m.ScheduleVersion.objects.exists()

    m.StaffingDemand.objects.update(target_staff=1, skill_requirements={})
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
    assert not response.data["finalizable"]
    assert m.ShiftAssignment.objects.count() == 1
    sent = post.call_args.kwargs["json"]
    assert (sent["demands"][0]["required_count"], sent["demands"][0]["target_count"]) == (1, 1)
    employee_windows = next(item["windows"] for item in sent["availability"]
                            if item["emp_id"] == str(rows[0]["employee_id"]))
    assert employee_windows == [
        {"start_minute": 0, "end_minute": 360},
        {"start_minute": 840, "end_minute": 1440},
    ]
    # 휴가로 잘린 날만 조정 후보이고, 후보 시간은 휴가가 없을 때의 근무 가능 시간이다.
    assert sent["adjustable_leave"] == [{
        "emp_id": str(rows[0]["employee_id"]), "date": "2027-01-04",
        "windows": [{"start_minute": 0, "end_minute": 1440}],
    }]
    assert not any("name" in e for e in sent["employees"])
    version_id = response.data["id"]

    # LLM 검토: 엔진 /review 로 ID 만 보내고, 결과를 버전에 남긴다.
    opinion = {
        "model": "gpt-test", "prompt_version": "review-v1", "verdict": "caution", "summary": "요약",
        "findings": [{"level": "caution", "topic": "편중", "detail": "상세", "employees": ["EMP1"]}],
        "recommendations": ["권고"], "checks": [{"rule": "최소 인원", "limit": None, "actual": 0, "ok": True}],
    }
    post.reset_mock()
    post.return_value = Mock(status_code=200, json=lambda: opinion)
    reviewed = client.post(base + f"versions/{version_id}/review/", {}, format="json")
    assert reviewed.status_code == 200, reviewed.data
    assert post.call_args.args[0].endswith("/internal/v1/review")
    review_body = post.call_args.kwargs["json"]
    assert review_body["assignments"] == [
        {"date": rows[1]["work_date"], "emp_id": str(rows[1]["employee_id"]), "shift_code": "D"}
    ]
    stored = m.ScheduleVersion.objects.get(pk=version_id).metrics["llm_review"]
    assert stored["verdict"] == "caution" and stored["result_hash"]
    post.return_value = Mock(status_code=503, json=lambda: {"detail": "GMS 키가 설정되지 않았습니다."})
    assert client.post(base + f"versions/{version_id}/review/", {}, format="json").status_code == 503
    response = client.post(base + f"versions/{version_id}/confirm/", {
        "expected_revision": 0, "request_id": "engine-confirm",
    }, format="json")
    assert response.status_code == 409
    assert m.ScheduleVersion.objects.get().status == "draft"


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


def test_engine_request_maps_night_shift_weekly_rest_breaks_and_preferences():
    from .engine_adapter import to_engine_request
    data = {
        "mode": "GENERATE", "operation": "generate", "start_date": "2027-01-04", "end_date": "2027-01-05",
        "time_limit_seconds": 5, "historical_assignments": [], "fixed_assignments": [], "approved_leave": [],
        "employees": [{"id": 1, "skill_codes": ["general", "qualified"]}, {"id": 2, "skill_codes": ["general"]}],
        "contracts": [
            {"employee_id": e, "weekly_minutes": 2100, "effective_from": "2026-01-01", "effective_to": None}
            for e in (1, 2)
        ],
        "shifts": [
            {"id": 9, "code": "E1", "start_time": "16:00:00", "end_time": "00:00:00", "break_minutes": 60,
             "break_start": "19:00:00", "cross_midnight": True},
            {"id": 10, "code": "N1", "start_time": "22:00:00", "end_time": "06:00:00", "break_minutes": 60,
             "break_start": "02:00:00", "cross_midnight": True},
        ],
        "demands": [{"work_date": "2027-01-04", "shift_id": 9, "minimum_staff": 1, "target_staff": 2,
                     "skill_requirements": {"qualified": 1}}],
        "shift_families": {"9": "E", "10": "N"},
        "availability_patterns": [
            {"employee_id": e, "weekday": wd, "start_time": "00:00:00", "end_time": "00:00:00",
             "effective_from": "2027-01-01", "effective_to": None}
            for e in (1, 2) for wd in range(7)
        ],
        "preferences": [
            {"employee_id": 1, "work_date": "2027-01-04", "shift_id": 9, "request_type": "prefer_shift"},
            {"employee_id": 2, "work_date": "2027-01-04", "shift_id": 9, "request_type": "avoid_shift"},
            {"employee_id": 2, "work_date": "2027-01-05", "shift_id": None, "request_type": "prefer_off"},
        ],
        "unavailable": [{"employee_id": 2, "work_date": "2027-01-04", "shift_id": 10, "request_type": "unavailable_shift"}],
        "verified_rules": [
            {"rule_type": "WEEKLY_MAX", "priority": "hard", "parameters": {"minutes": 2400, "week_start": "MON"}},
            {"rule_type": "WEEKLY_REST", "priority": "hard",
             "parameters": {"min_days_off": 2, "paid_rest_weekday_by_employee": {"1": 0}}},
            {"rule_type": "BREAK_MIN", "priority": "hard",
             "parameters": {"at_240_minutes": 30, "at_480_minutes": 60, "waiver_supported": False}},
            {"rule_type": "BREAK_COVERAGE", "priority": "hard", "parameters": {"minimum_present_by_family": 2}},
            {"rule_type": "PREFERENCE", "priority": "soft", "parameters": {}},
        ],
    }
    body = to_engine_request(data)
    assert [(s["start_minute"], s["end_minute"], s["family"], s["break_start_minute"]) for s in body["shifts"]] == [
        (960, 1440, "E", 1140), (1320, 1800, "N", 1560)  # N1 휴게 02:00 은 다음 날이므로 1440 + 120
    ]
    assert body["rules"]["break_coverage_min"] == 2
    assert body["rules"]["weekly_rest_min_days"] == 2 and body["rules"]["max_weekly_minutes"] == 2400
    assert body["rules"]["break_tiers"] == [
        {"work_minutes": 240, "break_minutes": 30}, {"work_minutes": 480, "break_minutes": 60}
    ]
    assert [(e["role"], e.get("rest_weekday")) for e in body["employees"]] == [("qualified", 0), ("STAFF", None)]
    assert body["demands"] == [{"date": "2027-01-04", "shift_code": "E1", "required_count": 1, "target_count": 2,
                                "required_role": "qualified"}]
    windows = {(a["emp_id"], a["date"]): a for a in body["availability"]}
    assert windows[("1", "2027-01-04")]["preferred_shift_codes"] == ["E1"]
    assert windows[("2", "2027-01-04")]["avoided_shift_codes"] == ["E1"]
    assert windows[("2", "2027-01-05")]["prefer_off"] is True and windows[("2", "2027-01-04")]["prefer_off"] is False
    # N1(22:00~다음날 06:00) 불가 -> 당일 22:00 이후와 다음날 06:00 이전을 잘라 낸다
    assert windows[("2", "2027-01-04")]["windows"] == [{"start_minute": 0, "end_minute": 1320}]
    assert windows[("2", "2027-01-05")]["windows"] == [{"start_minute": 360, "end_minute": 1440}]


def test_manager_can_delete_schedule_with_versions_and_adjustments():
    workplace, manager, schedule, staff, rows, _ = sample_office()
    version = m.ScheduleVersion.objects.create(
        schedule=schedule, version_number=1, status="failed",
        solver_status="INFEASIBLE", input_snapshot={}, metrics={}, applied_rule_snapshot={},
    )
    child = m.ScheduleVersion.objects.create(
        schedule=schedule, version_number=2, status="draft", parent_version=version,
        solver_status="OPTIMAL", input_snapshot={}, metrics={}, applied_rule_snapshot={},
    )
    m.ShiftAssignment.objects.create(
        version=child, employee_id=rows[0]["employee_id"], shift_id=rows[0]["shift_id"], work_date=rows[0]["work_date"],
        is_locked=False,
    )
    other = m.Schedule.objects.create(
        workplace=workplace, start_date=schedule.end_date + timedelta(days=1),
        end_date=schedule.end_date + timedelta(days=1), status="draft",
    )
    url = f"/api/v1/workplaces/{workplace.pk}/schedules/{schedule.pk}/"
    client = APIClient()
    client.force_authenticate(staff[0])
    assert client.delete(url, {"expected_revision": workplace.revision}, format="json").status_code == 403
    client.force_authenticate(manager)
    response = client.delete(url, {"expected_revision": workplace.revision}, format="json")
    assert response.status_code == 204, getattr(response, "data", None)
    assert not m.Schedule.objects.filter(pk=schedule.pk).exists()
    assert not m.ScheduleVersion.objects.exists() and not m.ShiftAssignment.objects.exists()
    assert m.Schedule.objects.filter(pk=other.pk).exists()


def test_availability_comes_only_from_patterns():
    from datetime import date
    from .engine_adapter import pattern_windows
    days = [date(2027, 1, 4), date(2027, 1, 5), date(2027, 1, 6)]  # 월·화·수
    patterns = [
        # 월 09~18 (1/5 부터 적용이라 1/4 은 제외), 화 22:00~다음날 06:00, 수 09~12 와 11~15 (겹치면 합침)
        {"employee_id": 1, "weekday": 0, "start_time": "09:00:00", "end_time": "18:00:00",
         "effective_from": "2027-01-05", "effective_to": None},
        {"employee_id": 1, "weekday": 1, "start_time": "22:00:00", "end_time": "06:00:00",
         "effective_from": "2027-01-01", "effective_to": None},
        {"employee_id": 1, "weekday": 2, "start_time": "09:00:00", "end_time": "12:00:00",
         "effective_from": "2027-01-01", "effective_to": "2027-01-31"},
        {"employee_id": 1, "weekday": 2, "start_time": "11:00:00", "end_time": "15:00:00",
         "effective_from": "2027-01-01", "effective_to": "2027-01-31"},
    ]
    windows = pattern_windows(patterns, days)
    assert (1, date(2027, 1, 4)) not in windows  # 패턴 적용 전 = 근무 불가
    assert windows[(1, date(2027, 1, 5))] == [(1320, 1440)]
    assert windows[(1, date(2027, 1, 6))] == [(0, 360), (540, 900)]
    assert pattern_windows([], days) == {}  # 패턴이 없으면 어느 날도 근무 불가


def test_availability_api_scopes_and_rejects_overlap():
    workplace, manager, schedule, staff, rows, _ = sample_office()
    me = m.Employee.objects.get(membership__user=staff[0])
    other = m.Employee.objects.exclude(pk=me.pk).filter(workplace=workplace).first()
    url = f"/api/v1/workplaces/{workplace.pk}/availability/"
    client = APIClient()

    def post(user, body):
        client.force_authenticate(user)
        workplace.refresh_from_db()
        return client.post(url, {"expected_revision": workplace.revision, **body}, format="json")

    body = {"weekday": 0, "start_time": "09:00:00", "end_time": "18:00:00", "effective_from": "2027-01-01"}
    assert post(staff[0], body).status_code == 201  # 직원은 본인 것
    assert m.AvailabilityPattern.objects.get().employee_id == me.pk
    assert post(staff[0], dict(body, employee_id=other.pk)).status_code == 403
    assert post(staff[0], dict(body, start_time="17:00", end_time="20:00")).status_code == 400  # 겹침
    assert post(manager, dict(body, employee_id=other.pk)).status_code == 201
    client.force_authenticate(staff[0])
    assert [r["employee_id"] for r in client.get(url).data["results"]] == [me.pk]


def test_suggestion_rows_maps_engine_ids():
    from .engine_adapter import suggestion_rows

    raw = {
        "status": "FEASIBLE",
        "extra_assignments": [{"emp_id": "E1", "date": "2027-01-06", "shift_code": "D"}],
        "released_assignments": [],
        "shift_adjustments": [{"code": "D", "break_minutes": 60}],
        "shortages": [{"date": "2027-01-06", "shift_code": "D+N", "missing_count": 2, "missing_role": None}],
        "assignments": [{"emp_id": "E1", "date": "2027-01-06", "shift_code": "D"}] * 2,
    }
    out = suggestion_rows(raw, {"E1": 7}, {"D": 3}, {(7, "2027-01-06"): [41]})
    assert out["leave_adjustments"] == [
        {"employee_id": 7, "work_date": "2027-01-06", "shift_id": 3, "leave_request_id"+"s": [41]}
    ]
    assert out["shift_adjustments"] == [{"shift_id": 3, "break_minutes": 60}]
    assert out["remaining_shortages"][0]["shift_codes"] == ["D", "N"]
    assert out["assignment_count"] == 2
    assert out["assignments"][0] == {"employee_id": 7, "work_date": "2027-01-06", "shift_id": 3}
    assert suggestion_rows(None, {}, {}) is None


def test_unavailable_day_is_not_an_adjustable_leave():
    from .engine_adapter import adjustable_leave, available_windows
    from datetime import date as d

    days = [d(2027, 1, 6)]
    employees = [{"emp_id": "1"}, {"emp_id": "2"}]
    data = {
        "approved_leave": [
            {"id": 9, "employee_id": 1, "start_at": "2027-01-06T00:00:00+09:00", "end_at": "2027-01-07T00:00:00+09:00"},
            {"id": 10, "employee_id": 2, "start_at": "2027-01-06T00:00:00+09:00", "end_at": "2027-01-07T00:00:00+09:00"},
        ],
        "unavailable": [{"employee_id": 2, "work_date": "2027-01-06", "request_type": "unavailable_day"}],
        "availability_patterns": [
            {"employee_id": e, "weekday": 2, "start_time": "09:00:00", "end_time": "18:00:00",
             "effective_from": "2027-01-01", "effective_to": None} for e in (1, 2)
        ],
    }
    normal = list(available_windows(employees, days, data["unavailable"], data["approved_leave"], {},
                                    data["availability_patterns"]))
    assert normal == []
    options = list(adjustable_leave(employees, days, data, {}, normal))
    assert options == [{"emp_id": "1", "date": "2027-01-06", "windows": [{"start_minute": 540, "end_minute": 1080}]}]
