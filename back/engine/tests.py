"""엔진 단위 테스트 (Django 불필요).

python -m unittest engine.tests    또는    python manage.py test engine
"""
import unittest

from engine import solve_exhaustive, solve_greedy
from engine.cpsat_engine import solve
from engine.generator import random_instance
from engine.result import assignment_from_result
from engine.validator import check_assignment


class EngineCrossCheck(unittest.TestCase):
    """P0: 소규모 완전탐색과 동일 목적벡터 대조 + 독립 검사기."""

    def test_cpsat_matches_exhaustive(self):
        for seed in range(8):
            for mode, baseline in (("GENERATE", False), ("REPAIR", True)):
                inst = random_instance(seed, n_emp=3, n_days=3, with_baseline=baseline)
                ex = solve_exhaustive(inst, mode)
                cp = solve(inst, mode, with_diagnosis=False)
                self.assertEqual(ex["status"] == "OPTIMAL", cp["status"] == "OPTIMAL", (seed, mode))
                if cp["status"] == "OPTIMAL":
                    self.assertTrue(cp["validation_passed"])
                    for k in cp["objective_order"]:
                        self.assertEqual(cp["objective_values"][k], ex["objective_values"][k], (seed, mode, k))

    def test_greedy_solutions_pass_checker(self):
        for seed in range(8):
            inst = random_instance(seed, n_emp=4, n_days=5)
            r = solve_greedy(inst)
            if r["status"] == "FEASIBLE":
                self.assertEqual(check_assignment(inst, assignment_from_result(r, inst)), [])
            else:
                self.assertIsNone(r["assignments"])


if __name__ == "__main__":
    unittest.main()
