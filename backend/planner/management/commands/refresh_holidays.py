from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from rest_framework.exceptions import APIException

from planner.services import refresh_holidays


class Command(BaseCommand):
    help = "한국천문연구원 특일 정보 API에서 법정 공휴일을 받아 저장합니다. 기본값은 올해와 내년입니다."

    def add_arguments(self, parser):
        parser.add_argument("years", type=int, nargs="*")

    def handle(self, years, **options):
        this_year = timezone.localdate().year
        for year in years or [this_year, this_year + 1]:
            try:
                found = refresh_holidays(year)
            except APIException as exc:
                raise CommandError(f"{year}년 공휴일을 받지 못했습니다 · {exc.detail}") from None
            self.stdout.write(f"{year}년 공휴일 {len(found)}일 저장")
