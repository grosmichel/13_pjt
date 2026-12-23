from django.contrib import auth
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoError
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.urls import path
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from .models import User, Workplace, Membership, Employee, LawRule
from .common import member, bump, Conflict, Pages


class AccountThrottle(SimpleRateThrottle):
    scope = "account"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": request.META.get("REMOTE_ADDR", "unknown"),
        }


class SignIn(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(trim_whitespace=False, max_length=128)


class ProfileEdit(serializers.ModelSerializer):
    email = serializers.EmailField(max_length=254)

    class Meta:
        model = User
        fields = ("email",)


class CurrentPassword(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False, max_length=128)

    def validate_current_password(self, value):
        if not self.context["user"].check_password(value):
            raise serializers.ValidationError("현재 비밀번호를 확인하세요.")
        return value


class PasswordChange(CurrentPassword):
    password = serializers.CharField(trim_whitespace=False, max_length=128)
    password_confirm = serializers.CharField(trim_whitespace=False, max_length=128)

    def validate(self, data):
        if data["password"] != data["password_confirm"]:
            raise serializers.ValidationError({"password_confirm": "비밀번호가 일치하지 않습니다."})
        if data["password"] == data["current_password"]:
            raise serializers.ValidationError({"password": "현재 비밀번호와 다른 값을 입력하세요."})
        try:
            validate_password(data["password"], self.context["user"])
        except DjangoError as exc:
            raise serializers.ValidationError({"password": exc.messages})
        return data


class Signup(serializers.ModelSerializer):
    account_type = serializers.ChoiceField(
        choices=("manager", "employee"), default="manager", write_only=True
    )
    password = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=128
    )
    password_confirm = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=128
    )

    class Meta:
        model = User
        fields = ("id", "username", "email", "password", "password_confirm", "account_type")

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

    @transaction.atomic
    def create(self, validated_data):
        account_type = validated_data.pop("account_type")
        user = User.objects.create_user(**validated_data)
        if account_type == "employee":
            group, _ = Group.objects.get_or_create(name=User.EMPLOYEE_ACCOUNT_GROUP)
            user.groups.add(group)
        return user


class Site(serializers.ModelSerializer):
    headcount = serializers.IntegerField(
        min_value=0, max_value=2147483647
    )

    class Meta:
        model = Workplace
        fields = (
            "id", "name", "industry",
            "headcount", "work_system", "revision"
        )
        read_only_fields = ("revision",)

    @transaction.atomic
    def create(self, validated_data):
        workplace = super().create(validated_data)

        LawRule.objects.bulk_create([
            LawRule(
                workplace=workplace,
                rule_type="BREAK_MIN",
                parameters={
                    "at_240_minutes": 30,
                    "at_480_minutes": 60,
                },
                reference="근로기준법 제54조 제1항",
            ),
            LawRule(
                workplace=workplace,
                rule_type="DAILY_MAX",
                parameters={"minutes": 480},
                reference="근로기준법 제50조 제2항",
            ),
            LawRule(
                workplace=workplace,
                rule_type="WEEKLY_MAX",
                parameters={"minutes": 2400},
                reference="근로기준법 제50조 제1항",
            ),
            LawRule(
                workplace=workplace,
                rule_type="WEEKLY_REST",
                parameters={"min_days_off": 1},
                reference="근로기준법 제55조 제1항",
            ),
        ])

        return workplace

def profile(user):
    return dict(
        Signup(user).data,
        law_reviewer=user.is_staff,
        account_type="employee" if user.is_employee_account() else "manager",
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def csrf(request):
    return Response({"csrfToken": get_token(request)})


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AccountThrottle])
@csrf_protect
def signup(request):
    form = Signup(data=request.data)
    form.is_valid(raise_exception=True)
    user = form.save()
    auth.login(request, user)
    return Response(profile(user), status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AccountThrottle])
@csrf_protect
def login(request):
    form = SignIn(data=request.data)
    form.is_valid(raise_exception=True)
    user = auth.authenticate(request, **form.validated_data)
    if user is None:
        raise serializers.ValidationError("아이디 또는 비밀번호를 확인하세요.")
    auth.login(request, user)
    return Response(profile(user))


@api_view(["POST"])
def logout(request):
    auth.logout(request)
    return Response(status=204)


@api_view(["GET", "PATCH"])
def me(request):
    if request.method == "PATCH":
        form = ProfileEdit(request.user, data=request.data)
        form.is_valid(raise_exception=True)
        # 다른 요청이 변경한 비밀번호나 활성 상태를 덮어쓰지 않는다.
        request.user.email = form.validated_data["email"]
        request.user.save(update_fields=["email"])
    return Response(profile(request.user))


@api_view(["POST"])
@throttle_classes([AccountThrottle])
def change_password(request):
    with transaction.atomic():
        user = get_object_or_404(User.objects.select_for_update(), pk=request.user.pk, is_active=True)
        form = PasswordChange(data=request.data, context={"user": user})
        form.is_valid(raise_exception=True)
        user.set_password(form.validated_data["password"])
        user.save(update_fields=["password"])
    auth.update_session_auth_hash(request, user)
    return Response(status=204)


@api_view(["POST"])
@throttle_classes([AccountThrottle])
def deactivate(request):
    with transaction.atomic():
        user = get_object_or_404(User.objects.select_for_update(), pk=request.user.pk, is_active=True)
        form = CurrentPassword(data=request.data, context={"user": user})
        form.is_valid(raise_exception=True)
        if Membership.objects.filter(user=user, is_active=True, role="manager").exists():
            raise Conflict("관리 중인 사업장이 있습니다. 관리자 소속을 정리한 후 다시 시도하세요.")
        user.is_active = False
        user.set_unusable_password()
        user.save(update_fields=["is_active", "password"])
    auth.logout(request)
    return Response(status=204)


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
        user = get_object_or_404(User.objects.select_for_update(), pk=request.user.pk, is_active=True)
        if user.is_employee_account():
            raise PermissionDenied("직원 계정은 이메일 초대로 사업장에 가입하세요.")
        m = Membership.objects.create(
            user=user,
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
    path("auth/password/", change_password),
    path("auth/deactivate/", deactivate),
    path("workplaces/", sites),
    path("workplaces/<int:wid>/", site),
]
