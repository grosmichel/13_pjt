from django.contrib import admin

from .models import Schedule, ScheduleVersion, ShiftAssignment, User

admin.site.register(User)


# 개발·테스트용 정리 화면. 모든 FK 가 PROTECT 라서 배정 -> 버전 -> 근무표 순으로만 삭제된다.
class ScheduleVersionInline(admin.TabularInline):
    model = ScheduleVersion
    fields = ("version_number", "status", "solver_status")
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True


@admin.register(Schedule)
class ScheduleAdmin(admin.ModelAdmin):
    list_display = ("id", "workplace", "start_date", "end_date", "status")
    list_filter = ("status", "workplace")
    list_select_related = ("workplace",)
    inlines = [ScheduleVersionInline]


@admin.register(ScheduleVersion)
class ScheduleVersionAdmin(admin.ModelAdmin):
    list_display = ("id", "schedule", "version_number", "status", "solver_status")
    list_filter = ("status", "solver_status")
    list_select_related = ("schedule",)
    raw_id_fields = ("schedule", "parent_version")


@admin.register(ShiftAssignment)
class ShiftAssignmentAdmin(admin.ModelAdmin):
    list_display = ("id", "version", "employee", "shift", "work_date", "is_locked")
    list_filter = ("version",)
    list_select_related = ("version", "employee", "shift")
    raw_id_fields = ("version", "employee", "shift")
