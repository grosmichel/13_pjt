from django.contrib import admin

from .models import DailyDemand, Employee, ScheduleAssignment, Shift


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("emp_id", "name", "role", "max_weekly_minutes")
    list_filter = ("role",)
    search_fields = ("emp_id", "name")


@admin.register(Shift)
class ShiftAdmin(admin.ModelAdmin):
    # 시각은 당일 00:00 기준 분 (예: 09:00 -> 540)
    list_display = ("code", "start_minute", "end_minute", "break_minutes")


@admin.register(DailyDemand)
class DailyDemandAdmin(admin.ModelAdmin):
    list_display = ("date", "shift", "required_count", "required_role")
    list_filter = ("shift", "required_role")
    date_hierarchy = "date"
    list_select_related = ("shift",)


@admin.register(ScheduleAssignment)
class ScheduleAssignmentAdmin(admin.ModelAdmin):
    list_display = ("date", "employee", "shift", "is_confirmed")
    list_filter = ("is_confirmed", "shift")
    search_fields = ("employee__emp_id", "employee__name")
    date_hierarchy = "date"
    list_select_related = ("employee", "shift")
    autocomplete_fields = ("employee",)
