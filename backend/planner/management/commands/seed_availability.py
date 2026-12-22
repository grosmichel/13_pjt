from datetime import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Min

from planner.models import AvailabilityPattern, Employee


class Command(BaseCommand):
    help = (
        "근무 가능 패턴이 하나도 없는 활성 직원에게 계약 시작일부터 모든 요일 하루 전체 패턴을 채운다. "
        "v4 처럼 가능 시간 원본이 없는 실험 데이터 전용이며, 이미 패턴이 있는 직원은 건드리지 않는다."
    )

    def add_arguments(self, parser):
        parser.add_argument("--workplace", type=int, help="사업장 ID (생략하면 전체)")

    def handle(self, *args, workplace=None, **options):
        if settings.APP_MODE != "demo":
            raise CommandError("실험(demo) 모드 전용입니다. 운영 직원은 본인 가능 시간을 제출해야 합니다.")
        staff = Employee.objects.filter(is_active=True).exclude(
            pk__in=AvailabilityPattern.objects.values("employee_id")
        ).annotate(first=Min("employmentcontract__effective_from"))
        if workplace:
            staff = staff.filter(workplace_id=workplace)
        created, skipped = 0, 0
        with transaction.atomic():
            for employee in staff.order_by("pk"):
                if employee.first is None:
                    skipped += 1
                    continue
                AvailabilityPattern.objects.bulk_create(
                    AvailabilityPattern(
                        employee=employee, weekday=weekday, start_time=time(0), end_time=time(0),
                        effective_from=employee.first,
                    )
                    for weekday in range(7)
                )
                created += 1
        self.stdout.write(f"패턴 생성 직원 {created}명, 계약이 없어 건너뜀 {skipped}명")
