from collections import defaultdict
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .common import leave_date_window, member
from .models import Employee, LeaveRequest, ShiftAssignment, StaffingDemand, WorkPreference
from .validators import SEOUL, work_intervals


DAY = timedelta(days=1)


class DateRange(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()

    def validate(self, data):
        start, end = data["start_date"], data["end_date"]
        if start.year < 1001 or end.year > 9998 or not timedelta(0) <= end - start < 31 * DAY:
            raise serializers.ValidationError("조회 기간은 시작일부터 최대 31일까지 지정하세요.")
        return data


def shift_window(shift, day):
    start = datetime.combine(day, shift.start_time, SEOUL)
    end = datetime.combine(day, shift.end_time, SEOUL) + timedelta(days=shift.cross_midnight)
    return start, end


def overlaps(start, end, windows):
    return any(start < right and end > left for left, right in windows)


def covered_by_contract(intervals, contracts):
    days = {
        (moment - adjustment).date()
        for start, end in intervals
        for moment, adjustment in ((start, timedelta(0)), (end, timedelta(microseconds=1)))
    }
    return all(
        any(c.effective_from <= day <= (c.effective_to or day) for c in contracts)
        for day in days
    )


@api_view(["GET"])
def overview(request, wid, eid):
    member(request, wid, manager=True)
    employee = get_object_or_404(Employee, pk=eid, workplace_id=wid, is_active=True)
    form = DateRange(data=request.query_params)
    form.is_valid(raise_exception=True)
    start, end = form.validated_data["start_date"], form.validated_data["end_date"]
    contracts = list(
        employee.employmentcontract_set.filter(
            effective_from__lte=end + DAY, weekly_minutes__gt=0
        ).filter(Q(effective_to__gte=start) | Q(effective_to__isnull=True))
    )
    leaves = list(LeaveRequest.objects.filter(
        employee=employee, status="approved", **leave_date_window(start, end + DAY)
    ).values_list("start_at", "end_at"))
    occupied = list(ShiftAssignment.objects.filter(
        employee=employee, version__status="confirmed", version__schedule__workplace_id=wid,
        shift__workplace_id=wid, work_date__range=(start - DAY, end + DAY),
    ).select_related("shift"))
    assigned_days = {row.work_date for row in occupied}
    occupied_windows = [shift_window(row.shift, row.work_date) for row in occupied]
    blocked_days, blocked_shifts, preferences = set(), set(), defaultdict(list)
    for pref in WorkPreference.objects.filter(
        employee=employee, work_date__range=(start, end + DAY)
    ):
        if pref.request_type == "unavailable_day":
            blocked_days.add(pref.work_date)
        elif pref.request_type == "unavailable_shift":
            blocked_shifts.add((pref.work_date, pref.shift_id))
        elif not pref.relaxable:
            preferences[pref.work_date].append(pref)
    demands = defaultdict(list)
    for demand in StaffingDemand.objects.filter(
        workplace_id=wid, shift__workplace_id=wid, work_date__range=(start, end),
        target_staff__gt=0,
    ).select_related("shift").order_by("work_date", "shift__start_time", "shift_id"):
        demands[demand.work_date].append(demand.shift)

    result = []
    for offset in range((end - start).days + 1):
        day = start + offset * DAY
        shifts = []
        if day not in assigned_days and day not in blocked_days:
            for shift in demands[day]:
                if (day, shift.pk) in blocked_shifts or any(
                    pref.request_type == "prefer_off"
                    or (pref.request_type == "prefer_shift" and pref.shift_id != shift.pk)
                    or (pref.request_type == "avoid_shift" and pref.shift_id == shift.pk)
                    for pref in preferences[day]
                ):
                    continue
                first, last = shift_window(shift, day)
                if overlaps(first, last, leaves) or overlaps(first, last, occupied_windows):
                    continue
                try:
                    intervals = work_intervals(shift, day)
                except ValueError as exc:
                    raise ValidationError(f"{shift.code} 교대의 시각과 휴게를 확인하세요.") from exc
                if not covered_by_contract(intervals, contracts) or (
                    day + DAY in blocked_days
                    and any(right > datetime.combine(day + DAY, time.min, SEOUL) for _, right in intervals)
                ):
                    continue
                shifts.append({
                    "id": shift.pk, "code": shift.code, "start_time": shift.start_time,
                    "end_time": shift.end_time, "cross_midnight": shift.cross_midnight,
                })
        result.append({
            "date": day,
            "shifts": shifts,
            "status": (
                "assigned" if day in assigned_days else
                "unavailable" if day in blocked_days else
                "no_demand" if not demands[day] else "filtered"
            ) if not shifts else "available",
        })
    return Response({"days": result})


urlpatterns = [
    path("employees/<int:eid>/availability/", overview),
]
