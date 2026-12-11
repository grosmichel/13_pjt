"""CP-SAT 운영 엔진: 모드별 사전식 최적화, 불가능 진단, 대안 탐색, 연차 시나리오.

요구: ortools >= 9.10 (snake_case API)

사전식 계산 규칙(명세 ①)
- 단계 OPTIMAL → 값 고정 후 다음 단계
- 단계 FEASIBLE → incumbent·bound 기록, 이후 단계 NOT_RUN, 최적 보장 없음
- 단계 UNKNOWN(새 해 없음) → 첫 단계면 UNKNOWN, 이후 단계면 직전 검증 해를 UNKNOWN_WITH_FALLBACK으로 반환
- MODEL_INVALID는 입력/구현 오류로 분리
- 전체 time_limit_ms를 단계들이 잔여 시간으로 공유
"""
from __future__ import annotations

import math
import time

import ortools
from ortools.sat.python import cp_model

from .model import LEGAL_DAILY_CAP, Instance, coverage_segments, validate_instance, week_of
from .result import SOLUTION_STATUSES, build_result, objective_order
from .validator import compute_metrics

SOLVER_VERSION = f"ortools-cp-sat {ortools.__version__}"


def _lit_index(v) -> int:
    idx = v.index
    return idx() if callable(idx) else idx


class ScheduleModel:
    """운영 모델·진단 모델 공통 빌더.

    assumptions=True : hard 제약 그룹마다 assumption literal을 연결 (충돌 분석 전용)
    shortage=True    : 최소 인원·자격·동시간 인원에 부족 변수 u를 둔 진단 모델 (확정 불가)
    """

    def __init__(self, inst: Instance, *, assumptions: bool = False, shortage: bool = False):
        self.inst = inst
        self._shortage = shortage
        self.m = cp_model.CpModel()
        self.groups: dict[str, cp_model.IntVar] = {}
        self.use_assumptions = assumptions
        self.shortage_vars: dict[str, cp_model.IntVar] = {}
        m = self.m
        E, D, S = inst.employee_ids, inst.dates, inst.shift_ids
        h = {s.id: s.work_minutes for s in inst.shifts}
        quals = {e.id: set(e.qualifications) for e in inst.employees}

        self.x = {(e, d, s): m.new_bool_var(f"x[{e},{d},{s}]") for e in E for d in D for s in S}
        x = self.x
        for e in E:
            for d in D:
                m.add_at_most_one(x[e, d, s] for s in S)          # 1일 1교대
        self.n = {(d, s): sum(x[e, d, s] for e in E) for d in D for s in S}

        # --- hard 제약 (그룹 이름 = 충돌 설명 단위) ---
        for (e, d) in sorted(inst.unavailable):
            self._hard(f"unavailable:{e}:{d}", sum(x[e, d, s] for s in S) == 0)
        for (e, d), s0 in sorted(inst.fixed.items(), key=str):
            if s0 is None:
                self._hard(f"fixed:{e}:{d}", sum(x[e, d, s] for s in S) == 0)
            else:
                self._hard(f"fixed:{e}:{d}", x[e, d, s0] == 1)
        for d in D:
            for s in S:
                req = inst.min_staff.get((d, s), 0)
                if req > 0:
                    self._demand(f"min_staff:{d}:{s}", self.n[d, s], req)
        for (d, s, k), req in sorted(inst.qual_min.items()):
            if req > 0:
                self._demand(f"qual_min:{d}:{s}:{k}", sum(x[e, d, s] for e in E if k in quals[e]), req)
        for c in inst.coverage:
            if c.min_count <= 0:
                continue
            for lo, hi, working in coverage_segments(inst, c):
                expr = sum(x[e, c.date, s] for e in E for s in working
                           if c.qualification is None or c.qualification in quals[e])
                # 같은 요구의 조각들은 하나의 그룹 literal을 공유
                self._demand(f"coverage:{c.key}", expr, c.min_count, sub=f"{lo}-{hi}")
        for e in E:
            for w in inst.weeks:
                rhs = inst.weekly_limit(e) - inst.existing_minutes.get((e, w), 0)
                planned = sum(h[s] * x[e, d, s] for d in inst.dates_in_week(w) for s in S)
                self._hard(f"weekly_cap:{e}:{w}", planned <= rhs)

        self.exprs = self._objectives()

    # ---------- 제약 헬퍼 ----------
    def _lit(self, name: str):
        if name not in self.groups:
            self.groups[name] = self.m.new_bool_var(f"A[{name}]")
        return self.groups[name]

    def _hard(self, name: str, ct_expr):
        ct = self.m.add(ct_expr)
        if self.use_assumptions:
            ct.only_enforce_if(self._lit(name))

    def _demand(self, name: str, expr, req: int, sub: str = ""):
        expr = self._as_expr(expr, f"{name}@{sub}")   # 자격자 0명 등으로 빈 합(int)이 되는 경우
        if self._shortage:
            key = name + (f"@{sub}" if sub else "")
            u = self.m.new_int_var(0, req, f"u[{key}]")
            self.shortage_vars[key] = u
            self.m.add(expr + u >= req)
        else:
            self._hard(name, expr >= req)

    # ---------- 목적 식 (모두 정확한 등식으로 정의 → 단계 값 = 독립 재계산 값) ----------
    def _const(self, c: int):
        return self.m.new_constant(c)

    def _max0(self, expr, lo: int, hi: int, name: str):
        """v = max(0, expr), expr ∈ [lo, hi]."""
        m = self.m
        aux = m.new_int_var(lo, hi, f"aux[{name}]")
        m.add(aux == expr)
        v = m.new_int_var(0, max(0, hi), name)
        m.add_max_equality(v, [aux, self._const(0)])
        return v

    def _objectives(self) -> dict:
        inst, m, x = self.inst, self.m, self.x
        E, D, S = inst.employee_ids, inst.dates, inst.shift_ids
        nE = len(E)
        h = {s.id: s.work_minutes for s in inst.shifts}
        ex: dict = {}

        dv, ov, rv = [], [], []
        for d in D:
            for s in S:
                t = inst.target_staff.get((d, s), 0)
                dv.append(self._max0(t - self.n[d, s], t - nE, t, f"Dslot[{d},{s}]"))
                ov.append(self._max0(self.n[d, s] - t, -t, nE - t, f"Oslot[{d},{s}]"))
                mn = inst.min_staff.get((d, s), 0)
                if mn > 0:
                    r = mn + inst.params.gamma
                    rv.append(self._max0(r - self.n[d, s], r - nE, r, f"Rslot[{d},{s}]"))
        ex["D"], ex["O"], ex["R"] = sum(dv), sum(ov), sum(rv)

        p_terms = [w * sum(x[e, d, s] for s in S) for (e, d), w in inst.want_off.items()]
        p_terms += [w * (1 - x[e, d, s]) for (e, d, s), w in inst.want_shift.items()]
        ex["P"] = sum(p_terms)

        f_terms = []
        for w in inst.weeks:
            qs = []
            for e in E:
                B = inst.fairness_B(e, w)
                if B <= 0:
                    continue
                base = inst.existing_minutes.get((e, w), 0)
                T = base + sum(h[s] * x[e, d, s] for d in inst.dates_in_week(w) for s in S)
                tmax = base + LEGAL_DAILY_CAP * len(inst.dates_in_week(w))
                q = m.new_int_var(0, (1000 * tmax) // B, f"q[{e},{w}]")
                m.add(B * q <= 1000 * T)                 # B*q ≤ 1000*T ≤ B*(q+1)−1
                m.add(1000 * T <= B * q + B - 1)
                qs.append((q, (1000 * tmax) // B))
            if len(qs) >= 2:
                ub = max(u for _, u in qs)
                qmax = m.new_int_var(0, ub, f"qmax[{w}]")
                qmin = m.new_int_var(0, ub, f"qmin[{w}]")
                m.add_max_equality(qmax, [q for q, _ in qs])
                m.add_min_equality(qmin, [q for q, _ in qs])
                f_terms.append(qmax - qmin)
        ex["F"] = sum(f_terms)

        if inst.baseline is not None:
            c_terms, w_terms = [], []
            self.z = {}
            for e in E:
                for d in D:
                    b0 = inst.baseline.get((e, d))
                    diffs = [(1 - x[e, d, s]) if s == b0 else x[e, d, s] for s in S]
                    z = m.new_bool_var(f"z[{e},{d}]")
                    for t in diffs:
                        m.add(z >= t)
                    m.add(z <= sum(diffs))               # z = 1 iff 교대 벡터가 기준과 다름
                    self.z[e, d] = z
                    c_terms.append(z)
                    w_terms.append(inst.change_weight(e, d) * z)
            ex["C"], ex["W"] = sum(c_terms), sum(w_terms)
        return {k: self._as_expr(v, k) for k, v in ex.items()}

    def _as_expr(self, v, name):
        if isinstance(v, int):
            return self.m.new_int_var(v, v, f"const[{name}]")
        return v

    # ---------- 해 추출 ----------
    def assignment(self, solver: cp_model.CpSolver) -> dict:
        inst = self.inst
        a = {}
        for e in inst.employee_ids:
            for d in inst.dates:
                a[e, d] = next((s for s in inst.shift_ids if solver.value(self.x[e, d, s])), None)
        return a

    def hint(self, assign: dict):
        self.m.clear_hints()
        for (e, d, s), var in self.x.items():
            self.m.add_hint(var, 1 if assign.get((e, d)) == s else 0)

    def forbid(self, assign: dict):
        """대안 다양성: 적어도 한 직원-일의 교대 벡터가 assign과 달라야 함."""
        terms = [(1 - var) if assign.get((e, d)) == s else var for (e, d, s), var in self.x.items()]
        self.m.add(sum(terms) >= 1)


def _solver(inst: Instance, remaining_ms: float, workers: int | None = None) -> cp_model.CpSolver:
    sv = cp_model.CpSolver()
    sv.parameters.max_time_in_seconds = max(0.01, remaining_ms / 1000)
    sv.parameters.random_seed = inst.params.seed
    sv.parameters.num_workers = workers or inst.params.num_workers
    return sv


# =====================================================================
# 사전식 최적화
# =====================================================================
def solve(inst: Instance, mode: str = "GENERATE", order: list[str] | None = None,
          forbid: list[dict] | None = None, with_diagnosis: bool = True) -> dict:
    t0 = time.perf_counter()
    seq = objective_order(inst, mode, order)
    errs = validate_instance(inst)
    if errs:
        return build_result(inst, mode, "MODEL_INVALID", None, [], 0, "cp-sat", SOLVER_VERSION, seq,
                            {"input_errors": errs})

    model = ScheduleModel(inst)
    for a in forbid or []:
        model.forbid(a)

    budget = inst.params.time_limit_ms
    stages: list[dict] = []
    best: dict | None = None
    status = "OPTIMAL"

    for i, key in enumerate(seq):
        remaining = budget - (time.perf_counter() - t0) * 1000
        if remaining <= 0:
            stages += [{"name": k, "status": "NOT_RUN", "value": None, "bound": None} for k in seq[i:]]
            status = "FEASIBLE" if best is not None else "UNKNOWN"
            break
        expr = model.exprs[key]
        model.m.minimize(expr)
        if best is not None:
            model.hint(best)
        sv = _solver(inst, remaining)
        st = sv.solve(model.m)

        if st == cp_model.OPTIMAL:
            val = int(round(sv.objective_value))
            stages.append({"name": key, "status": "OPTIMAL", "value": val, "bound": val})
            best = model.assignment(sv)
            model.m.add(expr == val)              # 최적값 고정
            continue
        if st == cp_model.FEASIBLE:
            val = int(round(sv.objective_value))
            bound = int(math.ceil(sv.best_objective_bound - 1e-9))
            stages.append({"name": key, "status": "FEASIBLE", "value": val, "bound": bound})
            best = model.assignment(sv)
            stages += [{"name": k, "status": "NOT_RUN", "value": None, "bound": None} for k in seq[i + 1:]]
            status = "FEASIBLE"
            break
        if st == cp_model.INFEASIBLE:
            stages.append({"name": key, "status": "INFEASIBLE", "value": None, "bound": None})
            stages += [{"name": k, "status": "NOT_RUN", "value": None, "bound": None} for k in seq[i + 1:]]
            # 첫 단계가 아닌데 불가능 → 고정값 모순(구현 오류)
            status = "INFEASIBLE" if i == 0 else "MODEL_INVALID"
            best = None
            break
        if st == cp_model.MODEL_INVALID:
            stages.append({"name": key, "status": "MODEL_INVALID", "value": None, "bound": None})
            status, best = "MODEL_INVALID", None
            break
        # UNKNOWN: 새 해 없음
        stages.append({"name": key, "status": "UNKNOWN", "value": None, "bound": None})
        stages += [{"name": k, "status": "NOT_RUN", "value": None, "bound": None} for k in seq[i + 1:]]
        status = "UNKNOWN_WITH_FALLBACK" if best is not None else "UNKNOWN"
        break

    ms = int((time.perf_counter() - t0) * 1000)
    extra = {}
    if status == "INFEASIBLE" and with_diagnosis and not forbid:
        extra["diagnosis"] = diagnose(inst)
    return build_result(inst, mode, status, best, stages, ms, "cp-sat", SOLVER_VERSION, seq, extra)


# =====================================================================
# 불가능 진단 (명세 ②, 충돌 분석)
# =====================================================================
def pre_diagnosis(inst: Instance) -> list[dict]:
    """필요조건 위반만 찾는다 (충족해도 가능하다는 보장 없음)."""
    issues = []
    quals = {e.id: set(e.qualifications) for e in inst.employees}
    avail = {d: [e for e in inst.employee_ids if (e, d) not in inst.unavailable] for d in inst.dates}
    for d in inst.dates:
        day_need = sum(inst.min_staff.get((d, s), 0) for s in inst.shift_ids)
        if day_need > len(avail[d]):
            issues.append({"type": "DAY_HEADCOUNT", "date": d, "need": day_need, "available": len(avail[d])})
    for (d, s, k), req in inst.qual_min.items():
        have = sum(1 for e in avail[d] if k in quals[e])
        if req > have:
            issues.append({"type": "QUALIFIED_HEADCOUNT", "date": d, "shift": s, "qualification": k,
                           "need": req, "available": have})
    h = {s.id: s.work_minutes for s in inst.shifts}
    for w in inst.weeks:
        need = sum(inst.min_staff.get((d, s), 0) * h[s] for d in inst.dates_in_week(w) for s in inst.shift_ids)
        cap = sum(max(0, inst.weekly_limit(e) - inst.existing_minutes.get((e, w), 0)) for e in inst.employee_ids)
        if need > cap:
            issues.append({"type": "WEEKLY_MINUTES", "week": w, "need_minutes": need, "capacity_minutes": cap})
    return issues


def conflict_analysis(inst: Instance, time_limit_ms: int = 5000) -> dict:
    """assumption 기반 충분 충돌 집합 → 하나씩 제거하며 재검증.

    INFEASIBLE이 유지될 때만 제거, UNKNOWN은 보류(유지, 미검증).
    모든 단일 제거가 검증된 경우에만 subset_minimal=True. 최소 원소 수는 보장하지 않는다.
    hard 조건 해제는 진단에서만 가상으로 하며 운영 대안에 반영하지 않는다.
    """
    t0 = time.perf_counter()
    model = ScheduleModel(inst, assumptions=True)
    lits = model.groups
    by_index = {_lit_index(v): k for k, v in lits.items()}

    def run(names):
        model.m.clear_assumptions()
        model.m.add_assumptions([lits[n] for n in names])
        rem = time_limit_ms - (time.perf_counter() - t0) * 1000
        sv = _solver(inst, rem, workers=1)    # core 추출은 단일 워커가 안정적
        return sv, sv.solve(model.m)

    sv, st = run(list(lits))
    if st != cp_model.INFEASIBLE:
        return {"status": "NOT_INFEASIBLE" if st in (cp_model.OPTIMAL, cp_model.FEASIBLE) else "UNKNOWN",
                "groups": []}
    core = [by_index[i] for i in sv.sufficient_assumptions_for_infeasibility() if i in by_index]

    current = list(core)
    verified: dict[str, bool | None] = {}
    for g in list(core):
        trial = [c for c in current if c != g]
        _, st2 = run(trial)
        if st2 == cp_model.INFEASIBLE:
            current = trial                    # g 없이도 불가능 → 제거
        elif st2 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            verified[g] = True                 # g가 필요함이 검증됨
        else:
            verified[g] = None                 # UNKNOWN → 보류
    groups = [{"name": g, "necessary_verified": verified.get(g)} for g in current]
    return {
        "status": "CONFLICT_FOUND",
        "groups": groups,
        "subset_minimal": all(v["necessary_verified"] is True for v in groups),
        "note": "포함관계 최소성은 subset_minimal=True일 때만 성립하며, 최소 원소 수는 보장하지 않음",
    }


def shortage_diagnosis(inst: Instance, time_limit_ms: int = 5000) -> dict:
    """u ≥ m − n, u ≥ 0, Σu 최소화. 법률·확정 휴가·가용성은 유지. 결과는 확정 불가."""
    model = ScheduleModel(inst, shortage=True)
    model.m.minimize(model._as_expr(sum(model.shortage_vars.values()), "U"))
    sv = _solver(inst, time_limit_ms)
    st = sv.solve(model.m)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"status": sv.status_name(st), "shortage": None,
                "note": "진단 모델도 해가 없어 인력 부족 수치를 확정하지 않음"}
    short = {k: int(sv.value(u)) for k, u in model.shortage_vars.items() if sv.value(u) > 0}
    return {
        "status": sv.status_name(st),
        "total_shortage": int(round(sv.objective_value)),
        "lower_bound": int(math.ceil(sv.best_objective_bound - 1e-9)),
        "shortage": short,
        "confirmable": False,
        "note": "진단 결과는 배정 가능한 추천안이 아님",
    }


def diagnose(inst: Instance, time_limit_ms: int = 5000) -> dict:
    return {
        "pre_diagnosis": pre_diagnosis(inst),
        "conflict": conflict_analysis(inst, time_limit_ms),
        "shortage": shortage_diagnosis(inst, time_limit_ms),
    }


# =====================================================================
# 대안 탐색 (명세 ③, P0: 검증된 서로 다른 조율안 최대 2개)
# =====================================================================
def find_alternatives(inst: Instance, mode: str, base_result: dict, k: int = 2,
                      order: list[str] | None = None) -> dict:
    from .result import assignment_from_result
    t0 = time.perf_counter()
    base = assignment_from_result(base_result, inst)
    if base is None:
        return {"alternatives": [], "reason": "NO_BASE_SOLUTION", "runtime_ms": 0}
    seq = objective_order(inst, mode, order)
    base_vec = tuple(base_result["solution_metrics"][x] for x in seq)
    found, seen, reason = [], [base], None
    for _ in range(k):
        r = solve(inst, mode, order, forbid=seen, with_diagnosis=False)
        if r["status"] == "INFEASIBLE":
            reason = "NO_CANDIDATE"
            break
        if r["status"] in ("UNKNOWN",):
            reason = "TIMEOUT"
            break
        if r["status"] == "MODEL_INVALID":
            reason = "MODEL_ERROR"
            break
        if r["status"] not in SOLUTION_STATUSES or not r["validation_passed"]:
            reason = "VALIDATION_FAILED"
            break
        a = assignment_from_result(r, inst)
        vec = tuple(r["solution_metrics"][x] for x in seq)
        r["dominated_by_base"] = all(v >= b for v, b in zip(vec, base_vec)) and vec != base_vec
        r["changed_cells"] = sorted(f"{e}|{d}" for (e, d) in a if a[e, d] != base[e, d])
        found.append(r)
        seen.append(a)
    return {"alternatives": found, "reason": reason if len(found) < k else None,
            "runtime_ms": int((time.perf_counter() - t0) * 1000)}


# =====================================================================
# 연차 분석: 신청 반영 여부를 고정한 독립 시나리오
# =====================================================================
def analyze_leave(inst: Instance, requests: list[tuple[str, str]], solver=None) -> dict:
    """연차 거절 여부를 최적화하지 않는다. 반영/미반영 두 시나리오를 각각 계산해 비교만 제공."""
    import copy
    solver = solver or solve
    without = solver(inst, "LEAVE_CHECK")
    applied = copy.deepcopy(inst)
    applied.unavailable |= set(requests)
    with_leave = solver(applied, "LEAVE_CHECK")
    delta = None
    if without["solution_metrics"] and with_leave["solution_metrics"]:
        delta = {k: (with_leave["solution_metrics"][k] - without["solution_metrics"][k])
                 if without["solution_metrics"][k] is not None else None
                 for k in ("C", "W", "D", "P", "F", "O", "R")}
    return {"requests": [{"employee": e, "date": d} for e, d in requests],
            "without_leave": without, "with_leave": with_leave, "metric_delta": delta,
            "note": "법정 권리·승인 휴가는 자동 취소·반려하지 않음. 판단은 담당자."}


def metrics_of(inst: Instance, assign: dict) -> dict:
    return compute_metrics(inst, assign)
