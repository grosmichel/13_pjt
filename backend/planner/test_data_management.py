import csv
from io import StringIO

import pytest
from rest_framework.test import APIClient

from .models import Employee, Membership, User, Workplace


@pytest.mark.django_db
def test_employee_import_preview_commit_and_scope():
    site = Workplace.objects.create(name="본점", industry="IT", work_system="교대", headcount=10, revision=0)
    client = APIClient()
    manager = User.objects.create_user(username="manager")
    staff = User.objects.create_user(username="staff")
    outsider = User.objects.create_user(username="outsider")
    Membership.objects.create(user=manager, workplace=site, role="manager", is_active=True)
    Membership.objects.create(user=staff, workplace=site, role="employee", is_active=True)
    base = f"/api/v1/workplaces/{site.pk}/data/"
    preview = base + "employees/preview/"
    commit = base + "employees/import/"
    export = base + "export/employees/"
    header = "employee_code,name,skill_codes\n"
    data = {"csv": header + 'E001,"+근무, 김직원",A|B\nE002,이직원,\n', "expected_revision": 0}
    for user, code in ((staff, 403), (outsider, 404)):
        client.force_authenticate(user)
        assert client.get(base).status_code == code
        assert client.get(export).status_code == code
        assert client.post(commit, data, format="json").status_code == code
    client.force_authenticate(manager)
    response = client.post(preview, data, format="json")
    assert response.status_code == 200 and len(response.data["rows"]) == 2
    assert response.data["revision"] == 0 and not Employee.objects.exists()
    invalid = dict(data, csv=header + "E001,정상,\nE001,중복,\n")
    assert client.post(commit, invalid, format="json").status_code == 400
    site.refresh_from_db()
    assert site.revision == 0 and not Employee.objects.exists()
    assert client.post(commit, data, format="json").status_code == 201
    assert client.post(commit, data, format="json").status_code == 409
    assert client.post(commit, dict(data, expected_revision=1), format="json").status_code == 400
    assert client.get(base).data["active_employees"] == 2
    assert Employee.objects.get(employee_code="E001").skill_codes == ["A", "B"]
    response = client.get(export)
    rows = list(csv.reader(StringIO(response.content.decode("utf-8-sig"))))
    assert rows == [
        ["employee_code", "name", "is_active"],
        ["E001", "'+근무, 김직원", "True"],
        ["E002", "이직원", "True"],
    ]
