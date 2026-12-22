"""근무표 버전, 조율 및 동의 REST API. 외부 호출은 트랜잭션 밖에서만 한다."""

from calendar import monthrange
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F, Max, OuterRef, Prefetch, Q, Subquery
from django.shortcuts import get_object_or_404
from django.urls import path
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .common import Conflict, Pages, bump, member, page, version_for_work_date
from .models import (
    AdjustmentProposal,
    AdjustmentRequest,
    AssignmentChange,
    Employee,
    EmployeeConsent,
    EmploymentContract,
    ConstraintRule,
    LawVersion,
    LeaveRequest,
    LeaveReview,
    Schedule,
    ScheduleVersion,
    ShiftAssignment,
    Workplace,
)
from .solver_payload import (
    SUCCESS,
    BadResponse,
    assignment_rows,
    confirmed_assignments,
    digest,
    duration,
    json_data,
    payload,
    review_engine_schedule,
    solve,
    valid_check,
)
from .validators import validate_schedule
from .services import (
    verify_leave_ledger,
    approve_with_adjustment,
    cancel_for_adjustment,
    paid_minutes,
    interval_minutes,
)


def guard(request, wid):
    """버전 생성·동의처럼 근무 조건을 변경하지 않는 작업도 사업장 단위로 직렬화한다."""
    Workplace.objects.filter(pk=wid).update(revision=F("revision"))
    return member(request, wid, manager=True).workplace


def check_revision(request, w):
    if not isinstance(request.data, dict):
        raise ValidationError("JSON 객체가 필요합니다.")
    rev = request.data.get("expected_revision")
    if type(rev) is not int:
        raise ValidationError("expected_revision 정수가 필요합니다.")
    if rev != w.revision:
        raise Conflict()


def receipt(request):
    if not isinstance(request.data, dict):
        raise ValidationError("JSON 객체가 필요합니다.")
    key = request.data.get("request_id")
    if not isinstance(key, str) or not key.strip() or len(key) > 100:
        raise ValidationError("request_id 문자열이 필요합니다.")
    return dict(
        key=key, signature=digest([request.path, request.user.id, request.data])
    )


def replay(w, ticket):
    # 새 업무 테이블을 만들지 않고 버전·대안별 처리 이력을 사용한다.
    for model, filters in (
        (ScheduleVersion, dict(schedule__workplace=w)),
        (AdjustmentProposal, dict(request__base_version__schedule__workplace=w)),
    ):
        saved = model.objects.filter(
            Q(metrics__receipt__key=ticket["key"])
            | Q(metrics__confirmation__key=ticket["key"]),
            **filters,
        ).first()
        if saved:
            if ticket not in [
                saved.metrics.get(k) for k in ("receipt", "confirmation")
            ]:
                raise Conflict("다른 요청에 사용한 request_id입니다.")
            if model == ScheduleVersion:
                if saved.status == "discarded":
                    raise Conflict("이 요청의 결과는 삭제된 버전입니다.")
                if saved.metrics.get("adjustment_id"):
                    return Response(
                        adjustment_data(
                            get_adjustment(w.pk, saved.metrics["adjustment_id"])
                        )
                    )
                return Response(version_data(saved))
            return Response(adjustment_data(saved.request))


def checked(data, assignments):
    if not isinstance(assignments, list):
        raise BadResponse()
    for a in assignments:
        if (
            not isinstance(a, dict)
            or set(a) != {"employee_id", "work_date", "shift_id"}
            or type(a["employee_id"]) is not int
            or type(a["shift_id"]) is not int
            or not isinstance(a["work_date"], str)
        ):
            raise BadResponse()
    assignments.sort(key=lambda a: (a["employee_id"], a["work_date"]))
    result = validate_schedule(data, assignments)
    if not result["passed"]:
        raise BadResponse(
            "독립 검증 실패 · "
            + ", ".join(str(v["code"]) for v in result["violations"][:4])
        )
    return result


def assignment_data(qs):
    output = []
    qs = list(qs)
    # 큰 JSON 입력 스냅샷을 배정 행마다 복제하지 않는다.
    versions_by_id = (
        ScheduleVersion.objects.filter(pk__in={a.version_id for a in qs})
        .select_related("schedule")
        .defer("input_snapshot", "applied_rule_snapshot")
        .in_bulk()
    )
    leaves = {}
    for l in LeaveRequest.objects.filter(
        employee_id__in={a.employee_id for a in qs}, status="approved"
    ):
        leaves.setdefault(l.employee_id, []).append((l.start_at, l.end_at))
    for a in qs:
        s = a.shift
        version = versions_by_id[a.version_id]
        start = timezone.make_aware(datetime.combine(a.work_date, s.start_time))
        end = timezone.make_aware(
            datetime.combine(a.work_date, s.end_time)
        ) + timedelta(days=s.cross_midnight)
        collision = any(
            start < right and end > left
            for left, right in leaves.get(a.employee_id, [])
        )
        output.append(
            dict(
                employee_id=a.employee_id,
                shift_id=a.shift_id,
                work_date=a.work_date,
                code=s.code,
                minutes=duration(s),
                leave_conflict=collision,
                schedule_id=version.schedule_id,
                version_id=a.version_id,
                demo_only=version.metrics.get("demo_only", True),
                needs_repair=version.schedule.status == "needs_repair",
            )
        )
    return output


def version_data(v, *, brief=False):
    m = v.metrics
    stale = (
        "revision" in v.input_snapshot
        and v.input_snapshot["revision"] != v.schedule.workplace.revision
        and v.status in ("failed", "draft")
    )
    finalizable = (
        v.status == "draft"
        and v.solver_status in SUCCESS
        and not settings.AI_MOCK
        and m.get("solver_run") is True
        and m.get("mock") is False
        and m.get("demo_only") is True
        and settings.APP_MODE == "demo"
        and v.input_snapshot.get("revision") == v.schedule.workplace.revision
    )
    if brief:
        return dict(
            id=v.pk,
            schedule_id=v.schedule_id,
            version_number=v.version_number,
            status="invalidated" if stale else v.status,
            solver_status=v.solver_status,
            finalizable=finalizable,
            start_date=v.schedule.start_date,
            end_date=v.schedule.end_date,
        )
    return dict(
        id=v.id,
        version_id=v.id,
        parent_version_id=v.parent_version_id,
        schedule_id=v.schedule_id,
        status="invalidated" if stale else v.status,
        solver_status=v.solver_status,
        version_number=v.version_number,
        finalizable=finalizable,
        mock=m.get("mock", not m.get("solver_run")),
        demo_only=m.get("demo_only", True),
        metrics={
            k: value for k, value in m.items() if k not in ("receipt", "confirmation")
        },
        assignments=assignment_data(
            v.shiftassignment_set.select_related("shift").order_by(
                "work_date", "employee_id"
            )
        ),
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def planning_summary(request, wid):
    member(request, wid, manager=True)
    # 직원 수만큼 계약 상세를 내려받지 않고 사업장 범위에서 한 번에 집계한다.
    contracts = EmploymentContract.objects.filter(
        employee__workplace_id=wid, employee__is_active=True
    )
    return Response(
        dict(
            contracted=contracts.values("employee_id").distinct().count(),
            law_articles=LawVersion.objects.count(),
            approved_rules=ConstraintRule.objects.filter(
                workplace_id=wid, status="approved"
            ).count(),
        )
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def schedule_options(request, wid):
    member(request, wid, manager=True)
    versions = (
        ScheduleVersion.objects.filter(
            schedule__workplace_id=wid, status__in=["failed", "draft", "confirmed"]
        )
        .select_related("schedule__workplace")
        .order_by("-id")
    )
    pager = Pages()
    items = pager.paginate_queryset(versions, request)
    return pager.get_paginated_response([version_data(v, brief=True) for v in items])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def versions(request, wid, sid):
    member(request, wid, manager=True)
    s = get_object_or_404(
        Schedule.objects.select_related("workplace").exclude(status="archived"), workplace_id=wid, pk=sid
    )
    pager = Pages()
    items = pager.paginate_queryset(
        s.scheduleversion_set.exclude(status="discarded").order_by("-version_number"), request
    )
    return pager.get_paginated_response([version_data(v) for v in items])


def review_references(value, version_ids):
    if isinstance(value, dict):
        return any(
            (key in {"version_id", "base_version_id", "draft_version_id"} and type(item) is int and item in version_ids)
            or review_references(item, version_ids)
            for key, item in value.items()
        )
    return isinstance(value, list) and any(review_references(item, version_ids) for item in value)


def archive_draft_schedule(schedule):
    """사업장 잠금 안에서 기간 전체를 숨기고 계산 기록을 보존한다."""
    if schedule.status != "draft":
        raise Conflict("확정 이력이 있는 근무표 기간은 삭제할 수 없습니다.")
    versions = schedule.scheduleversion_set.all()
    if versions.exclude(status__in=("draft", "failed", "discarded")).exists():
        raise Conflict("확정 이력이 있는 버전이 포함되어 있습니다.")
    if versions.filter(solver_status="NOT_RUN").exists():
        raise Conflict("시연 원본 버전이 포함된 근무표는 보관해야 합니다.")
    version_ids = set(versions.values_list("pk", flat=True))
    if version_ids:
        if (
            ScheduleVersion.objects.filter(parent_version_id__in=version_ids).exclude(schedule=schedule).exists()
            or AdjustmentRequest.objects.filter(base_version_id__in=version_ids).exists()
        ):
            raise Conflict("다른 근무표나 조율에서 이 기간의 버전을 참조하고 있습니다.")
        reviews = LeaveReview.objects.filter(request__employee__workplace_id=schedule.workplace_id)
        if any(
            review_references(result, version_ids)
            for result in reviews.values_list("analysis_result", flat=True).iterator()
        ):
            raise Conflict("휴가 검토에서 이 기간의 버전을 참조하고 있습니다.")
    versions.exclude(status="discarded").update(status="discarded")
    schedule.status = "archived"
    schedule.save(update_fields=["status"])


@api_view(["DELETE"])
@transaction.atomic
def discard_version(request, wid, sid, vid):
    member(request, wid, manager=True)
    site = guard(request, wid)
    check_revision(request, site)
    version = get_object_or_404(
        ScheduleVersion.objects.select_for_update(), pk=vid, schedule_id=sid,
        schedule__workplace=site,
    )
    if version.status == "discarded":
        return Response(status=204)
    if version.status not in ("draft", "failed") or version.solver_status == "NOT_RUN":
        raise Conflict("확정 이력과 시연 원본은 보관해야 합니다.")
    if ScheduleVersion.objects.filter(parent_version=version).exists() or AdjustmentRequest.objects.filter(base_version=version).exists():
        raise Conflict("다른 버전이나 조율이 이 버전을 참조하고 있습니다.")
    reviews = LeaveReview.objects.filter(request__employee__workplace=site).values_list(
        "analysis_result", flat=True
    ).iterator()
    if any(review_references(result, {vid}) for result in reviews):
        raise Conflict("휴가 검토가 이 버전을 참조하고 있습니다.")
    version.status = "discarded"
    version.save(update_fields=["status"])
    return Response(status=204)


@never_cache
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_calendar(request, wid):
    membership = member(request, wid)
    field = serializers.DateField()
    default_month = timezone.localdate().replace(day=1).isoformat()
    first = field.run_validation(request.query_params.get("month", default_month))
    if first.day != 1 or not 1001 <= first.year <= 9998:
        raise ValidationError("월 시작일을 입력하세요.")
    last = date(first.year, first.month, monthrange(first.year, first.month)[1])
    employee = Employee.objects.filter(
        workplace_id=wid, membership=membership, is_active=True
    ).first()
    if employee is None:
        return Response({"assignments": [], "periods": [], "leaves": [], "shifts": []})
    published = ScheduleVersion.objects.filter(
        schedule__workplace_id=wid, status="confirmed",
        schedule__start_date__lte=last, schedule__end_date__gte=first,
    ).order_by("-pk")
    versions = {}
    for pk, schedule_id, start, end, snapshot, parent_id in published.values_list(
        "id", "schedule_id", "schedule__start_date", "schedule__end_date", "input_snapshot",
        "parent_version_id",
    ):
        versions.setdefault(schedule_id, (pk, start, end, snapshot, parent_id))
    contracts = list(EmploymentContract.objects.filter(
        employee=employee, effective_from__lte=last,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=first)).values_list(
        "effective_from", "effective_to",
    ))
    covered_days = set()
    current_by_day = {}
    parent_by_day = {}
    for pk, start, end, _, parent_id in versions.values():
        for offset in range((min(end, last) - max(start, first)).days + 1):
            day = max(start, first) + timedelta(days=offset)
            if day not in current_by_day:
                current_by_day[day] = pk
                if parent_id:
                    parent_by_day[day] = parent_id
    for pk, start, end, snapshot, _ in versions.values():
        if "employees" in snapshot and not any(row["id"] == employee.id for row in snapshot["employees"]):
            continue
        for effective_from, effective_to in contracts:
            covered_start = max(start, first, effective_from)
            covered_end = min(end, last, effective_to or last)
            for offset in range((covered_end - covered_start).days + 1):
                day = covered_start + timedelta(days=offset)
                if current_by_day.get(day) == pk:
                    covered_days.add(day)
    periods = []
    for day in sorted(covered_days):
        if periods and periods[-1]["end"] + timedelta(days=1) == day:
            periods[-1]["end"] = day
        else:
            periods.append({"start": day, "end": day})
    candidates = ShiftAssignment.objects.filter(
        employee=employee, shift__workplace_id=wid, version_id__in=set(current_by_day.values()),
        work_date__range=(first, last),
    ).select_related("shift").order_by("work_date")
    rows = [row for row in candidates if current_by_day.get(row.work_date) == row.version_id]
    current_shifts = {row.work_date: row.shift_id for row in rows}
    previous_shifts = {
        day: shift_id
        for day, version_id, shift_id in ShiftAssignment.objects.filter(
            employee=employee, shift__workplace_id=wid, version__status="superseded",
            version__schedule__workplace_id=wid, version_id__in=set(parent_by_day.values()),
            work_date__range=(first, last),
        ).values_list("work_date", "version_id", "shift_id")
        if parent_by_day.get(day) == version_id
    }
    start = timezone.make_aware(datetime.combine(first, time.min))
    end = timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min))
    leaves = LeaveRequest.objects.filter(
        employee=employee, status__in=["approved", "pending"], start_at__lt=end, end_at__gt=start,
    ).order_by("start_at").values("start_at", "end_at", "status")
    result = {
        "assignments": assignment_data(rows),
        "periods": periods,
        "leaves": list(leaves),
        "shifts": list({
            row.shift_id: {"id": row.shift_id, "code": row.shift.code,
                           "start_time": row.shift.start_time, "end_time": row.shift.end_time,
                           "cross_midnight": row.shift.cross_midnight, "break_minutes": row.shift.break_minutes}
            for row in rows
        }.values()),
    }
    if parent_by_day:
        result["changed_dates"] = [
            day for day in parent_by_day if current_shifts.get(day) != previous_shifts.get(day)
        ]
    return Response(result)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def mine(request, wid):
    m = member(request, wid)
    current = ScheduleVersion.objects.filter(
        schedule__workplace_id=wid, status="confirmed",
    )
    qs = ShiftAssignment.objects.filter(
        employee__membership=m,
        employee__workplace_id=wid,
        employee__is_active=True,
        version__schedule__workplace_id=wid,
        version_id=version_for_work_date(current),
    )
    pager = Pages()
    items = pager.paginate_queryset(
        qs.select_related("shift").order_by("-work_date"), request
    )
    return pager.get_paginated_response(assignment_data(items))


def save_version(s, data, response, ticket, parent=None, manual=None):
    assignments = response["assignments"]
    success = response["status"] in SUCCESS
    score = checked(data, assignments)["metrics"] if success else {}
    last = s.scheduleversion_set.aggregate(last=Max("version_number"))["last"] or 0
    snapshot = {
        k: data[k] for k in ("verified_rules", "law_versions", "company_policies")
    }
    if data["law_versions"]:
        from lawreview.services import verify_workplace_rule

        snapshot["law_review"] = {
            str(r["id"]): verify_workplace_rule(
                r["rule_type"], r["parameters"], r["law_version_id"], s.start_date, s.end_date
            )
            for r in data["verified_rules"] if r["law_version_id"]
        }
    score.update(
        manual_history=(
            parent.metrics.get("manual_history", []) if parent else (manual or [])
        ),
        receipt=ticket,
        result_hash=digest(assignments),
        mock=response["mock"],
        solver_run=response["solver_run"],
        demo_only=data["demo_only"],
        conflicts=response.get("conflicts", []),
        stages=response.get("stages", []),
    )
    if response.get("solver_contract") == "engine":
        score["solver_contract"] = "engine"
        score["engine_diagnostics"] = response["engine_diagnostics"]
        if not success and response.get("suggestion"):
            score["suggestion"] = response["suggestion"]
    version = ScheduleVersion.objects.create(
        schedule=s,
        version_number=last + 1,
        parent_version=parent,
        status="draft" if success else "failed",
        solver_status=response["status"],
        input_snapshot=data,
        metrics=score,
        applied_rule_snapshot=snapshot,
    )
    locked = {(a["employee_id"], a["work_date"]) for a in data["fixed_assignments"]}
    ShiftAssignment.objects.bulk_create(
        [
            ShiftAssignment(
                version=version,
                **a,
                is_locked=(a["employee_id"], a["work_date"]) in locked,
            )
            for a in assignments
        ]
    )
    return version


def publish(v, request, wid):
    if (
        v.status != "draft"
        or v.solver_status not in SUCCESS
        or not v.metrics.get("solver_run")
        or v.metrics.get("mock") is not False
        or settings.APP_MODE != "demo"
        or settings.AI_MOCK
        or not v.metrics.get("demo_only")
    ):
        raise Conflict("모의·미검증·실패 결과는 확정할 수 없습니다.")
    if ScheduleVersion.objects.filter(
        schedule__workplace_id=wid, status="confirmed",
        schedule__start_date__lte=v.schedule.end_date,
        schedule__end_date__gte=v.schedule.start_date,
    ).exclude(schedule_id=v.schedule_id).exists():
        raise Conflict("같은 기간에 다른 확정 근무표가 있습니다. 기존 근무표에서 조율하세요.")
    assignments = assignment_rows(v.shiftassignment_set.all())
    if digest(assignments) != v.metrics.get("result_hash"):
        raise Conflict("배정이 변경되었습니다.")
    checked(v.input_snapshot, assignments)
    bump(request, wid)
    v.schedule.scheduleversion_set.filter(status="confirmed").update(
        status="superseded"
    )
    v.status = "confirmed"
    v.save(update_fields=["status", "metrics"])
    v.schedule.status = "confirmed"
    v.schedule.save(update_fields=["status"])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def generate(request, wid, sid):
    ticket = receipt(request)
    for saving in (False, True):
        with transaction.atomic():
            w = guard(request, wid)
            previous = replay(w, ticket)
            if previous:
                return previous
            check_revision(request, w)
            s = get_object_or_404(
                Schedule.objects.select_for_update().exclude(status="archived"), workplace=w, pk=sid
            )
            if s.scheduleversion_set.filter(status="confirmed").exists():
                raise Conflict("확정표 변경은 조율을 통해 진행하세요.")
            manual = request.data.get("historical_assignments", [])
            if not isinstance(manual, list):
                raise ValidationError("이력은 배열로 입력하세요.")
            current = payload(s, w.revision, ticket["key"], manual=manual)
            if saving:
                if data != current:
                    raise Conflict()
                if response.get("relax_preference_ids"):
                    raise BadResponse()
                return Response(
                    version_data(
                        save_version(s, data, response, ticket, manual=manual)
                    ),
                    status=201,
                )
            data = current
        response = solve(data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def confirm(request, wid, sid, vid):
    w = guard(request, wid)
    ticket = receipt(request)
    previous = replay(w, ticket)
    if previous:
        return previous
    check_revision(request, w)
    s = get_object_or_404(Schedule.objects.select_for_update().exclude(status="archived"), workplace=w, pk=sid)
    v = get_object_or_404(ScheduleVersion, schedule=s, pk=vid)
    if (
        s.scheduleversion_set.filter(status="confirmed").exists()
        or not v.input_snapshot.get("request_id")
        or payload(
            s,
            w.revision,
            v.input_snapshot["request_id"],
            manual=v.metrics.get("manual_history", []),
        )
        != v.input_snapshot
    ):
        raise Conflict("현재 조건으로 다시 생성하세요.")
    v.metrics["confirmation"] = ticket
    publish(v, request, wid)
    return Response(version_data(v))


class AdjustmentInput(serializers.ModelSerializer):
    base_version_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    leave_request_id = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, allow_null=True, required=False
    )
    event_type = serializers.ChoiceField(
        choices=["initial", "absence", "leave", "repair"]
    )
    event_parameters = serializers.DictField(default=dict)
    user_request = serializers.CharField(max_length=2000, default="", allow_blank=True)

    class Meta:
        model = AdjustmentRequest
        fields = (
            "base_version_id",
            "event_type",
            "event_parameters",
            "user_request",
            "leave_request_id",
        )


def verify_analysis_draft(base):
    if (
        settings.AI_MOCK
        or base.status != "draft"
        or base.solver_status not in SUCCESS
        or base.metrics.get("mock") is not False
        or base.metrics.get("solver_run") is not True
        or base.schedule.scheduleversion_set.filter(status="confirmed").exists()
        or not base.input_snapshot.get("request_id")
        or payload(
            base.schedule,
            base.schedule.workplace.revision,
            base.input_snapshot["request_id"],
            manual=base.metrics.get("manual_history", []),
        )
        != base.input_snapshot
    ):
        raise Conflict("현재 입력으로 다시 계산한 분석용 초안이 필요합니다.")
    baseline = assignment_rows(base.shiftassignment_set.all())
    if digest(baseline) != base.metrics.get("result_hash"):
        raise Conflict("분석용 초안의 배정이 변경되었습니다.")
    checked(base.input_snapshot, baseline)


def verify_base(base, event):
    if event == "initial":
        if (
            base.input_snapshot.get("revision") != base.schedule.workplace.revision
            or base.metrics.get("mock") is not settings.AI_MOCK
        ):
            raise Conflict("입력 또는 계산 모드가 변경되었습니다. 새로 생성하세요.")
        if (
            base.status != "failed"
            or base.solver_status != "INFEASIBLE"
            or base.schedule.scheduleversion_set.filter(status="confirmed").exists()
        ):
            raise Conflict("최초 조율은 불가능 판정 버전을 선택하세요.")
    elif (
        base.status == "draft"
        and base.solver_status == "NOT_RUN"
        and base.input_snapshot.get("data_origin") == "synthetic"
        and settings.AI_MOCK
        and settings.APP_MODE == "demo"
        and not base.schedule.scheduleversion_set.filter(status="confirmed").exists()
    ):
        return
    elif base.status != "confirmed":
        raise Conflict("현재 확정된 버전이 필요합니다.")


def changes_for(p):
    qs = p.assignmentchange_set.all()
    return json_data(
        list(
            qs.order_by("employee_id", "work_date").values(
                "employee_id", "work_date", "old_shift_id", "new_shift_id"
            )
        )
    )


def proposal_data(p):
    metrics = p.metrics
    return dict(
        id=p.id,
        proposal_id=p.id,
        option_number=p.option_number,
        status=p.status,
        explanation=p.explanation,
        changed_assignments=p.changed_assignments,
        additional_minutes=p.additional_minutes,
        proposal_hash=metrics.get("proposal_hash"),
        mock=metrics.get("mock", True),
        changes=changes_for(p),
        metrics={
            k: v
            for k, v in metrics.items()
            if k not in ("receipt", "assignments", "confirmation")
        },
        consent_status=list(p.employeeconsent_set.values("employee_id", "status")),
    )


def leave_block_reason(status, review_pending):
    # v4 선등록 조율은 승인 전 검토를 명시적으로 요청한 건과 구분한다.
    if status == ("pending" if review_pending else "approved"):
        return ""
    if status == "pending":
        return "이 조율은 휴가 승인이 필요합니다. 먼저 신청 내역을 검토하세요."
    return "휴가 상태가 변경되었습니다. 최신 신청 내역을 확인하세요."


def adjustment_leave(a):
    if a.event_type != "leave":
        return {}
    if hasattr(a, "current_leave_status"):
        status = a.current_leave_status
    else:
        status = (
            LeaveRequest.objects.filter(
                pk=a.leave_request_id,
                employee__workplace_id=a.base_version.schedule.workplace_id,
            )
            .values_list("status", flat=True)
            .first()
        )
    reason = ""
    if a.status == "pending":
        reason = leave_block_reason(
            status, a.event_parameters.get("review_pending") is True
        )
    return dict(leave_status=status, calculation_blocked_reason=reason)


def adjustment_data(a, *, brief=False):
    if brief:
        # 목록에는 근무 변경과 개별 동의 내용을 적재하지 않는다. 무효 판정은 상세와 공유한다.
        proposals = [
            dict(
                status=p.status,
                proposal_hash=p.metrics.get("proposal_hash"),
                metrics=p.metrics,
                mock=p.metrics.get("mock", True),
            )
            for p in a.summary_options
        ]
    else:
        proposals = [
            proposal_data(p) for p in a.adjustmentproposal_set.order_by("option_number")
        ]
    state = a.status
    if (
        state == "pending"
        and a.event_parameters.get("review_pending")
        and a.event_parameters.get("revision")
        != a.base_version.schedule.workplace.revision
    ):
        state = "invalidated"
    if state in ("proposed", "selected"):
        revision = a.base_version.schedule.workplace.revision
        for p in proposals:
            if (
                p["status"] in ("draft", "selected")
                and p["proposal_hash"]
                and (
                    p["metrics"].get("revision") != revision
                    or p["mock"] is not settings.AI_MOCK
                )
            ):
                p["status"] = state = "invalidated"
    if brief:
        return dict(
            id=a.id,
            status=state,
            event_type=a.event_type,
            user_request=a.user_request,
            proposal_count=len(proposals),
            **adjustment_leave(a),
        )
    return dict(
        id=a.id,
        base_version_id=a.base_version_id,
        status=state,
        event_type=a.event_type,
        event_parameters=a.event_parameters,
        leave_request_id=a.leave_request_id,
        **adjustment_leave(a),
        user_request=a.user_request,
        proposals=proposals,
    )


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def adjustments(request, wid):
    member(request, wid, manager=True)
    if request.method == "GET":
        linked_leave = LeaveRequest.objects.filter(
            pk=OuterRef("leave_request_id"), employee__workplace_id=wid
        )
        qs = AdjustmentRequest.objects.filter(
            base_version__schedule__workplace_id=wid
        ).annotate(current_leave_status=Subquery(linked_leave.values("status")[:1]))
        brief = request.query_params.get("summary") == "1"
        if brief:
            qs = qs.defer(
                "base_version__input_snapshot",
                "base_version__applied_rule_snapshot",
                "base_version__metrics",
            ).prefetch_related(
                Prefetch(
                    "adjustmentproposal_set",
                    queryset=AdjustmentProposal.objects.only(
                        "request_id", "status", "metrics"
                    ),
                    to_attr="summary_options",
                )
            )
        pager = Pages()
        items = pager.paginate_queryset(
            qs.select_related("base_version__schedule__workplace").order_by("-id"),
            request,
        )
        return pager.get_paginated_response(
            [adjustment_data(a, brief=brief) for a in items]
        )
    serializer = AdjustmentInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    d = serializer.validated_data
    with transaction.atomic():
        w = guard(request, wid)
        check_revision(request, w)
        base = get_object_or_404(
            ScheduleVersion, pk=d["base_version_id"], schedule__workplace=w
        )
        params = d["event_parameters"]
        pending = d["event_type"] == "leave" and params.get("review_pending") is True
        preview = pending and base.status == "draft"
        if pending and settings.AI_MOCK:
            raise Conflict("승인 전 조율에는 실제 계산 서버가 필요합니다.")
        if preview:
            verify_analysis_draft(base)
        else:
            verify_base(base, d["event_type"])
        if d["event_type"] == "absence":
            if (
                type(params.get("employee_id")) is not int
                or not 0 < params["employee_id"] < 2**63
            ):
                raise ValidationError("결근 직원 번호를 입력하세요.")
            get_object_or_404(
                Employee, workplace=w, pk=params["employee_id"], is_active=True
            )
            day = serializers.DateField().run_validation(params.get("work_date"))
            if not base.schedule.start_date <= day <= base.schedule.end_date:
                raise ValidationError("배정 기간 밖의 결근입니다.")
            if not base.shiftassignment_set.filter(
                employee_id=params["employee_id"], work_date=day
            ).exists():
                raise ValidationError("해당 날짜에 배정된 직원을 선택하세요.")
            d["event_parameters"] = dict(
                employee_id=params["employee_id"], work_date=day.isoformat()
            )
        elif params and not (pending and set(params) == {"review_pending"}):
            raise ValidationError("해당 조율 사유에 허용되지 않는 매개변수입니다.")
        if d["event_type"] == "leave":
            leave = get_object_or_404(
                LeaveRequest.objects.select_for_update().select_related("employee"),
                pk=d.get("leave_request_id"),
                employee__workplace=w,
                employee__is_active=True,
                status="pending" if pending else "approved",
            )
            # 종료일 다음 날은 실제로 야간 교대와 겹칠 때만 인정한다.
            rows = (
                base.shiftassignment_set.filter(employee=leave.employee)
                .select_related("shift")
                .order_by("work_date")
            )
            minutes, _ = interval_minutes(rows, leave.start_at, leave.end_at)
            if not minutes:
                raise ValidationError("신청과 겹치는 기준표 근무가 없습니다.")
            if pending:
                if not preview:
                    _, affected = paid_minutes(
                        leave.employee, leave.start_at, leave.end_at
                    )
                    if {row.version_id for row in affected} != {base.pk}:
                        raise Conflict(
                            "한 확정표에 포함된 신청만 함께 승인할 수 있습니다."
                        )
                if sum(minutes.values()) != leave.requested_minutes:
                    raise Conflict(
                        "신청과 배정의 근로분이 다릅니다. 산정 근거를 확인하세요."
                    )
                d["event_parameters"] = {
                    "review_pending": True,
                    "analysis_only": preview,
                    "revision": w.revision,
                }
            else:
                verify_leave_ledger(leave)
        elif d.get("leave_request_id"):
            raise ValidationError("휴가 조율에만 휴가 번호를 지정하세요.")
        a = serializer.save(created_by=request.user, status="pending")
        return Response(adjustment_data(a), status=201)


def get_adjustment(wid, aid):
    return get_object_or_404(
        AdjustmentRequest.objects.select_related("base_version__schedule__workplace"),
        base_version__schedule__workplace_id=wid,
        pk=aid,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def detail(request, wid, aid):
    member(request, wid, manager=True)
    return Response(adjustment_data(get_adjustment(wid, aid)))


def diff(data, candidate):
    # 최초 생성의 빈 기준표는 실제 변경량으로 해석할 수 없다.
    if data["event"]["type"] == "initial":
        return [], 0
    old, new = [
        {(a["employee_id"], a["work_date"]): a["shift_id"] for a in rows}
        for rows in (data["baseline"], candidate)
    ]
    changes = [
        dict(
            employee_id=e,
            work_date=d,
            old_shift_id=old.get((e, d)),
            new_shift_id=new.get((e, d)),
        )
        for e, d in sorted(old.keys() | new.keys())
        if old.get((e, d)) != new.get((e, d))
    ]
    lengths = {
        s.pk: duration(s)
        for s in Schedule.objects.get(
            pk=data["schedule_id"]
        ).workplace.shifttype_set.all()
    }
    minutes = sum(lengths[i] for i in new.values()) - sum(
        lengths[i] for i in old.values()
    )
    return changes, max(0, minutes)


def proposal_digest(metrics, changes):
    return digest(
        [
            [
                metrics[k]
                for k in (
                    "base_version_id",
                    "input_hash",
                    "assignments",
                    "relax_preference_ids",
                    "mock",
                    "affected",
                    "preferences",
                    "revision",
                )
            ],
            changes,
            *([metrics["leave_request_ids"]] if "leave_request_ids" in metrics else []),
        ]
    )


def add_option(a, data, candidate, ticket, mock, solver_status):
    if not isinstance(candidate, dict):
        raise BadResponse()
    if "validation" in candidate and not valid_check(candidate["validation"]):
        raise BadResponse("개별 대안의 검증 결과가 올바르지 않습니다.")
    assignments = candidate.get("assignments")
    ids = candidate.get("relax_preference_ids", [])
    allowed = {
        p["id"]: p
        for p in data["preferences"]
        if p["relaxable"]
        and p["request_type"] in ("prefer_shift", "avoid_shift", "prefer_off")
    }
    if (
        not isinstance(ids, list)
        or any(type(i) is not int or i not in allowed for i in ids)
        or len(ids) != len(set(ids))
    ):
        raise BadResponse("허용된 선택 선호 외에는 완화할 수 없습니다.")
    ids.sort()
    protected = {data["event"].get("leave_request_id")}
    protected.update(data["event"].get("parameters", {}).get("pending_ids", []))
    movable = {row["id"]: row for row in data["approved_leave"] if row["id"] not in protected}
    leave_ids = candidate.get("leave_request_ids", [])
    if (
        not isinstance(leave_ids, list)
        or any(type(item) is not int or item not in movable for item in leave_ids)
        or len(leave_ids) != len(set(leave_ids))
    ):
        raise BadResponse("휴가 조정 대상이 현재 승인 내역과 일치하지 않습니다.")
    leave_ids = sorted(leave_ids)
    effective = dict(
        data, preferences=[p for p in data["preferences"] if p["id"] not in ids],
        approved_leave=[row for row in data["approved_leave"] if row["id"] not in leave_ids],
    )
    score = checked(effective, assignments)
    changes, extra = diff(data, assignments)
    affected = {c["employee_id"] for c in changes} | {
        allowed[i]["employee_id"] for i in ids
    } | {movable[i]["employee_id"] for i in leave_ids}
    if not affected:
        raise BadResponse("근무 또는 선호 변경이 없는 대안입니다.")
    metrics = dict(
        score["metrics"],
        input_hash=data["input_hash"],
        revision=data["revision"],
        affected=sorted(affected),
        base_version_id=a.base_version_id,
        assignments=assignments,
        relax_preference_ids=ids,
        preferences=[allowed[i] for i in ids],
        leave_request_ids=leave_ids,
        leaves=[movable[i] for i in leave_ids],
        mock=mock,
        receipt=ticket,
    )
    metrics["proposal_hash"] = proposal_digest(metrics, changes)
    last = a.adjustmentproposal_set.aggregate(last=Max("option_number"))["last"] or 0
    explanation = candidate.get("explanation")
    p = AdjustmentProposal.objects.create(
        request=a,
        option_number=last + 1,
        status="draft",
        explanation=explanation[:2000] if isinstance(explanation, str) else "",
        changed_assignments=len(changes),
        additional_minutes=extra,
        metrics=metrics,
        validation_result={"passed": True},
        solver_status=solver_status,
    )
    AssignmentChange.objects.bulk_create(
        [AssignmentChange(proposal=p, **c) for c in changes]
    )
    return p


def intact(a, p, data):
    metrics = p.metrics
    if (
        metrics.get("input_hash") != data["input_hash"]
        or metrics.get("base_version_id") != a.base_version_id
        or metrics.get("mock") is not settings.AI_MOCK
        or metrics.get("proposal_hash") != proposal_digest(metrics, changes_for(p))
    ):
        raise Conflict("대안의 입력 또는 결과가 변경되어 다시 계산해야 합니다.")


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def select(request, wid, aid, pid):
    w = guard(request, wid)
    check_revision(request, w)
    a = get_adjustment(wid, aid)
    p = get_object_or_404(AdjustmentProposal, request=a, pk=pid)
    if a.event_parameters.get("analysis_only"):
        raise Conflict("분석용 비교입니다. 근무표를 확정한 후 다시 조율하세요.")
    if a.status != "proposed" or p.status != "draft":
        raise Conflict()
    verify_base(a.base_version, a.event_type)
    intact(a, p, payload(a.base_version.schedule, w.revision, "check", a))
    for employee_id in p.metrics["affected"]:
        if not Employee.objects.filter(
            pk=employee_id,
            workplace=w,
            is_active=True,
            membership__is_active=True,
            membership__workplace=w,
            membership__user__is_active=True,
        ).exists():
            raise Conflict("변경 대상 직원에게 활성 계정이 필요합니다.")
        EmployeeConsent.objects.create(
            proposal=p, employee_id=employee_id, status="pending"
        )
    a.status = p.status = "selected"
    a.save(update_fields=["status"])
    p.save(update_fields=["status"])
    return Response(adjustment_data(a))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def consents(request, wid):
    m = member(request, wid)
    qs = (
        EmployeeConsent.objects.filter(
            employee__membership=m,
            employee__is_active=True,
            employee__workplace_id=wid,
            proposal__request__base_version__schedule__workplace_id=wid,
            proposal__status__in=["selected", "finalized"],
        )
        .select_related("proposal")
        .order_by("-id")
    )
    output = []
    for c in qs:
        p = c.proposal
        metrics = p.metrics
        if p.status == "selected" and (
            metrics.get("revision") != m.workplace.revision
            or metrics.get("mock") is not settings.AI_MOCK
        ):
            continue

        def own(rows):
            return [r for r in rows if r["employee_id"] == c.employee_id]

        output.append(
            dict(
                id=c.id,
                proposal_id=p.id,
                request_id=p.request_id,
                status=c.status,
                proposal_hash=metrics.get("proposal_hash"),
                mock=metrics.get("mock", True),
                changes=own(changes_for(p)),
                explanation="본인의 배정과 선호 변경을 확인하세요.",
                preferences=own(metrics.get("preferences", [])),
                leaves=own(metrics.get("leaves", [])),
                assignments=own(metrics.get("assignments", [])),
            )
        )
    return page(request, output)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def consent(request, wid, aid, pid):
    Workplace.objects.filter(pk=wid).update(revision=F("revision"))
    m = member(request, wid)
    a = get_adjustment(wid, aid)
    p = get_object_or_404(AdjustmentProposal, request=a, pk=pid)
    c = get_object_or_404(
        EmployeeConsent.objects.select_for_update(),
        proposal=p,
        employee__membership=m,
        employee__workplace_id=wid,
        employee__is_active=True,
    )
    if not isinstance(request.data, dict):
        raise ValidationError("JSON 객체가 필요합니다.")
    if (
        a.status != "selected"
        or p.status != "selected"
        or c.status != "pending"
        or not p.metrics.get("proposal_hash")
        or request.data.get("proposal_hash") != p.metrics["proposal_hash"]
    ):
        raise Conflict()
    verify_base(a.base_version, a.event_type)
    intact(a, p, payload(a.base_version.schedule, m.workplace.revision, "check", a))
    decision = request.data.get("decision")
    if decision not in ("accepted", "rejected"):
        raise ValidationError("accepted 또는 rejected를 선택하세요.")
    c.status, c.responded_at, c.confirmed_by = decision, timezone.now(), request.user
    c.save()
    if decision == "rejected":
        p.status = "invalidated"
        a.status = (
            "proposed"
            if a.adjustmentproposal_set.filter(status="draft").exists()
            else "invalidated"
        )
        p.save(update_fields=["status"])
        a.save(update_fields=["status"])
    return Response({"status": c.status})


def selected(a, pid, original, supplied_hash):
    p = get_object_or_404(AdjustmentProposal, request=a, pk=pid)
    if (
        a.status != "selected"
        or p.status != "selected"
        or supplied_hash != p.metrics.get("proposal_hash")
    ):
        raise Conflict()
    intact(a, p, original)
    consents_qs = p.employeeconsent_set.select_for_update().filter(
        status="accepted",
        employee__is_active=True,
        employee__membership__is_active=True,
        confirmed_by__is_active=True,
        confirmed_by_id=F("employee__membership__user_id"),
    )
    if (
        sorted(consents_qs.values_list("employee_id", flat=True))
        != p.metrics["affected"]
    ):
        raise Conflict("변경 대상 전원의 동의가 필요합니다.")
    return p


def finish(request, wid, a, p, original, data, result, ticket):
    if p is None and result.get("solver_contract") == "engine" and result.get("calculation"):
        return Response({
            **adjustment_data(a),
            "calculation": result["calculation"],
        })
    if result["status"] not in SUCCESS:
        raise Conflict("유효한 대안 계산 결과가 없습니다. " + result["status"])
    if p is None:
        options = result.get("proposals")
        if not isinstance(options, list) or not 1 <= len(options) <= 2:
            raise BadResponse()
        fingerprints = set()
        for candidate in options:
            option = add_option(
                a, data, candidate, ticket, result["mock"], result["status"]
            )
            if option.metrics["proposal_hash"] in fingerprints:
                raise BadResponse("중복된 대안입니다.")
            fingerprints.add(option.metrics["proposal_hash"])
        a.status = "proposed"
    else:
        # 승인한 OFF를 포함한 전체 배정과 조건을 다시 대조한다.
        candidate = result["assignments"]
        checked(dict(data, accepted_changes=[]), candidate)
        if not isinstance(result.get("relax_preference_ids"), list):
            raise BadResponse()
        if any(type(i) is not int for i in result["relax_preference_ids"]):
            raise BadResponse()
        result["relax_preference_ids"].sort()
        if candidate != p.metrics["assignments"] or digest(
            result["relax_preference_ids"]
        ) != digest(p.metrics["relax_preference_ids"]):
            a.adjustmentproposal_set.filter(status__in=["draft", "selected"]).update(
                status="invalidated"
            )
            add_option(a, original, dict(result, leave_request_ids=p.metrics.get("leave_request_ids", [])),
                       ticket, result["mock"], result["status"])
            a.status = "proposed"
        elif result["mock"]:
            checked(data, candidate)
            p.metrics.update(preview_verified=True, confirmation=ticket)
            p.save(update_fields=["metrics"])
            return Response(
                dict(
                    adjustment_data(a),
                    mock=True,
                    finalizable=False,
                    message="모의 재계산 검증 완료 · 확정 불가",
                )
            )
        else:
            if a.event_type == "leave" and a.event_parameters.get("review_pending"):
                # 전체 배정·선호가 동의와 일치한 경우에만 장부와 버전을 함께 확정한다.
                approve_with_adjustment(a, request.user, data["revision"], ticket)
            if p.metrics.get("leave_request_ids"):
                cancel_for_adjustment(a, p, request.user, data["revision"], ticket)
            v = save_version(
                a.base_version.schedule, data, result, ticket, a.base_version
            )
            v.metrics["adjustment_id"] = a.id
            publish(v, request, wid)
            a.adjustmentproposal_set.filter(status="draft").update(status="invalidated")
            p.status = a.status = "finalized"
            p.save(update_fields=["status"])
    a.save(update_fields=["status"])
    return Response(adjustment_data(a), status=201)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def calculate(request, wid, aid, pid=None):
    ticket = receipt(request)
    for saving in (False, True):
        with transaction.atomic():
            w = guard(request, wid)
            previous = replay(w, ticket)
            if previous:
                return previous
            check_revision(request, w)
            a = get_adjustment(wid, aid)
            s = Schedule.objects.select_for_update().get(pk=a.base_version.schedule_id)
            pending = (
                a.event_type == "leave"
                and a.event_parameters.get("review_pending") is True
            )
            if pending and (
                settings.AI_MOCK or a.event_parameters.get("revision") != w.revision
            ):
                raise Conflict("변경된 조건으로 승인 전 조율을 다시 요청하세요.")
            if pending and a.event_parameters.get("analysis_only"):
                if pid is not None:
                    raise Conflict("분석용 초안은 조율 확정에 사용할 수 없습니다.")
                verify_analysis_draft(a.base_version)
            else:
                verify_base(a.base_version, a.event_type)
            if a.leave_request_id:
                leave = get_object_or_404(
                    LeaveRequest.objects.select_for_update(),
                    employee__workplace=w,
                    pk=a.leave_request_id,
                )
                reason = leave_block_reason(leave.status, pending)
                if reason:
                    raise Conflict(reason)
                if not pending:
                    verify_leave_ledger(leave)
                elif pid is not None and request.data.get("approve_leave") is not True:
                    raise ValidationError(
                        "연차 차감과 대안 확정에 대한 관리자 확인이 필요합니다."
                    )
            original = payload(s, w.revision, ticket["key"], a)
            p = None
            if pid is not None:
                p = selected(a, pid, original, request.data.get("proposal_hash"))
            elif a.status != "pending":
                raise Conflict()
            current = payload(s, w.revision, ticket["key"], a, p) if p else original
            if saving:
                if current != data:
                    raise Conflict()
                return finish(request, wid, a, p, original, data, result, ticket)
            data = current
        result = solve(data)


@api_view(["GET"])
def planning_history(request, wid, sid):
    member(request, wid, manager=True)
    schedule = get_object_or_404(Schedule.objects.exclude(status="archived"), workplace_id=wid, pk=sid)
    start = schedule.start_date - timedelta(days=7)
    end = schedule.start_date - timedelta(days=1)
    rows = confirmed_assignments(schedule, start, end).filter(
        employee__workplace_id=wid, shift__workplace_id=wid
    ).order_by("work_date", "employee_id").values("employee_id", "work_date")
    return Response({
        "start_date": start,
        "end_date": end,
        "assignments": list(rows),
        "manual_supported": True,
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def review_version(request, wid, sid, vid):
    member(request, wid, manager=True)
    versions = ScheduleVersion.objects.filter(pk=vid, schedule_id=sid, schedule__workplace_id=wid)
    version = get_object_or_404(versions)
    if (
        version.status not in ("draft", "confirmed", "failed")
        or version.metrics.get("solver_contract") != "engine"
    ):
        raise Conflict("실제 팀장 엔진으로 생성한 근무표만 검토할 수 있습니다.")
    if request.data:
        raise ValidationError("저장된 배정으로 검토합니다. 요청 본문은 비워 주세요.")
    assignments = assignment_rows(version.shiftassignment_set.all())
    result_hash = version.metrics.get("result_hash")
    if digest(assignments) != result_hash:
        raise Conflict("저장한 배정이 계산 결과와 일치하지 않습니다.")
    failure = None
    if version.status == "failed":
        suggestion = version.metrics.get("suggestion")
        if not suggestion or not suggestion.get("assignments"):
            raise Conflict("검토할 해결안이 없습니다. 근무표를 다시 생성하세요.")
        failure = {"conflicts": version.metrics.get("conflicts", []), "suggestion": suggestion}
        assignments = suggestion["assignments"]
    elif not assignments or version.solver_status not in SUCCESS:
        raise Conflict("검토할 배정이 없습니다.")
    result = review_engine_schedule(version.input_snapshot, assignments, failure)
    with transaction.atomic():
        guard(request, wid)
        current = get_object_or_404(versions.select_for_update())
        if (
            current.status != version.status
            or current.metrics.get("result_hash") != result_hash
            or current.input_snapshot != version.input_snapshot
            or current.metrics.get("suggestion") != version.metrics.get("suggestion")
            or digest(assignment_rows(current.shiftassignment_set.all())) != result_hash
        ):
            raise Conflict("검토하는 동안 근무표가 변경되었습니다.")
        result.update(reviewed_at=timezone.now().isoformat(), target="suggestion" if failure else "schedule")
        current.metrics["llm_review"] = result
        current.save(update_fields=["metrics"])
    return Response(result)


PROPOSAL = "adjustments/<int:aid>/proposals/<int:pid>/"
urlpatterns = [
    path("planning-summary/", planning_summary),
    path("schedule-options/", schedule_options),
    path("schedules/<int:sid>/versions/", versions),
    path("schedules/<int:sid>/versions/<int:vid>/", discard_version),
    path("schedules/<int:sid>/planning-history/", planning_history),
    path("schedules/<int:sid>/generate/", generate),
    path("schedules/<int:sid>/versions/<int:vid>/confirm/", confirm),
    path("schedules/<int:sid>/versions/<int:vid>/review/", review_version),
    path("my-schedule/", mine),
    path("my-calendar/", my_calendar),
    path("adjustments/", adjustments),
    path("adjustments/<int:aid>/", detail),
    path("adjustments/<int:aid>/calculate/", calculate),
    path(PROPOSAL + "select/", select),
    path(PROPOSAL + "consent/", consent),
    path(PROPOSAL + "finalize/", calculate),
    path("my-consents/", consents),
]
