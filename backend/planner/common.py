from datetime import datetime, time, timedelta

from django.db import IntegrityError
from django.db.models import Case, F, OuterRef, Subquery, When
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import exception_handler
from .models import Membership, Workplace


def leave_date_window(first_day, last_day):
    start = timezone.make_aware(datetime.combine(first_day, time.min))
    end = timezone.make_aware(datetime.combine(last_day + timedelta(days=1), time.min))
    return {"end_at__gte": start, "start_at__lt": end}


def version_for_work_date(candidates):
    """배정 유무와 관계없이 그 날짜에 적용할 버전을 고른다."""
    return Subquery(candidates.filter(
        schedule__start_date__lte=OuterRef("work_date"),
        schedule__end_date__gte=OuterRef("work_date"),
    ).order_by(
        Case(When(status="confirmed", then=0), default=1), "-pk",
    ).values("id")[:1])


class Conflict(APIException):
    status_code = 409
    default_detail = "상태가 변경되었습니다. 새로 조회하세요."
    default_code = "conflict"


def csrf_failure(request, reason=""):
    return JsonResponse(
        dict(code="csrf", message="보안 토큰을 새로 받아주세요.", details={}),
        status=403,
    )


def handle_error(exc, context):
    if isinstance(exc, IntegrityError):
        exc = Conflict("중복 또는 연결된 데이터가 있습니다.")
    response = exception_handler(exc, context)
    if response is None:
        return None
    data = response.data
    detail = data.get("detail") if isinstance(data, dict) else None
    response.data = {
        "code": getattr(detail, "code", str(response.status_code)),
        "message": str(detail or "입력값과 현재 상태를 확인하세요."),
        "details": data,
    }
    return response


def member(request, wid, manager=False):
    membership = get_object_or_404(
        Membership.objects.select_related("workplace"),
        workplace_id=wid,
        user=request.user,
        is_active=True,
    )
    if manager and membership.role != "manager":
        raise PermissionDenied("사업장 관리자만 사용할 수 있습니다.")
    return membership


def bump(request, wid):
    # 조건부 갱신과 후속 변경을 같은 트랜잭션에서 수행한다.
    rev = request.data.get("expected_revision")
    if type(rev) is not int or not 0 <= rev < 2147483647:
        raise ValidationError(
            {"expected_revision": "현재 사업장 변경 번호가 필요합니다."}
        )
    if not Workplace.objects.filter(pk=wid, revision=rev).update(
        revision=F("revision") + 1
    ):
        raise Conflict()
    return Workplace.objects.get(pk=wid)


class Pages(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


def page(request, queryset_or_list, serializer=None):
    pager = Pages()
    rows = pager.paginate_queryset(queryset_or_list, request)
    return pager.get_paginated_response(
        serializer(rows, many=True).data if serializer else rows
    )
