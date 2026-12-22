"""사업장 안에서 조건을 조회·수정한다. 상태 전이는 전용 API로 분리한다."""

from django.conf import settings
from django.db import transaction
from django.db.models import Max, Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import MethodNotAllowed, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import models as m
from . import serializers as s
from .common import Conflict, bump, member, page

RESOURCES = {
    "memberships": s.MembershipSerializer,
    "employees": s.EmployeeSerializer,
    "shifts": s.ShiftSerializer,
    "demands": s.DemandSerializer,
    "preferences": s.PreferenceSerializer,
    "availability": s.AvailabilitySerializer,
    "company-policies": s.PolicySerializer,
    "rules": s.RuleSerializer,
    "schedules": s.ScheduleSerializer,
    "employees/<int:eid>/contracts": s.ContractSerializer,
}


def scoped_rows(membership, model, eid):
    """상세 조회에도 목록과 같은 사업장 및 본인 조건을 적용한다."""
    workplace = membership.workplace
    context = {"member": membership, "workplace": workplace}
    employees = m.Employee.objects.filter(workplace=workplace)
    if membership.role != "manager":
        employees = employees.filter(membership=membership, is_active=True)

    if model is m.EmploymentContract:
        employee = get_object_or_404(employees, pk=eid)
        context["employee"] = employee
        rows = model.objects.filter(employee=employee)
    elif model is m.Employee:
        rows = employees
    elif model in (m.WorkPreference, m.AvailabilityPattern):
        rows = model.objects.filter(employee__in=employees)
    else:
        rows = model.objects.filter(workplace=workplace)
    return rows.order_by("pk"), context


def filter_rows(request, rows):
    params = request.query_params
    if rows.model is m.Employee:
        q = params.get("q", "").strip()
        if q:
            q = serializers.CharField(max_length=50).run_validation(q)
            rows = rows.filter(Q(name__icontains=q) | Q(employee_code__icontains=q))
        if "is_active" in params:
            rows = rows.filter(is_active=serializers.BooleanField().run_validation(params["is_active"]))
        if "ordering" in params:
            ordering = serializers.ChoiceField(
                choices=("pk", "-pk", "name", "-name", "employee_code", "-employee_code")
            ).run_validation(params["ordering"])
            rows = rows.order_by(ordering, "pk")
    if rows.model is m.AvailabilityPattern and "employee_id" in params:
        rows = rows.filter(employee_id=serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(params["employee_id"]))
    if rows.model in (m.StaffingDemand, m.WorkPreference):
        for key in ("work_date", "shift_id", "employee_id"):
            if key not in params or (
                key == "employee_id" and rows.model is m.StaffingDemand
            ):
                continue
            field = (
                serializers.DateField()
                if key == "work_date"
                else serializers.IntegerField(min_value=1, max_value=2**63 - 1)
            )
            rows = rows.filter(**{key: field.run_validation(params[key])})
    if rows.model is m.Schedule:
        rows = rows.order_by("-start_date", "-pk")
    return rows


def create_record(serializer, context):
    model = serializer.Meta.model
    workplace = context["workplace"]
    if model is m.EmploymentContract:
        serializer.save(employee=context["employee"])
    elif model in (m.WorkPreference, m.AvailabilityPattern):
        serializer.save()
    elif model is m.CompanyPolicy:
        # 같은 제목으로 새 규정을 추가해 과거 규정과 승인 근거를 보존한다.
        latest = model.objects.filter(
            workplace=workplace, title=serializer.validated_data["title"]
        ).aggregate(highest=Max("version"))["highest"]
        serializer.save(workplace=workplace, version=(latest or 0) + 1)
    elif model is m.ConstraintRule:
        serializer.save(workplace=workplace, status="pending")
    elif model is m.Schedule:
        serializer.save(workplace=workplace, status="draft")
    else:
        serializer.save(workplace=workplace)


def delete_schedule(schedule):
    """근무표 기간을 상태와 관계없이 버전·배정·조율·동의 기록까지 함께 삭제한다 (사업장 잠금 안에서 호출)."""
    versions = m.ScheduleVersion.objects.filter(schedule=schedule)
    requests_ = m.AdjustmentRequest.objects.filter(base_version__in=versions)
    proposals = m.AdjustmentProposal.objects.filter(request__in=requests_)
    m.EmployeeConsent.objects.filter(proposal__in=proposals).delete()
    m.AssignmentChange.objects.filter(proposal__in=proposals).delete()
    proposals.delete()
    requests_.delete()
    m.ShiftAssignment.objects.filter(version__in=versions).delete()
    versions.update(parent_version=None)
    versions.delete()
    schedule.delete()


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def collection(request, wid, resource, eid=None):
    return records(request, wid, resource, eid)


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def detail(request, wid, resource, pk, eid=None):
    return records(request, wid, resource, eid, pk)


def records(request, wid, resource, eid=None, pk=None):
    serializer_class = RESOURCES[resource]
    model = serializer_class.Meta.model
    reading = request.method in ("GET", "HEAD")
    manager_only = model in (m.Membership, m.StaffingDemand, m.Schedule)
    if not reading:
        manager_only = model not in (m.WorkPreference, m.AvailabilityPattern)
    membership = member(request, wid, manager=manager_only)
    if reading:
        if model is m.ConstraintRule and membership.role != "manager":
            serializer_class = s.StaffRuleSerializer
        rows, _ = scoped_rows(membership, model, eid)
        if pk is not None:
            return Response(serializer_class(get_object_or_404(rows, pk=pk)).data)
        return page(request, filter_rows(request, rows), serializer_class)

    if not isinstance(request.data, dict):
        raise ValidationError("JSON 객체를 입력하세요.")
    if pk is not None and (
        model in (m.CompanyPolicy, m.ConstraintRule)
        or (model is m.Schedule and request.method != "DELETE")
    ):
        raise MethodNotAllowed(request.method)
    if request.method == "DELETE" and model is m.EmploymentContract:
        raise MethodNotAllowed(request.method)

    with transaction.atomic():
        # 사업장 잠금 획득 후 권한과 참조 상태를 다시 읽는다.
        bump(request, wid)
        membership = member(request, wid, manager=manager_only)
        rows, context = scoped_rows(membership, model, eid)
        obj = get_object_or_404(rows, pk=pk) if pk is not None else None
        data = request.data.copy()
        data.pop("expected_revision", None)
        if request.method == "DELETE":
            if model is m.Schedule:
                delete_schedule(obj)
                return Response(status=status.HTTP_204_NO_CONTENT)
            if model is m.ShiftType and s.in_shift_group(obj):
                raise Conflict("휴게 중 근무군에서 참조하는 교대입니다.")
            if model not in (m.Employee, m.Membership):
                try:
                    obj.delete()
                except ProtectedError as exc:
                    raise Conflict(
                        "기존 기록에서 참조하므로 삭제할 수 없습니다."
                    ) from exc
                return Response(status=status.HTTP_204_NO_CONTENT)
            data = {"is_active": False}
        if not data:
            raise ValidationError("입력할 항목이 없습니다.")
        serializer = serializer_class(
            obj, data=data, partial=obj is not None, context=context
        )
        serializer.is_valid(raise_exception=True)
        if obj is None:
            create_record(serializer, context)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        serializer.save()
        return Response(serializer.data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def approve_rule(request, wid, pk):
    member(request, wid, manager=True)
    if not isinstance(request.data, dict) or set(request.data) != {"expected_revision"}:
        raise ValidationError("현재 사업장 변경 번호만 입력하세요.")
    bump(request, wid)
    member(request, wid, manager=True)
    rule = get_object_or_404(m.ConstraintRule, workplace_id=wid, pk=pk)
    if rule.status != "pending":
        raise Conflict("검토 대기 중인 규칙만 승인할 수 있습니다.")
    if settings.APP_MODE == "demo":
        rule.parameters = {**rule.parameters, "demo_only": True}
    elif rule.parameters.get("demo_only"):
        raise Conflict("실험용 규칙은 운영에서 승인할 수 없습니다.")
    rule.status = "approved"
    rule.approved_by = request.user
    rule.save(update_fields=["status", "approved_by", "parameters"])
    return Response(s.RuleSerializer(rule).data)


urlpatterns = [path("rules/<int:pk>/approve/", approve_rule)]
for resource in RESOURCES:
    urlpatterns += [
        path(f"{resource}/", collection, {"resource": resource}),
        path(f"{resource}/<int:pk>/", detail, {"resource": resource}),
    ]


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def environment(request, wid):
    """교대와 수요를 함께 읽고 같은 변경 번호로 저장한다."""
    mship = member(request, wid, manager=True)
    resources = {"shifts": s.ShiftSerializer, "demands": s.DemandSerializer}
    if request.method == "PATCH":
        if set(request.data) - {"expected_revision", *resources}:
            raise ValidationError("지원하지 않는 일괄 변경 항목입니다.")
        bump(request, wid)
        mship = member(request, wid, manager=True)
        count = 0
        for key, cls in resources.items():
            changes = request.data.get(key, [])
            if not isinstance(changes, list):
                raise ValidationError({key: "배열을 입력하세요."})
            seen = set()
            rows, context = scoped_rows(mship, cls.Meta.model, None)
            for item in changes:
                if not isinstance(item, dict):
                    raise ValidationError({key: "JSON 객체가 필요합니다."})
                fields = item.copy()
                pk = fields.pop("id", None)
                if not fields or (
                    "id" in item
                    and (type(pk) is not int or not 0 < pk < 2**63 or pk in seen)
                ):
                    raise ValidationError({key: "빈 항목 또는 중복된 번호입니다."})
                seen.add(pk)
                obj = get_object_or_404(rows, pk=pk) if pk else None
                form = cls(obj, data=fields, partial=bool(obj), context=context)
                form.is_valid(raise_exception=True)
                if obj:
                    form.save()
                else:
                    create_record(form, context)
                count += 1
        if not count:
            raise ValidationError("변경할 항목이 없습니다.")
    result = {"revision": mship.workplace.revision}
    for key, cls in resources.items():
        rows, context = scoped_rows(mship, cls.Meta.model, None)
        result[key] = cls(rows, many=True, context=context).data
    return Response(result)


urlpatterns.append(path("environment/", environment))
