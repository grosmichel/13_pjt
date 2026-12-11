from django.test import TestCase
from rest_framework.test import APIClient



class ApiFlow(TestCase):
    def setUp(self):
        self.c = APIClient()
        self.inst = self.c.get("/api/sample/?seed=7&n_emp=5&n_days=7").json()["instance"]

    def test_generate_repair_adopt_confirm(self):
        r = self.c.post("/api/schedules/", {"instance": self.inst, "alternatives": 1}, format="json")
        self.assertEqual(r.status_code, 201)
        v = r.json()
        self.assertTrue(v["validation_passed"])
        a = v["metrics"]["assignments"][0]

        r = self.c.post(f"/api/schedules/{v['id']}/repair/",
                        {"absences": [{"employee": a["employee"], "date": a["date"]}]}, format="json")
        self.assertEqual(r.status_code, 201)
        props = r.json()["proposals"]
        best = props[0]
        self.assertIn("input_snapshot", best)   # 조율안 미리보기에 필요
        if best["metrics"]["validation_passed"]:
            self.assertGreaterEqual(best["metrics"]["objective_values"]["C"], 1)
            r = self.c.post(f"/api/proposals/{best['id']}/adopt/", {}, format="json")
            self.assertEqual(r.status_code, 201)
            nv = r.json()
            self.assertEqual(nv["parent"], v["id"])
            r = self.c.post(f"/api/schedules/{nv['id']}/confirm/", {}, format="json")
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.json()["confirmed"])

    def test_confirm_blocked_without_policy_review(self):
        inst = dict(self.inst, policy={"weekly_holiday_confirmed": False, "contract_minimum_verified": True})
        v = self.c.post("/api/schedules/", {"instance": inst}, format="json").json()
        r = self.c.post(f"/api/schedules/{v['id']}/confirm/", {}, format="json")
        self.assertEqual(r.status_code, 409)
        r = self.c.post(f"/api/schedules/{v['id']}/confirm/", {"weekly_holiday_confirmed": True}, format="json")
        self.assertEqual(r.status_code, 200)

    def test_infeasible_has_diagnosis_and_no_assignment(self):
        inst = dict(self.inst, unavailable=[{"employee": e["id"], "date": self.inst["dates"][0]}
                                            for e in self.inst["employees"]])
        inst["staffing"] = [dict(s, min=max(1, s["min"]), target=max(1, s["target"])) for s in inst["staffing"]]
        v = self.c.post("/api/schedules/", {"instance": inst}, format="json").json()
        self.assertEqual(v["status"], "INFEASIBLE")
        self.assertIsNone(v["metrics"]["assignments"])
        self.assertFalse(v["validation_passed"])
        self.assertIn("diagnosis", v["metrics"])

    def test_robustness_compare_diagnose(self):
        small = self.c.get("/api/sample/?seed=3&n_emp=4&n_days=4").json()["instance"]
        bad = self.c.post("/api/schedules/", {"instance": small}, format="json").json()
        if not bad["validation_passed"]:
            self.assertEqual(self.c.post(f"/api/schedules/{bad['id']}/robustness/", {}, format="json").status_code, 400)
        v = self.c.post("/api/schedules/", {"instance": self.inst}, format="json").json()
        r = self.c.post(f"/api/schedules/{v['id']}/robustness/", {}, format="json").json()
        s = r["single_absence"]
        self.assertEqual(s["total"], s["success"] + s["failure"] + s["unresolved"])
        self.assertTrue(all(0 <= x["risk"] <= 1 for x in r["binomial_risk"]))

        r = self.c.post("/api/compare/", {"instance": small}, format="json").json()
        self.assertEqual(set(r), {"cpsat", "greedy", "exhaustive"})
        if r["cpsat"]["status"] == "OPTIMAL" and r["exhaustive"].get("status") == "OPTIMAL":
            self.assertEqual(r["cpsat"]["objective_values"], r["exhaustive"]["objective_values"])

        r = self.c.post("/api/diagnose/", {"instance": small}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertIn(r.json()["conflict"]["status"], ("NOT_INFEASIBLE", "CONFLICT_FOUND"))

    def test_leave_review(self):
        v = self.c.post("/api/schedules/", {"instance": self.inst}, format="json").json()
        e, d = self.inst["employees"][0]["id"], self.inst["dates"][2]
        r = self.c.post(f"/api/schedules/{v['id']}/leave-review/",
                        {"requests": [{"employee": e, "date": d}]}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertIn("with_leave", r.json()["analysis_result"])

    def test_request_validation(self):
        # 직렬화 단계 오류: 필드별 오류로 400
        r = self.c.post("/api/schedules/", {"instance": self.inst, "mode": "NOPE"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("mode", r.json())
        bad = dict(self.inst, shifts=[dict(self.inst["shifts"][0], end="07:00")])
        r = self.c.post("/api/schedules/", {"instance": bad}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("instance", r.json())
        r = self.c.post("/api/schedules/", {"instance": self.inst, "solver": "greedy", "alternatives": 1},
                        format="json")
        self.assertEqual(r.status_code, 400)

        v = self.c.post("/api/schedules/", {"instance": self.inst}, format="json").json()
        r = self.c.post(f"/api/schedules/{v['id']}/repair/",
                        {"absences": [{"employee": "NOBODY", "date": self.inst["dates"][0]}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("absences", r.json())
        r = self.c.patch(f"/api/leave-reviews/999/", {"decision": "APPROVED"}, format="json")
        self.assertEqual(r.status_code, 404)

    def test_leave_decision_choices(self):
        v = self.c.post("/api/schedules/", {"instance": self.inst}, format="json").json()
        e, d = self.inst["employees"][0]["id"], self.inst["dates"][1]
        lr = self.c.post(f"/api/schedules/{v['id']}/leave-review/",
                         {"requests": [{"employee": e, "date": d}]}, format="json").json()
        r = self.c.patch(f"/api/leave-reviews/{lr['id']}/", {"decision": "REJECTED"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.c.patch(f"/api/leave-reviews/{lr['id']}/", {"decision": "APPROVED"}, format="json")
        self.assertEqual(r.json()["decision"], "APPROVED")
        self.assertEqual(self.c.put(f"/api/leave-reviews/{lr['id']}/", {}, format="json").status_code, 405)

    def test_confirmed_version_cannot_be_deleted(self):
        inst = dict(self.inst, policy={"weekly_holiday_confirmed": True, "contract_minimum_verified": True})
        v = self.c.post("/api/schedules/", {"instance": inst}, format="json").json()
        self.assertEqual(self.c.post(f"/api/schedules/{v['id']}/confirm/", {}, format="json").status_code, 200)
        self.assertEqual(self.c.post(f"/api/schedules/{v['id']}/confirm/", {}, format="json").status_code, 409)
        self.assertEqual(self.c.delete(f"/api/schedules/{v['id']}/").status_code, 409)

    def test_scenarios_through_api(self):
        scs = {s["key"]: s for s in self.c.get("/api/scenarios/").json()}
        self.assertEqual(set(scs), {"A", "B", "C", "D", "E", "G"})
        d = scs["D"]
        v = self.c.post("/api/schedules/", {"instance": d["instance"], "mode": d["mode"]}, format="json").json()
        self.assertEqual(v["objective_values"]["C"], 2)
        g = scs["G"]
        self.assertEqual(self.c.post("/api/schedules/", {"instance": g["instance"]}, format="json").status_code, 400)
