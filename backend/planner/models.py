"""업무 테이블은 첨부 ERD의 물리 이름 및 제약을 따른다."""

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class User(AbstractUser):
    """사용자"""

    id = models.BigAutoField(primary_key=True)
    email = models.EmailField(max_length=254)
    EMPLOYEE_ACCOUNT_GROUP = "employee_account"

    def is_employee_account(self):
        return self.groups.filter(name=self.EMPLOYEE_ACCOUNT_GROUP).exists()

    class Meta:
        db_table = "users"


class Workplace(models.Model):
    """사업장"""

    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=100)
    industry = models.CharField(max_length=30)
    headcount = models.IntegerField()
    work_system = models.CharField(max_length=30)
    revision = models.IntegerField()

    class Meta:
        db_table = "workplace"
        constraints = [
            models.CheckConstraint(
                condition=Q(headcount__gte=0), name="ck_workplace_1"
            ),
            models.CheckConstraint(condition=Q(revision__gte=0), name="ck_workplace_2"),
        ]


class Membership(models.Model):
    """사업장 소속"""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey("User", on_delete=models.PROTECT, db_column="user_id")
    workplace = models.ForeignKey(
        "Workplace", on_delete=models.PROTECT, db_column="workplace_id"
    )
    role = models.CharField(max_length=20)
    is_active = models.BooleanField()

    class Meta:
        db_table = "membership"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "workplace"], name="uq_membership_1"
            ),
        ]


class Dataset(models.Model):
    """외부 데이터셋"""

    id = models.BigAutoField(primary_key=True)
    title = models.CharField(max_length=150)
    source_url = models.CharField(max_length=500)
    license = models.CharField(max_length=50)
    version = models.CharField(max_length=30)
    file_hash = models.CharField(max_length=64)

    class Meta:
        db_table = "dataset"


class SourceScenario(models.Model):
    """외부 원본 시나리오"""

    id = models.BigAutoField(primary_key=True)
    dataset = models.ForeignKey(
        "Dataset", on_delete=models.PROTECT, db_column="dataset_id"
    )
    source_key = models.CharField(max_length=80)
    country = models.CharField(max_length=30)
    original_data = models.JSONField(blank=True)
    record_count = models.IntegerField()

    class Meta:
        db_table = "source_scenario"
        constraints = [
            models.UniqueConstraint(
                fields=["dataset", "source_key"], name="uq_source_scenario_1"
            ),
        ]


class Employee(models.Model):
    """직원"""

    id = models.BigAutoField(primary_key=True)
    workplace = models.ForeignKey(
        "Workplace", on_delete=models.PROTECT, db_column="workplace_id"
    )
    membership = models.ForeignKey(
        "Membership",
        on_delete=models.PROTECT,
        db_column="membership_id",
        null=True,
        blank=True,
    )
    source_scenario = models.ForeignKey(
        "SourceScenario",
        on_delete=models.PROTECT,
        db_column="source_scenario_id",
        null=True,
        blank=True,
    )
    employee_code = models.CharField(max_length=30)
    name = models.CharField(max_length=50)
    skill_codes = models.JSONField(blank=True)
    is_active = models.BooleanField()

    class Meta:
        db_table = "employee"
        constraints = [
            models.UniqueConstraint(
                fields=["workplace", "employee_code"], name="uq_employee_1"
            ),
            models.UniqueConstraint(fields=["membership"], name="uq_employee_2"),
        ]


class EmploymentContract(models.Model):
    """근로계약"""

    id = models.BigAutoField(primary_key=True)
    employee = models.ForeignKey(
        "Employee", on_delete=models.PROTECT, db_column="employee_id"
    )
    weekly_minutes = models.IntegerField()
    employment_type = models.CharField(max_length=20)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "employment_contract"
        constraints = [
            models.CheckConstraint(
                condition=Q(weekly_minutes__gte=0), name="ck_employment_contract_1"
            ),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True)
                | Q(effective_to__gte=F("effective_from")),
                name="ck_employment_contract_2",
            ),
        ]


class LawVersion(models.Model):
    """법령 조문 버전"""

    id = models.BigAutoField(primary_key=True)
    external_law_id = models.CharField(max_length=50)
    law_name = models.CharField(max_length=100)
    article_number = models.CharField(max_length=30)
    content = models.TextField()
    effective_date = models.DateField()
    source_url = models.CharField(max_length=500)
    fetched_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "law_version"
        constraints = [
            models.UniqueConstraint(
                fields=["external_law_id", "article_number", "effective_date"],
                name="uq_law_version_1",
            ),
        ]


class CompanyPolicy(models.Model):
    """회사 규정 버전"""

    id = models.BigAutoField(primary_key=True)
    workplace = models.ForeignKey(
        "Workplace", on_delete=models.PROTECT, db_column="workplace_id"
    )
    title = models.CharField(max_length=100)
    version = models.IntegerField()
    content = models.TextField()
    effective_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "company_policy"
        constraints = [
            models.UniqueConstraint(
                fields=["workplace", "title", "version"], name="uq_company_policy_1"
            ),
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F("effective_date")),
                name="ck_company_policy_dates",
            ),
        ]


class ConstraintRule(models.Model):
    """실행 제약 조건"""

    id = models.BigAutoField(primary_key=True)
    workplace = models.ForeignKey(
        "Workplace", on_delete=models.PROTECT, db_column="workplace_id"
    )
    law_version = models.ForeignKey(
        "LawVersion",
        on_delete=models.PROTECT,
        db_column="law_version_id",
        null=True,
        blank=True,
    )
    company_policy = models.ForeignKey(
        "CompanyPolicy",
        on_delete=models.PROTECT,
        db_column="company_policy_id",
        null=True,
        blank=True,
    )
    approved_by = models.ForeignKey(
        "User",
        on_delete=models.PROTECT,
        db_column="approved_by_id",
        null=True,
        blank=True,
    )
    rule_type = models.CharField(max_length=50)
    parameters = models.JSONField(blank=True)
    priority = models.CharField(max_length=20)
    relaxable = models.BooleanField()
    status = models.CharField(max_length=20)

    class Meta:
        db_table = "constraint_rule"
        constraints = [
            models.CheckConstraint(
                condition=~Q(law_version__isnull=False, relaxable=True),
                name="ck_constraint_rule_1",
            ),
        ]


class LawRule(models.Model):
    """사업장별 법령 제약. 사업장과 규칙 종류마다 현재 값 하나를 관리한다.
    계산에 쓴 값은 근무표 버전의 input_snapshot에 남는다."""

    id = models.BigAutoField(primary_key=True)

    workplace = models.ForeignKey(
        "Workplace",
        on_delete=models.CASCADE,
        db_column="workplace_id",
        related_name="law_rules",
    )

    rule_type = models.CharField(max_length=50)
    parameters = models.JSONField()
    reference = models.CharField(max_length=200, blank=True)
    note = models.CharField(max_length=500, blank=True)
    updated_by = models.ForeignKey(
        "User", on_delete=models.PROTECT, db_column="updated_by_id", null=True, blank=True
    )
    updated_at = models.DateTimeField(default=timezone.now)
    evaluation = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "law_rule"
        constraints = [
            models.UniqueConstraint(
                fields=["workplace", "rule_type"],
                name="unique_workplace_law_rule",
            )
        ]


class Holiday(models.Model):
    """공휴일. workplace 가 비어 있으면 특일 정보 API로 받은 법정 공휴일(전 사업장 공통),
    값이 있으면 그 사업장 관리자가 추가한 휴일이다. 표시용이며 근무표 계산에는 쓰지 않는다."""

    id = models.BigAutoField(primary_key=True)
    workplace = models.ForeignKey(
        "Workplace", on_delete=models.CASCADE, db_column="workplace_id", null=True, blank=True
    )
    date = models.DateField()
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "holiday"
        constraints = [
            models.UniqueConstraint(
                fields=["date"], condition=Q(workplace__isnull=True), name="uq_holiday_national"
            ),
            models.UniqueConstraint(
                fields=["workplace", "date"], condition=Q(workplace__isnull=False), name="uq_holiday_workplace"
            ),
        ]


class ShiftType(models.Model):
    """교대 유형"""

    id = models.BigAutoField(primary_key=True)
    workplace = models.ForeignKey(
        "Workplace", on_delete=models.PROTECT, db_column="workplace_id"
    )
    code = models.CharField(max_length=20)
    start_time = models.TimeField()
    end_time = models.TimeField()
    break_minutes = models.IntegerField()
    break_start = models.TimeField(null=True, blank=True)
    cross_midnight = models.BooleanField()

    class Meta:
        db_table = "shift_type"
        constraints = [
            models.UniqueConstraint(
                fields=["workplace", "code"], name="uq_shift_type_1"
            ),
            models.CheckConstraint(
                condition=Q(break_minutes__gte=0), name="ck_shift_type_1"
            ),
        ]


class StaffingDemand(models.Model):
    """인력 수요"""

    id = models.BigAutoField(primary_key=True)
    workplace = models.ForeignKey(
        "Workplace", on_delete=models.PROTECT, db_column="workplace_id"
    )
    shift = models.ForeignKey(
        "ShiftType", on_delete=models.PROTECT, db_column="shift_id"
    )
    work_date = models.DateField()
    minimum_staff = models.IntegerField()
    target_staff = models.IntegerField()
    skill_requirements = models.JSONField(blank=True)

    class Meta:
        db_table = "staffing_demand"
        constraints = [
            models.UniqueConstraint(
                fields=["workplace", "shift", "work_date"], name="uq_staffing_demand_1"
            ),
            models.CheckConstraint(
                condition=Q(minimum_staff__gte=0), name="ck_staffing_demand_1"
            ),
            models.CheckConstraint(
                condition=Q(target_staff__gte=F("minimum_staff")),
                name="ck_staffing_demand_2",
            ),
        ]


class WorkPreference(models.Model):
    """날짜별 근무사항"""

    id = models.BigAutoField(primary_key=True)
    employee = models.ForeignKey(
        "Employee", on_delete=models.PROTECT, db_column="employee_id"
    )
    shift = models.ForeignKey(
        "ShiftType",
        on_delete=models.PROTECT,
        db_column="shift_id",
        null=True,
        blank=True,
    )
    work_date = models.DateField()
    request_type = models.CharField(max_length=30)
    weight = models.IntegerField()
    relaxable = models.BooleanField()

    class Meta:
        db_table = "work_preference"
        constraints = [
            models.CheckConstraint(
                condition=Q(weight__gte=0), name="ck_work_preference_1"
            ),
        ]


class AvailabilityPattern(models.Model):
    """직원 근무 가능 패턴: 적용 기간 동안 매주 해당 요일에 근무 가능한 시간대.
    종료가 시작 이하이면 다음 날까지 이어진다 (00:00~00:00 은 하루 전체).
    패턴이 없는 날은 근무 불가로 계산한다."""

    id = models.BigAutoField(primary_key=True)
    employee = models.ForeignKey(
        "Employee", on_delete=models.PROTECT, db_column="employee_id"
    )
    weekday = models.SmallIntegerField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "availability_pattern"
        constraints = [
            models.CheckConstraint(
                condition=Q(weekday__gte=0, weekday__lte=6),
                name="ck_availability_pattern_weekday",
            ),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True)
                | Q(effective_to__gte=F("effective_from")),
                name="ck_availability_pattern_period",
            ),
        ]


class LeaveGrant(models.Model):
    """연차 부여"""

    id = models.BigAutoField(primary_key=True)
    employee = models.ForeignKey(
        "Employee", on_delete=models.PROTECT, db_column="employee_id"
    )
    granted_minutes = models.IntegerField()
    granted_date = models.DateField()
    expiry_date = models.DateField()

    class Meta:
        db_table = "leave_grant"
        constraints = [
            models.CheckConstraint(
                condition=Q(granted_minutes__gte=0), name="ck_leave_grant_1"
            ),
            models.CheckConstraint(
                condition=Q(expiry_date__gte=F("granted_date")), name="ck_leave_grant_2"
            ),
        ]


class LeaveRequest(models.Model):
    """연차 신청"""

    id = models.BigAutoField(primary_key=True)
    employee = models.ForeignKey(
        "Employee", on_delete=models.PROTECT, db_column="employee_id"
    )
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    requested_minutes = models.IntegerField()
    leave_type = models.CharField(max_length=30)
    status = models.CharField(max_length=30)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "leave_request"
        constraints = [
            models.CheckConstraint(
                condition=Q(end_at__gt=F("start_at")), name="ck_leave_request_1"
            ),
            models.CheckConstraint(
                condition=Q(requested_minutes__gt=0), name="ck_leave_request_2"
            ),
        ]


class LeaveTransaction(models.Model):
    """연차 사용 기록"""

    id = models.BigAutoField(primary_key=True)
    grant = models.ForeignKey(
        "LeaveGrant", on_delete=models.PROTECT, db_column="grant_id"
    )
    request = models.ForeignKey(
        "LeaveRequest", on_delete=models.PROTECT, db_column="request_id"
    )
    amount_minutes = models.IntegerField()
    transaction_type = models.CharField(max_length=20)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "leave_transaction"


class LeaveReview(models.Model):
    """연차 검토"""

    id = models.BigAutoField(primary_key=True)
    request = models.ForeignKey(
        "LeaveRequest", on_delete=models.PROTECT, db_column="request_id"
    )
    reviewer = models.ForeignKey(
        "User", on_delete=models.PROTECT, db_column="reviewer_id", null=True, blank=True
    )
    stage = models.CharField(max_length=20)
    recommendation = models.CharField(max_length=40)
    reason = models.TextField()
    analysis_result = models.JSONField(blank=True)
    input_revision = models.IntegerField()

    class Meta:
        db_table = "leave_review"


class Schedule(models.Model):
    """근무표"""

    id = models.BigAutoField(primary_key=True)
    workplace = models.ForeignKey(
        "Workplace", on_delete=models.PROTECT, db_column="workplace_id"
    )
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=20)

    class Meta:
        db_table = "schedule"
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")), name="ck_schedule_1"
            ),
        ]


class ScheduleVersion(models.Model):
    """근무표 버전"""

    id = models.BigAutoField(primary_key=True)
    schedule = models.ForeignKey(
        "Schedule", on_delete=models.PROTECT, db_column="schedule_id"
    )
    parent_version = models.ForeignKey(
        "ScheduleVersion",
        on_delete=models.PROTECT,
        db_column="parent_version_id",
        null=True,
        blank=True,
    )
    version_number = models.IntegerField()
    status = models.CharField(max_length=20)
    solver_status = models.CharField(max_length=20)
    input_snapshot = models.JSONField(blank=True)
    metrics = models.JSONField(blank=True)
    applied_rule_snapshot = models.JSONField(blank=True)

    class Meta:
        db_table = "schedule_version"
        constraints = [
            models.UniqueConstraint(
                fields=["schedule", "version_number"], name="uq_schedule_version_1"
            ),
        ]


class ShiftAssignment(models.Model):
    """근무 배정"""

    id = models.BigAutoField(primary_key=True)
    version = models.ForeignKey(
        "ScheduleVersion", on_delete=models.PROTECT, db_column="version_id"
    )
    employee = models.ForeignKey(
        "Employee", on_delete=models.PROTECT, db_column="employee_id"
    )
    shift = models.ForeignKey(
        "ShiftType", on_delete=models.PROTECT, db_column="shift_id"
    )
    work_date = models.DateField()
    is_locked = models.BooleanField()

    class Meta:
        db_table = "shift_assignment"
        constraints = [
            models.UniqueConstraint(
                fields=["version", "employee", "work_date"],
                name="uq_shift_assignment_1",
            ),
        ]


class AdjustmentRequest(models.Model):
    """조율 요청"""

    id = models.BigAutoField(primary_key=True)
    base_version = models.ForeignKey(
        "ScheduleVersion", on_delete=models.PROTECT, db_column="base_version_id"
    )
    leave_request = models.ForeignKey(
        "LeaveRequest",
        on_delete=models.PROTECT,
        db_column="leave_request_id",
        null=True,
        blank=True,
    )
    created_by = models.ForeignKey(
        "User", on_delete=models.PROTECT, db_column="created_by_id"
    )
    event_type = models.CharField(max_length=30)
    event_parameters = models.JSONField(blank=True)
    user_request = models.TextField()
    status = models.CharField(max_length=20)

    class Meta:
        db_table = "adjustment_request"


class AdjustmentProposal(models.Model):
    """조율 대안"""

    id = models.BigAutoField(primary_key=True)
    request = models.ForeignKey(
        "AdjustmentRequest", on_delete=models.PROTECT, db_column="request_id"
    )
    option_number = models.IntegerField()
    changed_assignments = models.IntegerField()
    additional_minutes = models.IntegerField()
    solver_status = models.CharField(max_length=20)
    validation_result = models.JSONField(blank=True)
    metrics = models.JSONField(blank=True)
    explanation = models.TextField()
    status = models.CharField(max_length=20)

    class Meta:
        db_table = "adjustment_proposal"
        constraints = [
            models.UniqueConstraint(
                fields=["request", "option_number"], name="uq_adjustment_proposal_1"
            ),
        ]


class AssignmentChange(models.Model):
    """배정 변경"""

    id = models.BigAutoField(primary_key=True)
    proposal = models.ForeignKey(
        "AdjustmentProposal", on_delete=models.PROTECT, db_column="proposal_id"
    )
    employee = models.ForeignKey(
        "Employee", on_delete=models.PROTECT, db_column="employee_id"
    )
    old_shift = models.ForeignKey(
        "ShiftType",
        on_delete=models.PROTECT,
        db_column="old_shift_id",
        related_name="old_shift_changes",
        null=True,
        blank=True,
    )
    new_shift = models.ForeignKey(
        "ShiftType",
        on_delete=models.PROTECT,
        db_column="new_shift_id",
        related_name="new_shift_changes",
        null=True,
        blank=True,
    )
    work_date = models.DateField()

    class Meta:
        db_table = "assignment_change"
        constraints = [
            models.UniqueConstraint(
                fields=["proposal", "employee", "work_date"],
                name="uq_assignment_change_1",
            ),
            models.CheckConstraint(
                condition=Q(old_shift__isnull=False) | Q(new_shift__isnull=False),
                name="ck_assignment_change_1",
            ),
        ]


class EmployeeConsent(models.Model):
    """직원 동의"""

    id = models.BigAutoField(primary_key=True)
    proposal = models.ForeignKey(
        "AdjustmentProposal", on_delete=models.PROTECT, db_column="proposal_id"
    )
    employee = models.ForeignKey(
        "Employee", on_delete=models.PROTECT, db_column="employee_id"
    )
    status = models.CharField(max_length=20)
    responded_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        "User",
        on_delete=models.PROTECT,
        db_column="confirmed_by_id",
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "employee_consent"
        constraints = [
            models.UniqueConstraint(
                fields=["proposal", "employee"], name="uq_employee_consent_1"
            ),
        ]


class Post(models.Model):
    """게시글"""

    id = models.BigAutoField(primary_key=True)
    author = models.ForeignKey("User", on_delete=models.PROTECT, db_column="author_id")
    workplace = models.ForeignKey(
        "Workplace", on_delete=models.PROTECT, null=True, blank=True, db_column="workplace_id"
    )
    category = models.CharField(
        max_length=12, choices=[("discussion", "소통"), ("notice", "공지")],
        default="discussion",
    )
    title = models.CharField(max_length=150)
    content = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "post"


class Comment(models.Model):
    """댓글"""

    id = models.BigAutoField(primary_key=True)
    post = models.ForeignKey("Post", on_delete=models.CASCADE, db_column="post_id")
    author = models.ForeignKey("User", on_delete=models.PROTECT, db_column="author_id")
    content = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "comment"
