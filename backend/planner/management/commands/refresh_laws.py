from datetime import date, timedelta
from time import sleep

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from rest_framework.exceptions import APIException

from lawreview.services import analysis_due, analyze_latest, sync_due, sync_sources


class Command(BaseCommand):
    help = "국가법령정보센터 원문을 저장하고 설정된 경우 검토 제안을 생성합니다."

    def add_arguments(self, parser):
        parser.add_argument("start", type=date.fromisoformat, nargs="?")
        parser.add_argument("end", type=date.fromisoformat, nargs="?")
        parser.add_argument("--if-due", action="store_true")
        parser.add_argument("--watch", action="store_true")
        parser.add_argument("--skip-analysis", action="store_true")

    def handle(self, start, end, **options):
        if (start is None) != (end is None) or (start and end < start):
            raise CommandError("시작일과 종료일을 함께 입력하세요.")
        if options["watch"] and start:
            raise CommandError("주기 실행은 실행일 기준 기간을 사용합니다.")
        while True:
            synced = False
            if not (options["watch"] or options["if_due"]) or sync_due():
                today = timezone.localdate()
                try:
                    run = sync_sources(start or today, end or today + timedelta(days=31))
                except APIException as exc:
                    reason = f"{exc.status_code} 원문 보존 · 수집 확인 필요 · {exc.detail}"
                    if not options["watch"]:
                        raise CommandError(reason) from None
                    self.stderr.write(reason)
                else:
                    synced = True
                    self.stdout.write(f"{run.result['added']}건 신규 저장 · 검토 필요")
            if not options["skip_analysis"] and all((
                settings.GMS_API_KEY, settings.GMS_BASE_URL, settings.LAW_LLM_MODEL,
            )) and (synced or ((options["watch"] or options["if_due"]) and analysis_due())):
                try:
                    review = analyze_latest()
                except APIException as exc:
                    self.stderr.write(f"원문 저장 완료 · LLM 분석 실패 · {exc.detail}")
                else:
                    self.stdout.write(f"검토 제안 #{review.pk} · {review.status}")
            if not options["watch"]:
                return
            try:
                sleep(300)
            except KeyboardInterrupt:
                return
