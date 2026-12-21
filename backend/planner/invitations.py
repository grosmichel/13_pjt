from smtplib import SMTPException

from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework import serializers
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from .accounts import site_data
from .common import Conflict, member
from .models import Employee, Membership, User, Workplace


SALT = "planner.employee-invitation"
MAX_AGE = 24 * 60 * 60


class InviteThrottle(UserRateThrottle):
    rate = "10/hour"
    scope = "invitation"


class InviteDeliveryUnavailable(APIException):
    status_code = 503
    default_detail = "초대 이메일을 보낼 수 없습니다. 메일 서버 설정을 확인하세요."


class Invitation(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    employee_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)


class Acceptance(serializers.Serializer):
    token = serializers.CharField(max_length=2048)


@api_view(["POST"])
@throttle_classes([InviteThrottle])
def send_invitation(request, wid):
    manager = member(request, wid, manager=True)
    form = Invitation(data=request.data)
    form.is_valid(raise_exception=True)
    employee = get_object_or_404(
        Employee, pk=form.validated_data["employee_id"], workplace_id=wid, is_active=True
    )
    if employee.membership_id:
        raise Conflict("이미 계정이 연결된 직원입니다.")
    if not all((settings.PUBLIC_APP_URL, settings.EMAIL_HOST, settings.DEFAULT_FROM_EMAIL)):
        raise InviteDeliveryUnavailable()
    email = form.validated_data["email"]
    token = signing.dumps(
        {"wid": wid, "employee": employee.pk, "manager": manager.pk, "email": email},
        salt=SALT,
    )
    url = f"{settings.PUBLIC_APP_URL}/join#{token}"
    try:
        sent = send_mail(
            "Shift Planner 사업장 초대",
            f"{manager.workplace.name}의 {employee.name} 직원 계정으로 초대받았습니다.\n"
            f"24시간 이내에 초대받은 이메일 주소로 로그인하거나 가입한 뒤 수락하세요.\n\n{url}",
            settings.DEFAULT_FROM_EMAIL,
            [email],
        )
    except (OSError, SMTPException) as exc:
        raise InviteDeliveryUnavailable() from exc
    if not sent:
        raise InviteDeliveryUnavailable()
    return Response(status=202)


@api_view(["POST"])
@transaction.atomic
def accept_invitation(request):
    form = Acceptance(data=request.data)
    form.is_valid(raise_exception=True)
    try:
        invite = signing.loads(form.validated_data["token"], salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature as exc:
        raise ValidationError("만료되었거나 유효하지 않은 초대입니다.") from exc
    user = get_object_or_404(User, pk=request.user.pk, is_active=True)
    if user.email.casefold() != invite["email"].casefold():
        raise ValidationError("초대받은 이메일 주소를 등록한 계정으로 로그인하세요.")
    site = get_object_or_404(Workplace.objects.select_for_update(), pk=invite["wid"])
    if not Membership.objects.filter(
        pk=invite["manager"], workplace=site, role="manager", is_active=True, user__is_active=True
    ).exists():
        raise ValidationError("초대를 발급한 관리자의 소속이 변경되었습니다.")
    user = get_object_or_404(User.objects.select_for_update(), pk=user.pk, is_active=True)
    if user.email.casefold() != invite["email"].casefold():
        raise ValidationError("계정의 이메일 주소가 변경되었습니다.")
    employee = get_object_or_404(
        Employee, workplace=site, pk=invite["employee"], is_active=True
    )
    membership = Membership.objects.filter(user=user, workplace=site).first()
    if membership or employee.membership_id:
        if membership and membership.is_active and employee.membership_id == membership.pk:
            return Response(site_data(membership))
        raise Conflict("이미 등록된 소속이 있습니다. 사업장 관리자에게 문의하세요.")
    membership = Membership.objects.create(
        user=user, workplace=site, role="employee", is_active=True
    )
    employee.membership = membership
    employee.save(update_fields=["membership"])
    Workplace.objects.filter(pk=site.pk).update(revision=F("revision") + 1)
    site.refresh_from_db(fields=["revision"])
    return Response(site_data(membership), status=201)


urlpatterns = [
    path("auth/invitations/accept/", accept_invitation),
    path("workplaces/<int:wid>/invitations/", send_invitation),
]
