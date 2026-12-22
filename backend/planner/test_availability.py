from datetime import datetime, time, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from . import models as m
from .test_solver import sample_office


@pytest.mark.django_db
def test_employee_availability_uses_registered_conditions():
    workplace, manager, schedule, staff, rows, _ = sample_office()
    first = schedule.start_date
    second = first + timedelta(days=1)
    third = second + timedelta(days=1)
    eid, sid = rows[0]["employee_id"], rows[0]["shift_id"]
    for day in (second, third):
        m.StaffingDemand.objects.create(
            workplace=workplace, shift_id=sid, work_date=day,
            minimum_staff=1, target_staff=1, skill_requirements={},
        )
    m.LeaveRequest.objects.create(
        employee_id=eid, start_at=timezone.make_aware(datetime.combine(second, time(6))),
        end_at=timezone.make_aware(datetime.combine(second, time(14))),
        leave_type="annual", requested_minutes=420, status="approved",
    )
    m.WorkPreference.objects.create(
        employee_id=eid, work_date=third, request_type="unavailable_day",
        weight=0, relaxable=False,
    )
    client = APIClient()
    url = f"/api/v1/workplaces/{workplace.pk}/employees/{eid}/availability/"
    query = {"start_date": str(first), "end_date": str(third)}
    client.force_authenticate(staff[0])
    assert client.get(url, query).status_code == 403
    client.force_authenticate(manager)
    response = client.get(url, query)
    assert response.status_code == 200
    a, b, c = response.json()["days"]
    assert a["status"] == "available"
    assert a["shifts"] == [{
        "id": sid, "code": "D", "start_time": "06:00:00",
        "end_time": "14:00:00", "cross_midnight": False,
    }]
    assert b["status"] == "filtered" and not b["shifts"]
    assert c["status"] == "unavailable" and not c["shifts"]
    assert client.get(url, dict(query, end_date=str(first + timedelta(days=31)))).status_code == 400
