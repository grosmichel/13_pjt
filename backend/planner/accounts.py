from django.conf import settings
from django.contrib import auth
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoError
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.middleware.csrf import get_token
from django.urls import path
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from .models import User, Workplace, Membership, Employee
from .common import member, bump, Pages


class Signup(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=128
    )
    password_confirm = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=128
    )

    class Meta:
        model = User
        fields = ("id", "username", "email", "password", "password_confirm")

    def validate(self, data):
        if data.pop("password_confirm") != data["password"]:
            raise serializers.ValidationError(
                {"password_confirm": "비밀번호가 일치하지 않습니다."}
            )
        try:
            validate_password(
                data["password"], User(username=data["username"], email=data["email"])
            )
        except DjangoError as e:
            raise serializers.ValidationError({"password": e.messages})
        return data

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class Site(serializers.ModelSerializer):
    headcount = serializers.IntegerField(min_value=0, max_value=2147483647)

    class Meta:
        model = Workplace
        fields = ("id", "name", "industry", "headcount", "work_system", "revision")
        read_only_fields = ("revision",)


def profile(user):
    return dict(Signup(user).data, mode=settings.APP_MODE, mock=settings.AI_MOCK)


@api_view(["GET"])
@permission_classes([AllowAny])
def csrf(request):
    return Response({"csrfToken": get_token(request)})


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AnonRateThrottle])
@csrf_protect
def signup(request):
    form = Signup(data=request.data)
    form.is_valid(raise_exception=True)
    user = form.save()
    auth.login(request, user)
    return Response(profile(user), status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AnonRateThrottle])
@csrf_protect
def login(request):
    if not isinstance(request.data, dict) or not all(
        isinstance(request.data.get(k), str) and request.data[k]
        for k in ("username", "password")
    ):
        raise serializers.ValidationError("계정 정보를 입력하세요.")
    user = auth.authenticate(
        request, username=request.data["username"], password=request.data["password"]
    )
    if user is None:
        raise serializers.ValidationError("아이디 또는 비밀번호를 확인하세요.")
    auth.login(request, user)
    return Response(profile(user))


@api_view(["POST"])
def logout(request):
    auth.logout(request)
    return Response(status=204)


@api_view(["GET"])
def me(request):
    return Response(profile(request.user))


def site_data(m):
    if hasattr(m, "active_employee_id"):
        employee_id = m.active_employee_id
    else:
        employee_id = (
            Employee.objects.filter(membership=m, workplace=m.workplace, is_active=True)
            .values_list("pk", flat=True)
            .first()
        )
    return dict(Site(m.workplace).data, role=m.role, employee_id=employee_id)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def sites(request):
    if request.method == "GET":
        # 페이지에 포함된 소속만 읽고 직원 번호는 같은 쿼리에서 조회한다.
        employee = Employee.objects.filter(
            membership_id=OuterRef("pk"),
            workplace_id=OuterRef("workplace_id"),
            is_active=True,
        ).order_by("pk")
        rows = (
            Membership.objects.filter(user=request.user, is_active=True)
            .select_related("workplace")
            .annotate(active_employee_id=Subquery(employee.values("pk")[:1]))
            .order_by("pk")
        )
        pager = Pages()
        memberships = pager.paginate_queryset(rows, request)
        return pager.get_paginated_response([site_data(m) for m in memberships])
    form = Site(data=request.data)
    form.is_valid(raise_exception=True)
    with transaction.atomic():
        m = Membership.objects.create(
            user=request.user,
            workplace=form.save(revision=0),
            is_active=True,
            role="manager",
        )
    return Response(site_data(m), status=201)


@api_view(["GET", "PATCH"])
def site(request, wid):
    m = member(request, wid, manager=request.method == "PATCH")
    if request.method == "GET":
        return Response(site_data(m))
    with transaction.atomic():
        bump(request, wid)
        m = member(request, wid, manager=True)
        form = Site(m.workplace, data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        form.save()
        return Response(site_data(m))


urlpatterns = [
    path("auth/csrf/", csrf),
    path("auth/signup/", signup),
    path("auth/login/", login),
    path("auth/logout/", logout),
    path("auth/me/", me),
    path("workplaces/", sites),
    path("workplaces/<int:wid>/", site),
]
