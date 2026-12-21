from getpass import getpass

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from planner.models import User


class Command(BaseCommand):
    help = "v4 실험 계정의 비밀번호를 대화형으로 설정한다."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, username, **options):
        if settings.APP_MODE != "demo" or not username.startswith("demo_"):
            raise CommandError("v4 실험 전용입니다.")
        user = User.objects.filter(
            username=username,
            email__endswith="@example.invalid",
            is_active=True,
            is_staff=False,
            is_superuser=False,
        ).first()
        if user is None:
            raise CommandError("실험 계정이 없습니다.")
        password = getpass("새 비밀번호: ")
        if not password or getpass("확인: ") != password:
            raise CommandError("비밀번호를 다시 확인하세요.")
        try:
            validate_password(password, user=user)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from None
        user.set_password(password)
        user.save(update_fields=["password"])
        self.stdout.write("변경 완료")
