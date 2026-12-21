from django.db import models


class Employee(models.Model):
    ROLE_MANAGER = "MANAGER"
    ROLE_STAFF = "STAFF"
    ROLE_CHOICES = [(ROLE_MANAGER, "Manager"), (ROLE_STAFF, "Staff")]

    emp_id = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=50)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_STAFF)
    max_weekly_minutes = models.PositiveIntegerField(default=52 * 60)

    def __str__(self):
        return f"{self.emp_id} {self.name}"


class Shift(models.Model):
    # 시각은 당일 00:00 기준 분. 야간 근무는 end_minute 이 1440 을 넘을 수 있다 (예: 22:00~07:00 -> 1320~1860).
    code = models.CharField(max_length=10, primary_key=True)
    start_minute = models.PositiveIntegerField()
    end_minute = models.PositiveIntegerField()
    break_minutes = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.code


class DailyDemand(models.Model):
    date = models.DateField()
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE)
    required_count = models.PositiveIntegerField()
    required_role = models.CharField(max_length=20, blank=True, default="")  # 비어 있으면 자격 조건 없음

    class Meta:
        unique_together = ("date", "shift")


class ScheduleAssignment(models.Model):
    date = models.DateField()
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="assignments")
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE)
    is_confirmed = models.BooleanField(default=False)

    class Meta:
        unique_together = ("date", "employee")
        ordering = ["date", "shift_id", "employee__emp_id"]
