"""도메인 로직: 엔진 호출·재검증·저장. 뷰는 요청 검증과 응답만 담당한다."""
import copy

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from engine import Instance, solve_exhaustive, solve_greedy
from engine.cpsat_engine import analyze_leave, find_alternatives, solve
from engine.model import confirmation_blockers
from engine.result import assignment_from_result
from engine.robustness import single_absence_test, staffing_risk
from engine.validator import check_assignment

from .models import AdjustmentProposal, AdjustmentRequest, LeaveReview, ScheduleVersion


class Conflict(APIException):
    status_code = 409
    default_detail = "현재 상태와 충돌합니다."
    default_code = "conflict"


class ConfirmationBlocked(Exception):
    """확정 차단: 위반·차단 사유를 그대로 응답에 싣는다."""

    def __init__(self, violations, blockers):
        super().__init__("확정 차단")
        self.violations, self.blockers = violations, blockers


# ---------------------------------------------------------------- helpers
def run_solver(inst, mode, solver):
    if solver == "greedy":
        return solve_greedy(inst, mode)
    if solver == "exhaustive":
        try:
            return solve_exhaustive(inst, mode)
        except ValueError as exc:           # 조합 한도 초과
            raise ValidationError({"solver": [str(exc)]})
    return solve(inst, mode)


def _params_snapshot(inst, mode, solver):
    return {"mode": mode, "solver": solver, "seed": inst.params.seed,
            "time_limit_ms": inst.params.time_limit_ms, "gamma": inst.params.gamma}


def require_assignment(version):
    if not version.metrics.get("validation_passed") or not version.metrics.get("assignments"):
        raise ValidationError({"detail": "검증을 통과한 배정이 없는 버전입니다."})


def instance_with_baseline(version):
    """버전의 입력 스냅샷 + 그 버전의 배정을 기준 근무표(x⁰)로."""
    require_assignment(version)
    inst = Instance.from_dict(version.input_snapshot)
    inst.baseline = assignment_from_result(version.metrics, inst)
    return inst


def _check_cells(cells, inst, field):
    """직원·날짜가 해당 근무표 입력에 존재하는지."""
    emps, dates = set(inst.employee_ids), set(inst.dates)
    bad = [f"{e} {d}" for e, d in cells if e not in emps or d not in dates]
    if bad:
        raise ValidationError({field: [f"근무표에 없는 직원·날짜: {', '.join(bad)}"]})


def _save_proposals(req, inst, base_revision, results, start_rank):
    snap = inst.to_dict()
    for rank, r in enumerate(results, start=start_rank):
        AdjustmentProposal.objects.create(request=req, rank=rank, input_snapshot=snap,
                                          base_revision=base_revision, metrics=r)


# ---------------------------------------------------------------- 생성
def generate_version(*, instance, mode, solver, alternatives, title=""):
    res = run_solver(instance, mode, solver)
    alts = None
    if alternatives and res["validation_passed"]:
        alts = find_alternatives(instance, mode, res, k=alternatives)

    with transaction.atomic():
        v = ScheduleVersion.objects.create(
            title=title or f"{mode} {timezone.localtime():%m-%d %H:%M}",
            mode=mode, solver=solver, status=res["status"],
            input_snapshot=instance.to_dict(), input_revision=res["input_revision"], metrics=res,
        )
        if alts is not None:
            req = AdjustmentRequest.objects.create(
                schedule_version=v, reason="생성 대안",
                event_parameters={"type": "ALTERNATIVES", **_params_snapshot(instance, mode, solver),
                                  "alternatives_reason": alts["reason"], "runtime_ms": alts["runtime_ms"]},
            )
            _save_proposals(req, instance, v.input_revision, alts["alternatives"], start_rank=1)
    return v


# ---------------------------------------------------------------- 확정
def confirm_version(version, *, weekly_holiday_confirmed=None, contract_minimum_verified=None):
    """저장 revision 일치 → 담당자 검토 항목 반영 → hard 조건 재검사 → 차단 사유 없을 때만 확정."""
    if version.confirmed:
        raise Conflict("이미 확정된 버전입니다.")
    require_assignment(version)
    inst = Instance.from_dict(version.input_snapshot)
    if inst.revision() != version.input_revision:
        raise Conflict("입력 revision 불일치: 스냅샷이 변경되었습니다.")

    if weekly_holiday_confirmed is not None:
        inst.policy.weekly_holiday_confirmed = weekly_holiday_confirmed
    if contract_minimum_verified is not None:
        inst.policy.contract_minimum_verified = contract_minimum_verified

    violations = check_assignment(inst, assignment_from_result(version.metrics, inst))
    blockers = confirmation_blockers(inst)
    if version.status == "UNKNOWN_WITH_FALLBACK":
        blockers.append("SEARCH_INCOMPLETE: 시간 초과로 이전 단계 해를 반환")
    if violations or blockers:
        raise ConfirmationBlocked(violations, blockers)

    rev = inst.revision()
    version.input_snapshot, version.input_revision = inst.to_dict(), rev
    version.metrics = dict(version.metrics, confirmable=True, confirmation_blockers=[], input_revision=rev)
    version.confirmed, version.confirmed_at = True, timezone.now()
    version.save()
    return version


def delete_version(version):
    if version.confirmed:
        raise Conflict("확정된 버전은 삭제할 수 없습니다.")
    version.delete()


# ---------------------------------------------------------------- 조율
def repair_version(version, *, absences, mode, alternatives, today=None, reason=""):
    """결근·불가 이벤트 → REPAIR(lexmin C,W,D,P,F,O) 재배정 + 대안."""
    inst = instance_with_baseline(version)
    _check_cells(absences, inst, "absences")
    inst.unavailable = set(inst.unavailable) | set(absences)
    if today:
        inst.today = today.isoformat()

    res = solve(inst, mode)
    alts = {"alternatives": [], "reason": None, "runtime_ms": 0}
    if alternatives:
        alts = find_alternatives(inst, mode, res, k=alternatives) if res["validation_passed"] \
            else dict(alts, reason="NO_BASE_SOLUTION")

    with transaction.atomic():
        req = AdjustmentRequest.objects.create(
            schedule_version=version, reason=reason,
            event_parameters={"type": "ABSENCE",
                              "absences": [{"employee": e, "date": d} for e, d in absences],
                              "today": inst.today, **_params_snapshot(inst, mode, "cpsat"),
                              "alternatives_reason": alts["reason"], "runtime_ms": alts["runtime_ms"]},
        )
        _save_proposals(req, inst, version.input_revision, [res] + alts["alternatives"], start_rank=0)
    return req


def adopt_proposal(proposal, *, title=""):
    """조율안 채택 → 새 ScheduleVersion. 기준 revision·hard 조건을 다시 확인한다."""
    base = proposal.request.schedule_version
    if proposal.adopted_version_id:
        raise Conflict(f"이미 채택된 조율안입니다 (버전 #{proposal.adopted_version_id}).")
    if base.input_revision != proposal.base_revision:
        raise Conflict("기준 버전이 변경되어 조율안이 무효입니다.")
    inst = Instance.from_dict(proposal.input_snapshot)
    assign = assignment_from_result(proposal.metrics, inst)
    if assign is None or check_assignment(inst, assign):
        raise ValidationError({"detail": "검증을 통과하지 못한 조율안입니다."})

    with transaction.atomic():
        nv = ScheduleVersion.objects.create(
            title=title or f"{base.title} → 조율안 #{proposal.rank}",
            parent=base, mode=proposal.metrics["mode"], solver="cpsat",
            status=proposal.metrics["status"], input_snapshot=proposal.input_snapshot,
            input_revision=proposal.metrics["input_revision"], metrics=proposal.metrics,
        )
        proposal.adopted_version = nv
        proposal.save(update_fields=["adopted_version"])
    return nv


# ---------------------------------------------------------------- 연차·강건성
def review_leave(version, *, requests):
    """연차 신청 반영/미반영 독립 시나리오 비교. 결정은 담당자가 한다."""
    inst = instance_with_baseline(version)
    _check_cells(requests, inst, "requests")
    result = analyze_leave(inst, requests)
    return LeaveReview.objects.create(schedule_version=version, requests=result["requests"],
                                      analysis_result=result)


def robustness(version, *, p, time_limit_ms):
    """P1 단일 결근 시험 + P2 이항 위험(가정 결근 확률 p)."""
    require_assignment(version)
    inst = Instance.from_dict(version.input_snapshot)
    return {
        "single_absence": single_absence_test(copy.deepcopy(inst), version.metrics, time_limit_ms=time_limit_ms),
        "binomial_risk": staffing_risk(inst, version.metrics, p),
        "note": "p는 동일·독립 결근 가정값이며 개인 결근 확률 추정·직원 평가에 쓰지 않음",
    }
