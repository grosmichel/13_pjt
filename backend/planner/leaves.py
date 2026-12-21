"""연차는 본인이 신청하고 관리자가 결정한다. 인력 분석은 결정의 참고 자료다."""

from datetime import date, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F, OuterRef, Subquery
from django.shortcuts import get_object_or_404
from django.urls import path
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .common import Conflict, bump, member, page
from .models import (
    Employee,
    LeaveGrant,
    LeaveRequest,
    LeaveReview,
    LeaveTransaction,
    Schedule,
    ScheduleVersion,
    ShiftAssignment,
    StaffingDemand,
    Workplace,
)
from .validators import work_intervals
from .services import (
    remaining,
    overlapping,
    paid_minutes,
    verify_basis,
    estimate_minutes,
    daily_minutes,
    MissingSchedule,
    restore,
    locked_grants,
    approve_and_charge,
)


class EntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = LeaveTransaction
        fields = (
            "id",
            "request_id",
            "amount_minutes",
            "transaction_type",
            "created_at",
        )


class GrantSerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    employee_name = serializers.CharField(source="employee.name", read_only=True)
    granted_minutes = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    balance_minutes = serializers.SerializerMethodField()
    transactions = EntrySerializer(
        source="leavetransaction_set", many=True, read_only=True
    )

    class Meta:
        model = LeaveGrant
        fields = (
            "id",
            "employee_id",
            "employee_name",
            "granted_minutes",
            "granted_date",
            "expiry_date",
            "balance_minutes",
            "transactions",
        )

    def get_balance_minutes(self, grant):
        return remaining(grant)

    def validate(self, attrs):
        if attrs["expiry_date"] < attrs["granted_date"]:
            raise ValidationError("만료일은 부여일보다 빠를 수 없습니다.")
        return attrs


class ExpectedShift(serializers.Serializer):
    work_date = serializers.DateField()
    shift_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)


class LeaveSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.name", read_only=True)
    leave_type = serializers.ChoiceField(choices=["annual"])
    reason = serializers.CharField(read_only=True, default="")
    estimated = serializers.SerializerMethodField()
    provisional_shifts = serializers.ListField(
        source="estimate.shifts", read_only=True, default=list
    )
    daily_minutes = serializers.DictField(
        source="estimate.daily_minutes", read_only=True, default=dict
    )

    def get_estimated(self, obj):
        return bool(getattr(obj, "estimate", None))

    class Meta:
        model = LeaveRequest
        fields = (
            "id",
            "employee_id",
            "employee_name",
            "start_at",
            "end_at",
            "leave_type",
            "status",
            "requested_minutes",
            "created_at",
            "reason",
            "estimated",
            "provisional_shifts",
            "daily_minutes",
        )
        read_only_fields = ("employee_id", "status", "requested_minutes", "created_at")

    def validate(self, attrs):
        start, end = attrs["start_at"], attrs["end_at"]
        if end <= start or start.year <= 1 or end.year >= 9999:
            raise ValidationError("신청 시작과 종료 일시를 확인하세요.")
        if any(t.second or t.microsecond for t in (start, end)):
            raise ValidationError("분 단위로 신청하세요.")
        return attrs


class ReviewSerializer(serializers.Serializer):
    expected_revision = serializers.IntegerField(min_value=0, max_value=2**31 - 1)
    request_id = serializers.CharField(max_length=128)
    reason = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=2000
    )


def visible_employees(request, wid):
    membership = member(request, wid)
    rows = Employee.objects.filter(workplace_id=wid)
    if membership.role != "manager":
        rows = rows.filter(membership=membership, is_active=True)
    return rows


def impact(leave, minutes, affected):
    # 대체인력 투입 전, 같은 교대에서 신청자 및 해당 구간의 승인 휴가자를 제외한 인원.
    conflicts = []
    shortage = combined_shortage = 0
    basis = "confirmed" if affected else "missing"
    for row in affected:
        if row.version.status != "confirmed":
            basis = "demo"
        demand = StaffingDemand.objects.filter(
            workplace_id=leave.employee.workplace_id,
            work_date=row.work_date,
            shift=row.shift,
        ).first()
        minimum = demand.minimum_staff if demand else None
        intervals = work_intervals(row.shift, row.work_date)
        start = max(leave.start_at, intervals[0][0])
        end = min(leave.end_at, intervals[-1][1])
        absent = LeaveRequest.objects.filter(
            employee__workplace_id=leave.employee.workplace_id,
            start_at__lt=end,
            end_at__gt=start,
        ).values("employee_id")
        crew = ShiftAssignment.objects.filter(
            version=row.version,
            shift=row.shift,
            work_date=row.work_date,
            employee__workplace_id=leave.employee.workplace_id,
            employee__is_active=True,
        ).exclude(employee=leave.employee)
        available = crew.exclude(
            employee_id__in=absent.filter(status="approved")
        ).count()
        combined = crew.exclude(
            employee_id__in=absent.filter(status__in=("approved", "pending"))
        ).count()
        combined_shortage += max(0, (minimum or 0) - combined)
        shortage += max(0, (minimum or 0) - available)
        conflicts.append(
            {
                "work_date": row.work_date.isoformat(),
                "shift_code": row.shift.code,
                "minimum_staff": minimum,
                "remaining_staff": available,
                "combined_staff": combined,
                "schedule_id": row.version.schedule_id,
                "version_id": row.version_id,
            }
        )
    return {
        "basis": basis,
        "work_minutes": sum(minutes.values()),
        "shortage": shortage,
        "affected_shifts": len(affected),
        "conflicts": conflicts,
        "combined_shortage": combined_shortage,
    }


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def grants(request, wid):
    if request.method == "GET":
        queryset = (
            LeaveGrant.objects.filter(employee__in=visible_employees(request, wid))
            .select_related("employee")
            .prefetch_related("leavetransaction_set")
            .order_by("expiry_date", "id")
        )
        return page(request, queryset, GrantSerializer)

    member(request, wid, manager=True)
    if isinstance(request.data, dict) and set(request.data) - {
        "employee_id",
        "granted_minutes",
        "granted_date",
        "expiry_date",
        "expected_revision",
    }:
        raise ValidationError("연차 부여 입력 항목을 확인하세요.")
    serializer = GrantSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        bump(request, wid)
        member(request, wid, manager=True)
        get_object_or_404(
            Employee,
            pk=serializer.validated_data["employee_id"],
            workplace_id=wid,
            is_active=True,
        )
        serializer.save()
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def leaves(request, wid):
    if request.method == "GET":
        reasons = LeaveReview.objects.filter(
            request_id=OuterRef("pk"), stage__in=("reject", "cancel")
        ).order_by("-id")
        queryset = (
            LeaveRequest.objects.filter(employee__in=visible_employees(request, wid))
            .select_related("employee")
            .annotate(
                reason=Subquery(reasons.values("reason")[:1]),
                estimate=Subquery(
                    LeaveReview.objects.filter(
                        request_id=OuterRef("pk"), stage="estimate"
                    )
                    .order_by("id")
                    .values("analysis_result")[:1]
                ),
            )
            .order_by("-created_at", "-pk")
        )
        return page(request, queryset, LeaveSerializer)

    member(request, wid)
    if isinstance(request.data, dict) and set(request.data) - {
        "start_at",
        "end_at",
        "leave_type",
        "expected_revision",
        "provisional_shifts",
    }:
        raise ValidationError("신청자와 차감 시간은 서버에서 결정합니다.")
    shifts = ExpectedShift(
        data=request.data.get("provisional_shifts", []), many=True, max_length=366
    )
    shifts.is_valid(raise_exception=True)
    serializer = LeaveSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    start, end = (serializer.validated_data[key] for key in ("start_at", "end_at"))
    with transaction.atomic():
        bump(request, wid)
        employee = get_object_or_404(
            Employee, membership=member(request, wid), workplace_id=wid, is_active=True
        )
        if overlapping(employee, start, end).exists():
            raise Conflict("이미 신청 또는 승인된 휴가와 겹칩니다.")
        provisional = shifts.validated_data
        if provisional:
            try:
                paid_minutes(employee, start, end)
            except MissingSchedule:
                minutes = estimate_minutes(employee, start, end, provisional)
            else:
                raise Conflict("예정 근무표가 있습니다. 일반 신청을 이용하세요.")
        else:
            minutes, _ = paid_minutes(employee, start, end)
        verify_basis(employee, minutes)
        serializer.save(
            employee=employee, status="pending", requested_minutes=sum(minutes.values())
        )
        if provisional:
            estimate = LeaveReview.objects.create(
                request=serializer.instance,
                stage="estimate",
                reviewer=None,
                input_revision=request.data["expected_revision"],
                recommendation="REVIEW_REQUIRED",
                reason="",
                analysis_result={
                    "shifts": shifts.data,
                    "daily_minutes": daily_minutes(minutes),
                },
            )
            serializer.instance.estimate = estimate.analysis_result
    return Response(serializer.data, status=status.HTTP_201_CREATED)


def replay(request, wid, key):
    previous = LeaveReview.objects.filter(
        request__employee__in=visible_employees(request, wid),
        analysis_result__key__request_id=key["request_id"],
    ).first()
    if previous:
        if previous.analysis_result["key"] != key:
            raise Conflict("다른 검토에 사용한 요청 ID입니다.")
        return Response(previous.analysis_result["response"])


def simulate_pending(leave, key):
    """승인으로 기록하지 않고 두 가정의 배정 가능성만 계산한다."""
    if settings.AI_CONTRACT == "engine":
        return {
            "status": "NOT_RUN",
            "reason": "계산 엔진이 아직 휴가 검사(LEAVE_CHECK)를 지원하지 않습니다.",
        }
    from .solver import checked, verify_analysis_draft
    from .solver_payload import SUCCESS, assignment_rows, digest, payload, solve

    try:
        _, affected = paid_minutes(leave.employee, leave.start_at, leave.end_at)
    except MissingSchedule:
        affected = []
    temporary = False
    if affected and len({row.version_id for row in affected}) == 1:
        version = affected[0].version
    elif not affected:
        # 확정표가 없는 기간에는 현재 revision의 실제 계산 초안만 분석에 사용한다.
        # 휴가 승인 및 차감 근거에는 포함하지 않는다.
        first = timezone.localdate(leave.start_at)
        last = timezone.localdate(leave.end_at - timedelta(microseconds=1))
        estimate = leave.leavereview_set.filter(stage="estimate").first()
        if estimate:
            dates = [
                date.fromisoformat(s["work_date"])
                for s in estimate.analysis_result["shifts"]
            ]
            first, last = min(dates), max(dates)
        schedules = Schedule.objects.filter(
            workplace_id=leave.employee.workplace_id,
            start_date__lte=first,
            end_date__gte=last,
        ).exclude(scheduleversion__status="confirmed")
        version = (
            ScheduleVersion.objects.filter(
                schedule__in=schedules,
                status="draft",
                solver_status__in=SUCCESS,
                input_snapshot__revision=key["expected_revision"],
                metrics__mock=False,
                metrics__solver_run=True,
            )
            .order_by("-id")
            .first()
        )
        if version is None:
            return {
                "status": "NOT_RUN",
                "reason": "근무표 화면에서 신청 기간의 실제 계산 초안을 먼저 생성하세요.",
            }
        verify_analysis_draft(version)
        temporary = True
    else:
        return {"status": "NOT_RUN", "reason": "검토 대상 기준표가 한 개여야 합니다."}
    schedule = version.schedule
    pending = LeaveRequest.objects.filter(
        employee__workplace_id=schedule.workplace_id,
        employee__is_active=True,
        status="pending",
        start_at__date__lte=schedule.end_date + timedelta(days=1),
        end_at__date__gte=schedule.start_date,
    ).order_by("id")
    options = {
        "individual": [leave],
        "combined": list(pending),
    }
    result = {
        "basis": "temporary_draft" if temporary else "existing_schedule",
        "base_version_id": version.pk,
    }
    for scenario, requests in options.items():
        request_id = digest(
            [key["request_id"], scenario, leave.id, schedule.workplace_id]
        )
        data = payload(
            schedule,
            key["expected_revision"],
            request_id,
            manual=version.metrics.get("manual_history", []),
        )
        data.update(
            mode="LEAVE_CHECK",
            base_version_id=version.pk,
            baseline=assignment_rows(version.shiftassignment_set.all()),
            fixed_assignments=assignment_rows(
                version.shiftassignment_set.filter(is_locked=True)
            ),
            event={
                "type": "leave_review",
                "parameters": {
                    "scenario": scenario,
                    "pending_ids": [r.pk for r in requests],
                },
            },
        )
        # 이 시나리오의 입력에서만 신청을 고정한다. 사유·성명·사용자 정보는 전송하지 않는다.
        data["approved_leave"].extend(
            dict(
                id=r.id,
                employee_id=r.employee_id,
                start_at=timezone.localtime(r.start_at).isoformat(),
                end_at=timezone.localtime(r.end_at).isoformat(),
            )
            for r in requests
        )
        data["approved_leave"].sort(key=lambda row: row["id"])
        data["input_hash"] = digest(
            {k: v for k, v in data.items() if k not in ("request_id", "input_hash")}
        )
        reply = solve(data)
        verified = None
        if reply["status"] in SUCCESS:
            verified = checked(data, reply["assignments"])["metrics"]
        result[scenario] = {
            "solver_status": reply["status"],
            "metrics": verified,
            "input_hash": data["input_hash"],
        }
    return result


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def review(request, wid, pk, action):
    membership = member(request, wid, manager=action != "cancel")
    serializer = ReviewSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    if type(request.data.get("expected_revision")) is not int or set(
        request.data
    ) - set(serializer.fields):
        raise ValidationError("요청 필드와 변경 번호를 확인하세요.")
    if action in ("reject", "cancel") and not data["reason"]:
        raise ValidationError({"reason": "사유를 입력하세요."})
    key = {**data, "action": action, "leave_id": pk, "actor": request.user.pk}
    previous = replay(request, wid, key)
    if previous is not None:
        return previous

    engine = None
    if action == "analyze":
        if membership.workplace.revision != data["expected_revision"]:
            raise Conflict()
        target = get_object_or_404(LeaveRequest, pk=pk, employee__workplace_id=wid)
        if target.status != "pending":
            raise Conflict("대기 중인 신청만 분석할 수 있습니다.")
        engine = simulate_pending(target, key)

    with transaction.atomic():
        # 같은 요청 두 개가 동시에 들어오면 첫 저장이 끝난 뒤 결과를 다시 확인한다.
        if not Workplace.objects.filter(pk=wid).update(revision=F("revision")):
            raise Conflict("사업장이 변경되었습니다.")
        current = member(request, wid, manager=action != "cancel")
        previous = replay(request, wid, key)
        if previous is not None:
            return previous
        if action == "analyze":
            if not Workplace.objects.filter(
                pk=wid, revision=data["expected_revision"]
            ).exists():
                raise Conflict("최신 사업장 정보를 다시 조회하세요.")
        else:
            bump(request, wid)
        list(
            Schedule.objects.select_for_update()
            .filter(workplace_id=wid)
            .order_by("id")
            .values_list("id", flat=True)
        )
        leave = get_object_or_404(
            LeaveRequest.objects.select_for_update().select_related("employee"),
            pk=pk,
            employee__in=visible_employees(request, wid),
        )
        withdrawal = action == "cancel" and leave.status == "pending"
        if withdrawal and leave.employee.membership_id != current.id:
            raise Conflict("직원 본인만 미확정 신청을 철회할 수 있습니다.")
        if action == "cancel" and not withdrawal:
            member(request, wid, manager=True)
        if leave.status != (
            "approved" if action == "cancel" and not withdrawal else "pending"
        ):
            raise Conflict("현재 휴가 상태에서는 처리할 수 없습니다.")
        grants = locked_grants(leave.employee)
        minutes, affected = {}, []
        if action in ("analyze", "approve"):
            try:
                minutes, affected = paid_minutes(
                    leave.employee, leave.start_at, leave.end_at
                )
            except MissingSchedule:
                if action == "approve":
                    raise
                # 분석은 가능하지만 승인에 필요한 소정근로 근거는 아직 없다.
                minutes, affected = {}, []
        analysis = (
            impact(leave, minutes, affected) if action in ("analyze", "approve") else {}
        )
        if action == "analyze":
            if not affected:
                analysis.update(
                    work_minutes=None, shortage=None, combined_shortage=None
                )
            analysis["engine"] = engine
        if action == "approve":
            approve_and_charge(leave, minutes, affected, grants)
            Schedule.objects.filter(
                workplace_id=wid, pk__in={a.version.schedule_id for a in affected}
            ).update(status="needs_repair")
        elif action == "cancel":
            if not withdrawal:
                restore(leave, grants)
            leave.status = "cancelled"
        elif action == "reject":
            leave.status = "rejected"
        if action in ("reject", "cancel"):
            leave.save(update_fields=["status"])
        day = min(minutes, default=timezone.localdate(leave.start_at))
        valid = LeaveGrant.objects.filter(
            employee=leave.employee, granted_date__lte=day, expiry_date__gte=day
        ).prefetch_related("leavetransaction_set")
        result = {
            "leave_request_id": pk,
            "status": leave.status,
            "balance_date": day.isoformat(),
            "balance_minutes": sum(remaining(grant) for grant in valid),
            "analysis": analysis,
            "revision": data["expected_revision"] + int(action != "analyze"),
        }
        LeaveReview.objects.create(
            request=leave,
            reviewer=request.user,
            stage=action,
            recommendation="MANUAL_REVIEW",
            reason=data["reason"],
            input_revision=data["expected_revision"],
            analysis_result={"key": key, "response": result},
        )
    return Response(result)


urlpatterns = [
    path("leave-grants/", grants),
    path("leaves/", leaves),
    *[
        path(f"leaves/<int:pk>/{action}/", review, {"action": action})
        for action in ("analyze", "approve", "reject", "cancel")
    ],
]
