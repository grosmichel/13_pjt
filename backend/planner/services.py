"""휴가 신청 시간과 장부 처리. 일반 승인과 조율 확정이 같은 검사를 사용한다."""

from collections import Counter
from datetime import datetime, time, timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from .common import Conflict
from .models import (
    EmploymentContract,
    LeaveGrant,
    LeaveReview,
    LeaveRequest,
    LeaveTransaction,
    ScheduleVersion,
    ShiftAssignment,
    StaffingDemand,
)
from .validators import work_intervals


def remaining(grant):
    return grant.granted_minutes + sum(
        row.amount_minutes for row in grant.leavetransaction_set.all()
    )


def overlapping(employee, start, end):
    return LeaveRequest.objects.filter(
        employee=employee,
        status__in=["pending", "approved"],
        start_at__lt=end,
        end_at__gt=start,
    )


class MissingSchedule(Conflict):
    pass


def planned_assignments(employee, start, end):
    # 승인 근거는 확정 배정만 사용한다. 실험 DB에서는 v4 합성 기준표를 별도 표시한다.
    dates = (timezone.localdate(start) - timedelta(days=1), timezone.localdate(end))
    versions = ScheduleVersion.objects.filter(
        schedule__workplace_id=employee.workplace_id,
        schedule__start_date__lte=dates[1],
        schedule__end_date__gte=dates[0],
    )
    confirmed = versions.filter(status="confirmed")
    selected = confirmed
    if settings.APP_MODE == "demo":
        selected = confirmed | versions.filter(
            status="draft",
            solver_status="NOT_RUN",
            input_snapshot__data_origin="synthetic",
        ).exclude(schedule_id__in=confirmed.values("schedule_id"))
    # 하루만 배정된 표를 근거로 미계획 기간 전체를 승인하는 경우를 막는다.
    cursor = timezone.localtime(start)
    for first_day, last_day in selected.order_by("schedule__start_date").values_list(
        "schedule__start_date", "schedule__end_date"
    ):
        if first_day > cursor.date():
            break
        until = datetime.combine(last_day + timedelta(days=1), time.min, cursor.tzinfo)
        if until > cursor:
            cursor = until
    rows = (
        ShiftAssignment.objects.filter(
            employee=employee,
            shift__workplace_id=employee.workplace_id,
            work_date__range=dates,
            version__in=selected,
        )
        .select_related("version", "shift")
        .order_by("work_date", "id")
    )
    if end > cursor:
        # 마지막 날에 시작한 야간 교대의 퇴근 시각까지는 표가 다음 날로 이어진다.
        for assignment in rows:
            if assignment.shift.cross_midnight:
                left = datetime.combine(
                    assignment.work_date, assignment.shift.start_time, cursor.tzinfo
                )
                right = datetime.combine(
                    assignment.work_date + timedelta(days=1),
                    assignment.shift.end_time,
                    cursor.tzinfo,
                )
                if left <= cursor < right:
                    cursor = right
        if end > cursor:
            raise MissingSchedule("신청 전체 기간의 예정 근무표를 먼저 확인하세요.")
    return rows


def paid_minutes(employee, start, end):
    return interval_minutes(planned_assignments(employee, start, end), start, end)


def interval_minutes(rows, start, end):
    # 자정에 연차가 만료될 수 있어 실제 사용일에 따라 분을 나눈다.
    minutes = Counter()
    affected = []
    last_end = None
    for row in rows:
        try:
            intervals = work_intervals(row.shift, row.work_date)
        except ValueError as exc:
            raise Conflict("교대 시간을 먼저 검토하세요.") from exc
        for left, right in intervals:
            cursor = timezone.localtime(max(left, start))
            stop = min(right, end)
            if cursor >= stop:
                continue
            if last_end and cursor < last_end:
                raise Conflict("예정 근무가 중복되어 연차를 계산할 수 없습니다.")
            last_end = stop
            if not affected or affected[-1] != row:
                affected.append(row)
            while cursor < stop:
                midnight = datetime.combine(
                    cursor.date() + timedelta(days=1), time.min, cursor.tzinfo
                )
                boundary = min(midnight, stop)
                minutes[cursor.date()] += int((boundary - cursor).total_seconds() // 60)
                cursor = boundary
    return minutes, affected


def verify_basis(employee, minutes):
    if not minutes:
        raise Conflict("근무시간 산정 근거가 없습니다. 예정 근무와 휴게를 검토하세요.")
    contracts = list(
        EmploymentContract.objects.filter(employee=employee, weekly_minutes__gt=0)
    )
    for day in minutes:
        if (
            sum(
                c.effective_from <= day and (c.effective_to or day) >= day
                for c in contracts
            )
            != 1
        ):
            raise Conflict("사용일의 유효한 근로계약을 확인하세요.")


def allocate(leave, minutes, grants):
    if LeaveTransaction.objects.filter(request=leave).exists():
        raise Conflict("이미 사용 내역이 있는 신청입니다.")
    available = {g.pk: remaining(g) for g in grants}
    spending = Counter()
    for day, need in sorted(minutes.items()):
        for grant in grants:
            if not grant.granted_date <= day <= grant.expiry_date:
                continue
            if not 0 <= available[grant.pk] <= grant.granted_minutes:
                raise Conflict("연차 장부에 오류가 있습니다.")
            take = min(need, available[grant.pk])
            if take:
                spending[grant.pk] += take
                available[grant.pk] -= take
                need -= take
            if not need:
                break
        if need:
            raise Conflict(f"{day} 기준 사용 가능한 연차가 {need}분 부족합니다.")
    for key, amount in spending.items():
        LeaveTransaction.objects.create(
            grant_id=key, request=leave, amount_minutes=-amount, transaction_type="use"
        )


def restore(leave, grants):
    entries = list(LeaveTransaction.objects.select_for_update().filter(request=leave))
    balances = {grant.pk: remaining(grant) for grant in grants}
    if sum(row.amount_minutes for row in entries) != -leave.requested_minutes:
        raise Conflict("사용 내역 합계가 신청 시간과 다릅니다.")
    for row in entries:
        if (
            row.transaction_type != "use"
            or row.amount_minutes >= 0
            or row.grant_id not in balances
        ):
            raise Conflict("사용 기록이 유효하지 않습니다.")
        balances[row.grant_id] -= row.amount_minutes
        LeaveTransaction.objects.create(
            request=leave,
            grant_id=row.grant_id,
            transaction_type="restore",
            amount_minutes=-row.amount_minutes,
        )
    if any(not 0 <= balances[g.pk] <= g.granted_minutes for g in grants):
        raise Conflict("복구 후 잔여량이 유효하지 않습니다.")


def verify_leave_ledger(leave):
    # 승인 단계에서 이미 차감했다. 확정 단계는 장부만 검증하며 재차감하지 않는다.
    entries = list(
        LeaveTransaction.objects.select_for_update()
        .filter(request=leave)
        .select_related("grant")
    )
    if any(
        not 0 <= remaining(grant) <= grant.granted_minutes
        for grant in locked_grants(leave.employee)
    ):
        raise Conflict("연차 잔여량이 유효하지 않습니다.")
    if (
        not entries
        or any(
            row.transaction_type != "use"
            or row.amount_minutes >= 0
            or row.grant.employee_id != leave.employee_id
            for row in entries
        )
        or sum(row.amount_minutes for row in entries) != -leave.requested_minutes
    ):
        raise Conflict("승인 휴가의 차감 기록이 일치하지 않습니다.")


def locked_grants(employee):
    return list(
        LeaveGrant.objects.select_for_update()
        .filter(employee=employee)
        .prefetch_related("leavetransaction_set")
        .order_by("expiry_date", "id")
    )


def estimate_minutes(employee, start, end, shifts):
    # 근무표가 전혀 없을 때만 등록된 수요에서 근로분을 추정한다. 배정 행은 만들지 않는다.
    first = timezone.localdate(start)
    last = timezone.localdate(end - timedelta(microseconds=1))
    dates = [r["work_date"] for r in shifts]
    if (
        len(set(dates)) != len(dates)
        or min(dates) < first - timedelta(days=1)
        or max(dates) > last
    ):
        raise ValidationError("신청 구간의 날짜별 교대는 한 개씩만 지정하세요.")
    versions = ScheduleVersion.objects.filter(
        schedule__workplace_id=employee.workplace_id,
        schedule__start_date__lte=last,
        schedule__end_date__gte=min(first, min(dates)),
    )
    if versions.filter(status="confirmed").exists() or (
        settings.APP_MODE == "demo"
        and versions.filter(
            status="draft",
            solver_status="NOT_RUN",
            input_snapshot__data_origin="synthetic",
        ).exists()
    ):
        raise Conflict("이미 예정표가 있는 기간입니다. 기간을 분리해 신청하세요.")
    eligible = StaffingDemand.objects.filter(
        workplace_id=employee.workplace_id,
        shift__workplace_id=employee.workplace_id,
        work_date__in=dates,
        target_staff__gt=0,
    ).select_related("shift")
    lookup = {(d.work_date, d.shift_id): d for d in eligible}
    rows = [lookup.get((r["work_date"], r["shift_id"])) for r in shifts]
    if any(r is None for r in rows):
        raise ValidationError("해당 날짜와 교대에 등록된 인력 수요가 없습니다.")
    minutes, affected = interval_minutes(
        sorted(rows, key=lambda r: r.work_date), start, end
    )
    if len(affected) != len(rows):
        raise ValidationError("신청과 근로 시간이 겹치는 교대만 지정하세요.")
    return minutes


def daily_minutes(minutes):
    return {day.isoformat(): amount for day, amount in minutes.items()}


def approve_and_charge(leave, minutes, affected, grants):
    verify_basis(leave.employee, minutes)
    if (
        leave.status != "pending"
        or not leave.employee.is_active
        or leave.leave_type != "annual"
    ):
        raise Conflict("대기 상태, 활성 직원과 연차 유형을 확인하세요.")
    estimate = leave.leavereview_set.filter(stage="estimate").first()
    if estimate:
        planned = [
            {"work_date": row.work_date.isoformat(), "shift_id": row.shift_id}
            for row in affected
        ]
        expected = sorted(
            estimate.analysis_result["shifts"], key=lambda row: row["work_date"]
        )
        if (
            any(row.version.status != "confirmed" for row in affected)
            or expected != planned
            or estimate.analysis_result.get("daily_minutes") != daily_minutes(minutes)
        ):
            raise Conflict(
                "확정표의 교대와 날짜별 근로분이 사전 신청 근거와 일치해야 합니다."
            )
    if sum(minutes.values()) != leave.requested_minutes:
        raise Conflict("예정 근무시간이 변경되었습니다. 반려 후 다시 신청하세요.")
    if (
        overlapping(leave.employee, leave.start_at, leave.end_at)
        .exclude(pk=leave.pk)
        .exists()
    ):
        raise Conflict("다른 휴가와 겹칩니다.")
    allocate(leave, minutes, grants)
    leave.status = "approved"
    leave.save(update_fields=["status"])


@transaction.atomic
def approve_with_adjustment(adjustment, reviewer, revision, ticket):
    # 외부 재계산 및 전원 동의 확인 후 상위 확정 트랜잭션 안에서만 호출한다.
    leave = (
        LeaveRequest.objects.select_for_update()
        .select_related("employee")
        .get(
            pk=adjustment.leave_request_id,
            employee__workplace_id=adjustment.base_version.schedule.workplace_id,
        )
    )
    minutes, affected = paid_minutes(leave.employee, leave.start_at, leave.end_at)
    if {r.version_id for r in affected} != {
        adjustment.base_version_id
    } or adjustment.base_version.status != "confirmed":
        raise Conflict("단일 확정표에 해당하는 휴가만 함께 승인할 수 있습니다.")
    approve_and_charge(leave, minutes, affected, locked_grants(leave.employee))
    LeaveReview.objects.create(
        request=leave,
        reviewer=reviewer,
        stage="approve",
        recommendation="MANUAL_REVIEW",
        reason="대안 확정과 함께 승인",
        input_revision=revision,
        analysis_result={
            "adjustment_id": adjustment.pk,
            "receipt": ticket,
            "daily_minutes": daily_minutes(minutes),
        },
    )


def cancel_for_adjustment(adjustment, proposal, reviewer, revision, ticket):
    """조율 확정 때, 대안에 동의한 직원의 승인 휴가를 취소하고 연차를 복구한다.
    전원 동의와 재계산 일치를 확인한 뒤 상위 확정 트랜잭션 안에서만 호출한다."""
    ids = proposal.metrics.get("leave_request_ids", [])
    leaves = list(
        LeaveRequest.objects.select_for_update()
        .select_related("employee")
        .filter(
            pk__in=ids,
            employee__workplace_id=adjustment.base_version.schedule.workplace_id,
        )
        .order_by("id")
    )
    if len(leaves) != len(ids) or any(l.status != "approved" for l in leaves):
        raise Conflict("조정할 휴가의 상태가 바뀌었습니다. 대안을 다시 계산하세요.")
    for leave in leaves:
        # 같은 직원의 휴가가 여럿이면 앞선 복구까지 반영한 잔여량으로 다시 검사한다.
        restore(leave, locked_grants(leave.employee))
        leave.status = "cancelled"
        leave.save(update_fields=["status"])
        LeaveReview.objects.create(
            request=leave,
            reviewer=reviewer,
            stage="cancel",
            recommendation="MANUAL_REVIEW",
            reason="근무표 조율에 직원이 동의해 휴가를 취소하고 연차를 복구했습니다.",
            input_revision=revision,
            analysis_result={
                "adjustment_id": adjustment.pk,
                "proposal_id": proposal.pk,
                "receipt": ticket,
            },
        )
