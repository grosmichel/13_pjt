import re
import secrets

import pytest
from django.core import mail
from rest_framework.test import APIClient

from .models import Employee, Membership, User, Workplace


@pytest.mark.django_db
def test_invitation_requires_manager_and_matching_email(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.EMAIL_HOST = "smtp.example.invalid"
    settings.DEFAULT_FROM_EMAIL = "planner@example.invalid"
    settings.PUBLIC_APP_URL = "https://planner.example.invalid"
    manager = User.objects.create_user(username="manager")
    password = secrets.token_urlsafe(18)
    other = User.objects.create_user(username="other", email="other@example.invalid")
    site = Workplace.objects.create(name="현장", industry="IT", work_system="교대", headcount=3, revision=0)
    Membership.objects.create(workplace=site, user=manager, role="manager", is_active=True)
    employee = Employee.objects.create(
        workplace=site, employee_code="E1", name="김직원", skill_codes=[], is_active=True,
    )
    send = f"/api/v1/workplaces/{site.pk}/invitations/"
    accept = "/api/v1/auth/invitations/accept/"
    c = APIClient()
    c.get("/api/v1/auth/csrf/")
    signup = c.post("/api/v1/auth/signup/", {
        "username": "worker", "email": "worker@example.invalid", "account_type": "employee",
        "password": password, "password_confirm": password,
    }, format="json")
    assert signup.status_code == 201 and signup.data["account_type"] == "employee"
    worker = User.objects.get(username="worker")
    body = {"employee_id": employee.pk, "email": worker.email}
    assert c.post("/api/v1/workplaces/", dict(
        name="신규", industry="IT", work_system="교대", headcount=1,
    ), format="json").status_code == 403
    c.force_authenticate(other)
    assert c.post(send, body, format="json").status_code == 404
    c.force_authenticate(manager)
    assert c.post(f"/api/v1/workplaces/{site.pk}/memberships/", {
        "user_id": worker.pk, "role": "employee", "is_active": True, "expected_revision": 0
    }, format="json").status_code == 400
    assert c.post(send, body, format="json").status_code == 202
    message, = mail.outbox
    assert message.to == [worker.email]
    token = re.search(r"/join#(\S+)", message.body).group(1)
    c.force_authenticate(other)
    assert c.post(accept, {"token": token}, format="json").status_code == 400
    assert c.get("/api/v1/workplaces/").data["count"] == 0
    c.force_authenticate(worker)
    response = c.post(accept, {"token": token}, format="json")
    assert response.status_code == 201 and response.data["role"] == "employee"
    assert response.data["employee_id"] == employee.pk
    assert c.post(accept, {"token": token}, format="json").status_code == 200
    site.refresh_from_db()
    assert site.revision == 1
    Membership.objects.filter(user=worker).update(is_active=False)
    assert c.post(accept, {"token": token}, format="json").status_code == 409
