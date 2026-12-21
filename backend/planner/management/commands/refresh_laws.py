from datetime import date
from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import APIException
from planner.laws import refresh


class Command(BaseCommand):
    help = "팀장 서버에서 법령 원문을 받습니다. 저장된 원문은 별도 검토 대상입니다."

    def add_arguments(self, parser):
        parser.add_argument("start", type=date.fromisoformat)
        parser.add_argument("end", type=date.fromisoformat)

    def handle(self, start, end, **options):
        if end < start:
            raise CommandError("기간을 확인하세요.")
        try:
            count = refresh(start, end)
        except APIException as exc:
            raise CommandError(
                f"{exc.status_code} 기존 원문 유지 · 최신성 미확인 · {exc.detail}"
            ) from exc
        self.stdout.write(f"{count}건 신규 저장 · 검토 필요")
