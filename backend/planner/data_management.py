import csv
from io import StringIO

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.urls import path
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from . import models as m
from .common import bump, member
from .serializers import EmployeeSerializer


HEADERS = ("employee_code", "name", "skill_codes")
MAX_ROWS = 500
MAX_EXPORT_ROWS = 10000


class EmployeeFile(serializers.Serializer):
    csv = serializers.CharField(max_length=250000, trim_whitespace=False)


def csv_response(kind, headers, rows):
    response = HttpResponse("\ufeff", content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{kind}.csv"'
    response["Cache-Control"] = "private, no-store"
    writer = csv.writer(response)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([
            "'" + value if isinstance(value, str) and (
                value.lstrip().startswith(("=", "+", "-", "@"))
                or value.startswith(("\t", "\r", "\n"))
            ) else value
            for value in row
        ])
    return response


def validated_rows(text, workplace):
    reader = csv.reader(StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        if tuple(next(reader, [])) != HEADERS:
            raise ValidationError("등록 양식과 동일한 열 이름과 순서를 사용하세요.")
        codes, forms, errors = set(), [], {}
        for index, row in enumerate(reader, start=1):
            if index > MAX_ROWS:
                raise ValidationError(f"한 번에 {MAX_ROWS}행까지 등록할 수 있습니다.")
            line = str(reader.line_num)
            if len(row) != len(HEADERS) or any("\x00" in cell for cell in row):
                errors[line] = "열 개수 또는 문자 형식을 확인하세요."
                continue
            code, name, skills = (cell.strip() for cell in row)
            # 기본 MySQL collation에서 대소문자만 다른 사번도 중복될 수 있다.
            key = code.casefold()
            if key in codes:
                errors[line] = "파일에 중복된 사번이 있습니다."
                continue
            codes.add(key)
            form = EmployeeSerializer(
                data={
                    "employee_code": code,
                    "name": name,
                    "skill_codes": [skill.strip() for skill in skills.split("|")] if skills else [],
                },
                context={"workplace": workplace},
            )
            if form.is_valid():
                forms.append(form)
            else:
                errors[line] = form.errors
    except csv.Error as exc:
        raise ValidationError(f"CSV {reader.line_num}행의 형식을 확인하세요.") from exc
    if errors:
        raise ValidationError({"rows": errors})
    if not forms:
        raise ValidationError("등록할 직원 행이 없습니다.")
    return forms


@api_view(["GET"])
def inventory(request, wid):
    site = member(request, wid, manager=True).workplace
    employees = m.Employee.objects.filter(workplace=site)
    active = employees.filter(is_active=True)
    today = timezone.localdate()
    contracts = m.EmploymentContract.objects.filter(employee__in=active, effective_from__lte=today)
    current = contracts.filter(Q(effective_to__gte=today) | Q(effective_to__isnull=True))
    schedules = m.Schedule.objects.filter(workplace=site).exclude(status="archived")
    leaves = m.LeaveRequest.objects.filter(employee__workplace=site)
    demands = m.StaffingDemand.objects.filter(workplace=site)
    assignments = m.ShiftAssignment.objects.filter(
        version__schedule__workplace=site,
        version__status="confirmed",
        employee__workplace=site,
        shift__workplace=site,
        work_date=today,
    )
    operational = assignments.filter(version__metrics__demo_only=False)
    return Response({
        "revision": site.revision,
        "employees": employees.count(),
        "active_employees": active.count(),
        "missing_current_contract": active.exclude(pk__in=current.values("employee_id")).count(),
        "shifts": m.ShiftType.objects.filter(workplace=site).count(),
        "demands": demands.count(),
        "target_by_shift": dict(demands.values("shift_id").annotate(
            total=Sum("target_staff"),
        ).values_list("shift_id", "total")),
        "assigned_today_by_shift": dict(operational.values("shift__code").annotate(
            total=Count("employee_id", distinct=True),
        ).values_list("shift__code", "total")),
        "demo_assigned_today_by_shift": dict(assignments.exclude(pk__in=operational.values("pk")).values("shift__code").annotate(
            total=Count("employee_id", distinct=True),
        ).values_list("shift__code", "total")),
        "schedules": schedules.count(),
        "leaves": leaves.count(),
        "latest_leave_created_at": leaves.order_by("-created_at").values_list("created_at", flat=True).first(),
    })


@api_view(["POST"])
def import_employees(request, wid, preview):
    site = member(request, wid, manager=True).workplace
    form = EmployeeFile(data=request.data)
    form.is_valid(raise_exception=True)
    source = form.validated_data["csv"]
    if preview:
        forms = validated_rows(source, site)
        return Response({"revision": site.revision, "rows": [row.validated_data for row in forms]})
    with transaction.atomic():
        bump(request, wid)
        site = member(request, wid, manager=True).workplace
        forms = validated_rows(source, site)
        for row in forms:
            row.save(workplace=site)
    return Response({"created": len(forms), "revision": site.revision}, status=201)


@api_view(["GET"])
def export_data(request, wid, kind):
    site = member(request, wid, manager=True).workplace
    if kind == "employee-template":
        return csv_response(kind, HEADERS, [])
    exports = {
        "employees": (
            m.Employee.objects.filter(workplace=site),
            ("employee_code", "name", "is_active"),
        ),
        "contracts": (
            m.EmploymentContract.objects.filter(employee__workplace=site),
            ("employee__employee_code", "employment_type", "weekly_minutes", "effective_from", "effective_to"),
        ),
        "schedules": (
            m.ShiftAssignment.objects.filter(version__schedule__workplace=site, employee__workplace=site, shift__workplace=site),
            ("version__schedule_id", "version__version_number", "version__status", "version__solver_status", "employee__employee_code", "work_date", "shift__code", "version__metrics__demo_only"),
        ),
        "leaves": (
            m.LeaveRequest.objects.filter(employee__workplace=site),
            ("employee__employee_code", "start_at", "end_at", "requested_minutes", "status"),
        ),
        "adjustments": (
            m.AdjustmentProposal.objects.filter(request__base_version__schedule__workplace=site),
            ("request_id", "option_number", "changed_assignments", "additional_minutes", "solver_status", "status"),
        ),
    }
    if kind not in exports:
        raise NotFound()
    queryset, columns = exports[kind]
    rows = list(queryset.order_by("pk").values_list(*columns)[:MAX_EXPORT_ROWS + 1])
    if len(rows) > MAX_EXPORT_ROWS:
        raise ValidationError(f"CSV 한 파일에 최대 {MAX_EXPORT_ROWS:,}행을 내보낼 수 있습니다.")
    if kind == "schedules":
        columns = (*columns[:-1], "demo_only")
        rows = [(*row[:-1], row[-1] not in (False, "false")) for row in rows]
    return csv_response(kind, columns, rows)


urlpatterns = [
    path("data/", inventory),
    path("data/employees/preview/", import_employees, {"preview": True}),
    path("data/employees/import/", import_employees, {"preview": False}),
    path("data/export/<slug:kind>/", export_data),
]
