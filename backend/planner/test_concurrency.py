"""서로 다른 MySQL 연결에서 같은 revision의 상충 요청을 동시에 보낸다."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection, connections
from rest_framework.test import APIClient

from .models import LeaveRequest, LeaveTransaction, ScheduleVersion, User
from .test_leaves import office, grant, submit
from .test_solver import scenario

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(
        connection.vendor != "mysql", reason="InnoDB 행 잠금 통합 테스트"
    ),
]


def simultaneous_post(url, username, revision, **extra):
    gate = Barrier(2, timeout=15)

    def worker(i):
        try:
            client = APIClient()
            client.force_authenticate(User.objects.get(username=username))
            body = {
                "expected_revision": revision,
                "request_id": f"parallel-{i}",
                **extra,
            }
            gate.wait()
            return client.post(url, body, format="json").status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        return sorted(pool.map(worker, range(2)))


def test_parallel_leave_approval(office):
    grant(office)
    assert submit(office).status_code == 201
    url = f"{office.url}leaves/{LeaveRequest.objects.get().pk}/approve/"
    assert simultaneous_post(url, "manager", 1) == [200, 409]
    assert LeaveTransaction.objects.get().amount_minutes == -480
    office.site.refresh_from_db()
    assert office.site.revision == 2


def test_parallel_schedule_confirmation(scenario):
    c = scenario
    version = c.post(c.generate)
    url = f"/api/v1/workplaces/{c.w.pk}/schedules/{c.s.pk}/versions/{version['id']}/confirm/"
    assert simultaneous_post(url, "owner", 0) == [200, 409]
    assert ScheduleVersion.objects.get().status == "confirmed"
    c.w.refresh_from_db()
    assert c.w.revision == 1


def test_parallel_finalize_pending_leave(scenario):
    from .test_preapproval import prepare

    c = scenario
    path, args = prepare(c)
    url = f"/api/v1/workplaces/{c.w.id}/{path}/"
    assert simultaneous_post(
        url,
        "owner",
        args["rev"],
        proposal_hash=args["proposal_hash"],
        approve_leave=True,
    ) == [201, 409]
    assert LeaveTransaction.objects.get().amount_minutes == -420
    assert ScheduleVersion.objects.filter(status="confirmed").count() == 1
