"""공휴일 조회·추가·삭제와 법정 공휴일 불러오기 API. 업무 로직은 services.py 에 둔다.
공휴일은 표시용이며 근무표 계산 입력이 아니므로 사업장 변경 번호를 올리지 않는다."""

from datetime import date

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .common import member
from .models import Holiday
from .services import add_holiday, ensure_holidays, refresh_holidays


def holiday_data(row):
    return dict(id=row.id, date=row.date, name=row.name, national=row.workplace_id is None)


def day_param(request, key):
    try:
        return date.fromisoformat(request.query_params[key])
    except (KeyError, ValueError):
        raise ValidationError({key: "날짜를 YYYY-MM-DD 형식으로 지정하세요."}) from None


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def holidays(request, wid):
    if request.method == "POST":
        member(request, wid, manager=True)
        row = add_holiday(wid, request.data.get("date"), request.data.get("name"))
        return Response(holiday_data(row), status=201)
    member(request, wid)
    start, end = day_param(request, "start"), day_param(request, "end")
    if end < start or (end - start).days > 400:
        raise ValidationError({"end": "조회 기간은 시작일부터 400일 이내로 지정하세요."})
    # 불러오기 버튼을 누르지 않아도 처음 조회하는 해의 법정 공휴일을 받아 둔다.
    for year in range(start.year, end.year + 1):
        ensure_holidays(year)
    rows = Holiday.objects.filter(
        Q(workplace__isnull=True) | Q(workplace_id=wid), date__range=(start, end)
    ).order_by("date", "workplace_id")
    return Response([holiday_data(row) for row in rows])


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def holiday(request, wid, hid):
    # 법정 공휴일은 API 값으로만 바뀐다. 사업장이 추가한 휴일만 지울 수 있다.
    member(request, wid, manager=True)
    get_object_or_404(Holiday, pk=hid, workplace_id=wid).delete()
    return Response(status=204)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def holiday_refresh(request, wid):
    member(request, wid, manager=True)
    year = request.data.get("year")
    if type(year) is not int:
        raise ValidationError({"year": "연도를 숫자로 지정하세요."})
    found = refresh_holidays(year)
    return Response(dict(year=year, count=len(found)))


urlpatterns = [
    path("holidays/", holidays),
    path("holidays/<int:hid>/", holiday),
    path("holidays/refresh/", holiday_refresh),
]
