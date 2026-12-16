from datetime import date

from django.core.management.base import BaseCommand

from schedules.models import DailyDemand, Employee, ScheduleAssignment, Shift

EMPLOYEES = [
    ("EMP_01", "김매니저", "MANAGER"),
    ("EMP_02", "이매니저", "MANAGER"),
    ("EMP_03", "박직원", "STAFF"),
    ("EMP_04", "최직원", "STAFF"),
]

# code, start, end, break (분). N 은 22:00 ~ 다음날 07:00
SHIFTS = [
    ("D", 7 * 60, 15 * 60, 60),
    ("E", 14 * 60, 22 * 60, 60),
    ("N", 22 * 60, 31 * 60, 60),
]

DAY1 = date(2026, 12, 21)
DAY2 = date(2026, 12, 22)

# date, shift, required_count, required_role
DEMANDS = [
    (DAY1, "D", 2, "MANAGER"), (DAY1, "E", 1, ""), (DAY1, "N", 1, ""),
    (DAY2, "D", 2, "MANAGER"), (DAY2, "E", 1, ""), (DAY2, "N", 1, ""),
]

# date, emp_id, shift
ASSIGNMENTS = [
    (DAY1, "EMP_01", "D"), (DAY1, "EMP_03", "D"), (DAY1, "EMP_02", "E"), (DAY1, "EMP_04", "N"),
    (DAY2, "EMP_02", "D"), (DAY2, "EMP_03", "D"), (DAY2, "EMP_01", "E"), (DAY2, "EMP_04", "N"),
]


class Command(BaseCommand):
    help = "Postman 테스트용 직원/근무/수요/배정 데이터를 초기화 후 입력합니다."

    def handle(self, *args, **options):
        ScheduleAssignment.objects.all().delete()
        DailyDemand.objects.all().delete()
        Employee.objects.all().delete()
        Shift.objects.all().delete()

        for emp_id, name, role in EMPLOYEES:
            Employee.objects.create(emp_id=emp_id, name=name, role=role, max_weekly_minutes=52 * 60)
        for code, start, end, brk in SHIFTS:
            Shift.objects.create(code=code, start_minute=start, end_minute=end, break_minutes=brk)
        for d, code, count, role in DEMANDS:
            DailyDemand.objects.create(date=d, shift_id=code, required_count=count, required_role=role)
        for d, emp_id, code in ASSIGNMENTS:
            ScheduleAssignment.objects.create(
                date=d, employee=Employee.objects.get(emp_id=emp_id), shift_id=code, is_confirmed=True
            )

        self.stdout.write(self.style.SUCCESS(
            f"seed 완료: 직원 {len(EMPLOYEES)}명, 근무 {len(SHIFTS)}종, 배정 {len(ASSIGNMENTS)}건"
        ))
