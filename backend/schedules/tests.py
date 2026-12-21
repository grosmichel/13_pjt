from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

URL = "/api/v1/schedules/check-feasibility/"


class FeasibilityTests(TestCase):
    def setUp(self):
        call_command("seed_data", stdout=StringIO())
        self.client = APIClient()

    def post(self, **body):
        return self.client.post(URL, body, format="json")

    def test_list(self):
        res = self.client.get("/api/v1/schedules/")
        self.assertEqual(len(res.json()), 8)

    def test_leave_breaks_demand_and_manager(self):
        data = self.post(emp_id="EMP_01", date="2026-12-21", request_type="LEAVE", target_shift=None).json()
        self.assertFalse(data["is_feasible"])
        self.assertEqual(len(data["reasons"]), 2)

    def test_leave_on_free_day_is_feasible(self):
        data = self.post(emp_id="EMP_01", date="2026-12-23", request_type="LEAVE").json()
        self.assertEqual(data["status"], "FEASIBLE")

    def test_duplicate_and_rest_violation(self):
        data = self.post(emp_id="EMP_04", date="2026-12-22", request_type="SHIFT_ASSIGN", target_shift="D").json()
        self.assertFalse(data["is_feasible"])
        self.assertTrue(any("이미" in r for r in data["reasons"]))
        self.assertTrue(any("전날 N" in r for r in data["reasons"]))

    def test_next_day_rest_violation(self):
        # 12/20 N(~07:00 다음날) -> 12/21 D(07:00 시작) 휴식 0분
        data = self.post(emp_id="EMP_01", date="2026-12-20", request_type="SHIFT_ASSIGN", target_shift="N").json()
        self.assertTrue(any("다음날 D" in r for r in data["reasons"]))

    def test_feasible_assign(self):
        data = self.post(emp_id="EMP_03", date="2026-12-23", request_type="SHIFT_ASSIGN", target_shift="D").json()
        self.assertTrue(data["is_feasible"])

    def test_weekly_limit(self):
        from schedules.models import Employee
        Employee.objects.filter(emp_id="EMP_03").update(max_weekly_minutes=900)
        data = self.post(emp_id="EMP_03", date="2026-12-23", request_type="SHIFT_ASSIGN", target_shift="D").json()
        self.assertTrue(any("주간 근로시간" in r for r in data["reasons"]))

    def test_validation_error(self):
        res = self.post(emp_id="EMP_01", date="2026-12-23", request_type="SHIFT_ASSIGN")
        self.assertEqual(res.status_code, 400)
