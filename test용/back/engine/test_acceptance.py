"""기획서 인수 테스트(A~E, G) — 근무표 조정 로직 검증.

python -m unittest engine.test_acceptance -v    또는    python manage.py test engine
"""
import unittest

from engine import scenarios as sc
from engine.cpsat_engine import analyze_leave, find_alternatives, solve
from engine.result import assignment_from_result
from engine.validator import check_assignment


def days_worked(a, e):
    return sum(1 for d in sc.DATES if a[e, d] is not None)


class A_InitialGenerate(unittest.TestCase):
    """명세 GENERATE=lexmin(D,P,F,O)와 인수 기준 A(28배정)가 충돌한다.

    28배정이면 4일·5일 근무자가 섞여 F=200이 불가피하므로, F를 O보다 먼저 최소화하면
    전원 5일(30배정, O=2, F=0)이 최적이 된다. 순서 결정 전까지 두 동작을 모두 기록한다.
    """

    def test_spec_order_overstaffs_for_fairness(self):
        r = solve(sc.get("A"), "GENERATE")
        self.assertEqual(r["status"], "OPTIMAL")
        self.assertEqual(len(r["assignments"]), 30)
        self.assertEqual((r["objective_values"]["F"], r["objective_values"]["O"]), (0, 2))

    @unittest.expectedFailure
    def test_a_with_spec_order(self):
        self._check_acceptance(None)

    def test_a_with_overstaff_before_fairness(self):
        self._check_acceptance(["D", "P", "O", "F"])

    def _check_acceptance(self, order):
        inst = sc.get("A")
        r = solve(inst, "GENERATE", order=order)
        self.assertEqual(r["status"], "OPTIMAL")
        self.assertTrue(r["validation_passed"])
        a = assignment_from_result(r, inst)
        self.assertEqual(len(r["assignments"]), 28)                                   # 28배정
        self.assertEqual(sum(480 for s in a.values() if s), 224 * 60)                 # 224시간
        self.assertTrue(all(4 <= days_worked(a, e) <= 5 for e in sc.EMPLOYEES))       # 직원 4~5일
        self.assertEqual(r["objective_values"]["D"], 0)
        self.assertIsNone(r["objective_values"]["C"])                                 # 기준 없음 → C,W null
        self.assertTrue(r["confirmable"])


class B_TemporaryOffShortage(unittest.TestCase):
    def test_b_infeasible_with_diagnosis(self):
        r = solve(sc.get("B"), "GENERATE")
        self.assertEqual(r["status"], "INFEASIBLE")
        self.assertIsNone(r["assignments"])
        self.assertFalse(r["validation_passed"])

        diag = r["diagnosis"]
        day = [p for p in diag["pre_diagnosis"] if p["type"] == "DAY_HEADCOUNT"]
        self.assertEqual(day, [{"type": "DAY_HEADCOUNT", "date": sc.FRI, "need": 4, "available": 3}])

        conflict = diag["conflict"]
        self.assertEqual(conflict["status"], "CONFLICT_FOUND")
        self.assertEqual({g["name"] for g in conflict["groups"]}, {
            f"min_staff:{sc.FRI}:AM", f"min_staff:{sc.FRI}:PM",
            f"unavailable:E4:{sc.FRI}", f"unavailable:E5:{sc.FRI}", f"unavailable:E6:{sc.FRI}",
        })
        self.assertTrue(conflict["subset_minimal"])

        self.assertEqual(diag["shortage"]["total_shortage"], 1)
        self.assertFalse(diag["shortage"]["confirmable"])

    def test_b_feasible_after_consent(self):
        # E6이 임시 휴무 해제에 동의 → 가능
        r = solve(sc.scenario_b(relaxed=("E6",)), "GENERATE")
        self.assertIn(r["status"], ("OPTIMAL", "FEASIBLE"))
        self.assertTrue(r["validation_passed"])
        a = {(x["employee"], x["date"]): x["shift"] for x in r["assignments"]}
        self.assertIsNotNone(a.get(("E6", sc.FRI)))


class C_LeaveConcentration(unittest.TestCase):
    def test_c(self):
        inst = sc.get("C")
        out = analyze_leave(inst, [sc.C_NEW_REQUEST])
        self.assertTrue(out["without_leave"]["validation_passed"])                    # 확정 연차 2명만: 가능
        w = out["with_leave"]
        self.assertEqual(w["status"], "INFEASIBLE")                                   # 신규 반영: 불가능
        self.assertEqual(w["diagnosis"]["shortage"]["total_shortage"], 1)             # 부족 1명
        # 자동 반려 금지: 원 입력은 변경되지 않고, 신청은 '반영 시나리오'로만 다뤄진다
        self.assertNotIn(sc.C_NEW_REQUEST, inst.unavailable)
        self.assertEqual(out["requests"], [{"employee": "E3", "date": sc.C_DAY}])
        self.assertNotIn("decision", out)


class D_EmergencyAbsenceRepair(unittest.TestCase):
    def setUp(self):
        self.inst = sc.get("D")
        self.r = solve(self.inst, "REPAIR")
        self.a = assignment_from_result(self.r, self.inst)
        self.base = self.inst.baseline

    def test_minimal_change(self):
        r = self.r
        self.assertEqual(r["status"], "OPTIMAL")
        self.assertTrue(r["validation_passed"])
        self.assertEqual(r["objective_values"]["C"], 2)                               # 2개 직원-일 변경
        self.assertEqual(len(r["assignments"]), 28)
        kept = sum(1 for k, s in self.base.items() if s is not None and self.a[k] == s)
        self.assertEqual(kept, 27)                                                    # 기존 27개 유지

    def test_who_changes(self):
        changed = {k: (self.base[k], self.a[k]) for k in self.a if self.a[k] != self.base[k]}
        self.assertEqual(changed, {("E1", sc.FRI): ("AM", None), ("E5", sc.FRI): (None, "AM")})
        d = self.r["solution_metrics"]["detail"]
        self.assertEqual((d["C_forced"], d["C_voluntary"]), (1, 1))                   # 강제/자발 구분
        # 동의 필요 직원 = 자발적 변경 대상 (결근자 본인 제외)
        consent = {e for (e, dd) in changed if (e, dd) not in self.inst.unavailable}
        self.assertEqual(consent, {"E5"})

    def test_fixed_and_hard_constraints_kept(self):
        for k, s in self.inst.fixed.items():
            self.assertEqual(self.a[k], s)                                            # 완료/진행 근무 고정
        self.assertEqual(check_assignment(self.inst, self.a), [])

    def test_alternatives_are_distinct_and_valid(self):
        alts = find_alternatives(self.inst, "REPAIR", self.r, k=2)
        seen = [self.a]
        for alt in alts["alternatives"]:
            self.assertTrue(alt["validation_passed"])
            b = assignment_from_result(alt, self.inst)
            self.assertNotIn(b, seen)                                                 # 서로 다른 조율안
            self.assertGreaterEqual(alt["objective_values"]["C"], 2)                  # 기본 해보다 변경 적지 않음
            seen.append(b)
        if len(alts["alternatives"]) < 2:
            self.assertIn(alts["reason"], ("NO_CANDIDATE", "TIMEOUT"))


class E_NoSubstitute(unittest.TestCase):
    def test_e(self):
        r = solve(sc.get("E"), "REPAIR")
        self.assertEqual(r["status"], "INFEASIBLE")
        self.assertIsNone(r["assignments"])
        self.assertFalse(r["confirmable"])                                            # 확정 차단
        self.assertEqual(r["diagnosis"]["shortage"]["total_shortage"], 1)


class G_InvalidBreak(unittest.TestCase):
    def test_g(self):
        r = solve(sc.get("G"), "GENERATE")
        self.assertEqual(r["status"], "MODEL_INVALID")
        self.assertTrue(any("휴게" in e for e in r["input_errors"]))
        self.assertIsNone(r["assignments"])


if __name__ == "__main__":
    unittest.main()
