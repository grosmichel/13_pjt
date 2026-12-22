"""사업장별 입력. FK ID는 전역 검색 대신 현재 사업장 안에서 검증한다."""

from datetime import date

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError

from . import models as m
from .validators import HARD_RULE_FIELDS, shift_minutes


class ScopedSerializer(serializers.ModelSerializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise ValidationError("JSON 객체를 입력하세요.")
        unknown = set(data) - set(self._writable_names())
        if unknown:
            raise ValidationError({k: "수정할 수 없는 필드입니다." for k in unknown})
        return super().to_internal_value(data)

    def _writable_names(self):
        return (k for k, field in self.fields.items() if not field.read_only)

    def current(self, data, key):
        return data.get(key, getattr(self.instance, key, None))

    @property
    def workplace(self):
        return self.context["workplace"]

    def check_shift(self, shift_id):
        if shift_id is not None:
            get_object_or_404(m.ShiftType, workplace=self.workplace, pk=shift_id)


class MembershipSerializer(ScopedSerializer):
    user_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    role = serializers.ChoiceField(choices=("employee", "manager"))
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = m.Membership
        fields = ("id", "user_id", "role", "is_active")
        validators = []

    def validate(self, data):
        if self.instance and self.instance.user_id != self.current(data, "user_id"):
            raise ValidationError("소속의 사용자 변경은 불가능합니다.")
        if not self.instance or self.current(data, "is_active"):
            # 소속 생성·활성화와 계정 비활성화가 같은 사용자를 동시에 변경하지 않는다.
            user = get_object_or_404(
                m.User.objects.select_for_update(),
                pk=self.current(data, "user_id"),
                is_active=True,
            )
            if not self.instance and user.is_employee_account():
                raise ValidationError("직원 계정에는 이메일 초대를 보내세요.")
        if self.instance:
            losing_role = self.current(data, "role") != "manager" or not self.current(
                data, "is_active"
            )
            if (
                losing_role
                and self.instance.role == "manager"
                and not m.Membership.objects.filter(
                    workplace=self.workplace,
                    role="manager",
                    is_active=True,
                    user__is_active=True,
                )
                .exclude(pk=self.instance.pk)
                .exists()
            ):
                raise ValidationError("활성 관리자가 한 명 이상 필요합니다.")
        else:
            if m.Membership.objects.filter(
                workplace=self.workplace, user_id=data["user_id"]
            ).exists():
                raise ValidationError("이미 등록된 소속입니다.")
        return data


class EmployeeSerializer(ScopedSerializer):
    membership_id = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, required=False, allow_null=True
    )
    skill_codes = serializers.ListField(
        child=serializers.CharField(max_length=100), default=list
    )
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = m.Employee
        fields = (
            "id",
            "employee_code",
            "name",
            "skill_codes",
            "membership_id",
            "is_active",
        )
        validators = []

    def validate(self, data):
        membership_id = self.current(data, "membership_id")
        if (
            self.instance
            and self.instance.membership_id
            and self.instance.membership_id != membership_id
        ):
            raise ValidationError("개인 이력 보호를 위해 계정을 재연결할 수 없습니다.")
        others = m.Employee.objects.filter(workplace=self.workplace).exclude(
            pk=getattr(self.instance, "pk", None)
        )
        if membership_id:
            get_object_or_404(m.Membership, pk=membership_id, workplace=self.workplace)
            if others.filter(membership_id=membership_id).exists():
                raise ValidationError("이미 다른 직원과 연결된 소속입니다.")
        if others.filter(employee_code=self.current(data, "employee_code")).exists():
            raise ValidationError("중복된 사번입니다.")
        if "skill_codes" in data and len(set(data["skill_codes"])) != len(
            data["skill_codes"]
        ):
            raise ValidationError("자격을 중복 입력할 수 없습니다.")
        return data


class ContractSerializer(ScopedSerializer):
    weekly_minutes = serializers.IntegerField(min_value=0, max_value=7 * 1440)

    class Meta:
        model = m.EmploymentContract
        fields = (
            "id",
            "employee_id",
            "weekly_minutes",
            "employment_type",
            "effective_from",
            "effective_to",
        )
        read_only_fields = ("employee_id",)

    def validate(self, data):
        start = self.current(data, "effective_from")
        end = self.current(data, "effective_to")
        if self.instance and any(
            getattr(self.instance, k) != v
            for k, v in data.items()
            if k != "effective_to"
        ):
            raise ValidationError(
                "기존 계약은 종료일만 변경할 수 있습니다. 변경 계약을 추가하세요."
            )
        if end and end < start:
            raise ValidationError("종료일은 시작일 이후여야 합니다.")
        contracts = m.EmploymentContract.objects.filter(
            employee=self.context["employee"]
        ).exclude(pk=getattr(self.instance, "pk", None))
        if end:
            contracts = contracts.filter(effective_from__lte=end)
        if contracts.filter(Q(effective_to=None) | Q(effective_to__gte=start)).exists():
            raise ValidationError("기존 계약 기간과 겹칩니다.")
        return data


def in_shift_group(shift):
    # JSON에 들어 있는 교대 ID도 FK와 동일하게 보존한다.
    rules = m.ConstraintRule.objects.filter(
        workplace_id=shift.workplace_id, rule_type="BREAK_COVERAGE"
    ).values_list("parameters", flat=True)
    return any(str(shift.pk) in params.get("shift_families", {}) for params in rules)


class ShiftSerializer(ScopedSerializer):
    working_minutes = serializers.SerializerMethodField()
    break_minutes = serializers.IntegerField(min_value=0, max_value=1439)

    class Meta:
        model = m.ShiftType
        fields = (
            "id",
            "code",
            "start_time",
            "end_time",
            "break_minutes",
            "break_start",
            "cross_midnight",
            "working_minutes",
        )
        validators = []

    def get_working_minutes(self, obj):
        return shift_minutes(obj)

    def validate(self, data):
        values = {k: self.current(data, k) for k in self._writable_names()}
        try:
            shift_minutes(values)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if self.instance and (
            in_shift_group(self.instance)
            or any(
                model.objects.filter(**{field: self.instance}).exists()
                for model, field in (
                    (m.StaffingDemand, "shift"),
                    (m.WorkPreference, "shift"),
                    (m.ShiftAssignment, "shift"),
                    (m.AssignmentChange, "old_shift"),
                    (m.AssignmentChange, "new_shift"),
                )
            )
        ):
            raise ValidationError("이미 사용 중인 교대입니다. 새 코드로 추가하세요.")
        if (
            m.ShiftType.objects.filter(workplace=self.workplace, code=values["code"])
            .exclude(pk=getattr(self.instance, "pk", None))
            .exists()
        ):
            raise ValidationError("중복된 교대 코드입니다.")
        return data


class DemandSerializer(ScopedSerializer):
    shift_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    minimum_staff = serializers.IntegerField(min_value=0, max_value=2147483647)
    target_staff = serializers.IntegerField(min_value=0, max_value=2147483647)
    skill_requirements = serializers.DictField(
        child=serializers.IntegerField(min_value=0, max_value=2147483647), default=dict
    )

    class Meta:
        model = m.StaffingDemand
        fields = (
            "id",
            "shift_id",
            "work_date",
            "minimum_staff",
            "target_staff",
            "skill_requirements",
        )
        validators = []

    def validate(self, data):
        shift_id = self.current(data, "shift_id")
        self.check_shift(shift_id)
        if self.current(data, "minimum_staff") > self.current(data, "target_staff"):
            raise ValidationError("목표 인원은 최소 인원 이상이어야 합니다.")
        if any(
            not k.strip() or k != k.strip()
            for k in self.current(data, "skill_requirements")
        ):
            raise ValidationError("자격 코드를 확인하세요.")
        if (
            m.StaffingDemand.objects.filter(
                workplace=self.workplace,
                shift_id=shift_id,
                work_date=self.current(data, "work_date"),
            )
            .exclude(pk=getattr(self.instance, "pk", None))
            .exists()
        ):
            raise ValidationError("해당 날짜의 교대 수요가 이미 존재합니다.")
        return data


class AvailabilitySerializer(ScopedSerializer):
    employee_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    effective_to = serializers.DateField(allow_null=True, required=False)

    class Meta:
        model = m.AvailabilityPattern
        fields = ("id", "employee_id", "weekday", "start_time", "end_time", "effective_from", "effective_to")

    def validate(self, data):
        membership = self.context["member"]
        if membership.role != "manager" and "employee_id" in data:
            raise PermissionDenied("직원은 본인의 근무 가능 시간만 변경할 수 있습니다.")
        employees = m.Employee.objects.filter(workplace=self.workplace, is_active=True)
        employee_id = self.current(data, "employee_id")
        if employee_id is None:
            employee_id = get_object_or_404(employees, membership=membership).pk
        else:
            get_object_or_404(employees, pk=employee_id)
        if self.instance and employee_id != self.instance.employee_id:
            raise ValidationError("등록된 직원은 변경할 수 없습니다.")
        data["employee_id"] = employee_id
        start, end = self.current(data, "start_time"), self.current(data, "end_time")
        if any(value.second or value.microsecond for value in (start, end)):
            raise ValidationError("시각은 분 단위로 입력하세요.")
        effective_from = self.current(data, "effective_from")
        effective_to = self.current(data, "effective_to")
        if effective_to and effective_to < effective_from:
            raise ValidationError("종료일은 시작일보다 빠를 수 없습니다.")
        patterns = m.AvailabilityPattern.objects.filter(
            employee_id=employee_id,
            weekday=self.current(data, "weekday"),
            effective_from__lte=effective_to or date.max,
        ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=effective_from))
        if self.instance:
            patterns = patterns.exclude(pk=self.instance.pk)
        start_minute, end_minute = self.pattern_span(start, end)
        for pattern in patterns:
            other_start, other_end = self.pattern_span(pattern.start_time, pattern.end_time)
            if start_minute < other_end and other_start < end_minute:
                raise ValidationError("같은 요일과 적용 기간에 겹치는 가능 시간이 있습니다.")
        return data

    @staticmethod
    def pattern_span(start, end):
        first = start.hour * 60 + start.minute
        last = end.hour * 60 + end.minute
        return first, last if last > first else last + 1440


class PreferenceSerializer(ScopedSerializer):
    employee_id = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, required=False
    )
    shift_id = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, allow_null=True, required=False
    )
    request_type = serializers.ChoiceField(
        choices=(
            "prefer_shift",
            "avoid_shift",
            "unavailable_shift",
            "prefer_off",
            "unavailable_day",
        )
    )
    weight = serializers.IntegerField(min_value=0, max_value=2147483647)

    class Meta:
        model = m.WorkPreference
        fields = (
            "id",
            "employee_id",
            "shift_id",
            "work_date",
            "request_type",
            "weight",
            "relaxable",
        )

    def validate(self, data):
        member = self.context["member"]
        if member.role != "manager" and "employee_id" in data:
            raise PermissionDenied(
                "직원은 본인 요청만 작성합니다. 직원 번호를 생략하세요."
            )
        if (
            self.instance
            and self.current(data, "employee_id") != self.instance.employee_id
        ):
            raise ValidationError("요청자를 변경할 수 없습니다.")
        employee_id = self.current(data, "employee_id")
        employees = m.Employee.objects.filter(workplace=self.workplace, is_active=True)
        if employee_id is None:
            data["employee_id"] = get_object_or_404(employees, membership=member).pk
        else:
            get_object_or_404(employees, pk=employee_id)
        kind = self.current(data, "request_type")
        shift_id = self.current(data, "shift_id")
        if kind.endswith("_shift") != (shift_id is not None):
            raise ValidationError(
                "교대 선호·회피·불가는 교대가 필요하며 종일 요청에는 교대를 지정할 수 없습니다."
            )
        self.check_shift(shift_id)
        if kind.startswith("unavailable") and self.current(data, "relaxable"):
            raise ValidationError("근무 불가 조건은 완화할 수 없습니다.")
        return data


class PolicySerializer(ScopedSerializer):
    class Meta:
        model = m.CompanyPolicy
        fields = ("id", "title", "version", "content", "effective_date", "end_date")
        read_only_fields = ("version", "end_date")
        validators = []

    def validate(self, data):
        if self.instance and self.current(data, "title") != self.instance.title:
            raise ValidationError("버전의 제목은 유지됩니다. 제목을 바꾸려면 새 규정을 등록하세요.")
        return data


class RuleSerializer(ScopedSerializer):
    law_version_id = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, allow_null=True, required=False
    )
    company_policy_id = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, allow_null=True, required=False
    )
    priority = serializers.ChoiceField(choices=("hard", "soft"))
    parameters = serializers.DictField()

    class Meta:
        model = m.ConstraintRule
        fields = (
            "id",
            "rule_type",
            "parameters",
            "priority",
            "relaxable",
            "law_version_id",
            "company_policy_id",
            "status",
            "approved_by_id",
        )
        read_only_fields = ("status", "approved_by_id")

    def validate(self, data):
        policy_id = self.current(data, "company_policy_id")
        law_id = self.current(data, "law_version_id")
        if policy_id:
            get_object_or_404(
                m.CompanyPolicy, pk=policy_id, workplace=self.workplace
            )
        if law_id:
            get_object_or_404(m.LawVersion, pk=law_id)
        kind = self.current(data, "rule_type").upper()
        priority = self.current(data, "priority")
        data["rule_type"] = kind
        if priority == "hard" and kind not in HARD_RULE_FIELDS:
            raise ValidationError("독립 검증기에서 지원하지 않는 필수 규칙입니다.")
        if priority == "hard" and self.current(data, "relaxable"):
            raise ValidationError("필수 규칙은 완화할 수 없습니다.")
        if priority == "soft" and (
            law_id or kind not in ("PREFERENCE", "FAIRNESS")
        ):
            raise ValidationError(
                "법령 또는 필수 규칙을 선택 조건으로 등록할 수 없습니다."
            )
        self.check_parameters(kind, self.current(data, "parameters"))
        return data

    def check_parameters(self, kind, args):
        if set(args) - HARD_RULE_FIELDS.get(kind, set()):
            raise ValidationError("지원하지 않는 규칙 매개변수가 있습니다.")
        if (
            args.get("week_start", "MON") != "MON"
            or type(args.get("max", 1)) is not int
            or args.get("max", 1) != 1
            or args.get("waiver_supported", False) is not False
        ):
            raise ValidationError(
                "주 시작 요일, 일일 교대 횟수 또는 휴게 예외 설정을 확인하세요."
            )
        numeric = {
            "DAILY_MAX": ("minutes",),
            "WEEKLY_MAX": ("minutes",),
            "MIN_REST": ("minutes",),
            "MAX_CONSECUTIVE_DAYS": ("days",),
            "WEEKLY_REST": ("min_days_off",),
            "BREAK_COVERAGE": ("minimum_present_by_family",),
            "BREAK_MIN": ("at_240_minutes", "at_480_minutes"),
        }
        for key in numeric.get(kind, ()):
            value = args.get(key)
            if type(value) is not int or value < 0 or (key == "days" and not value):
                raise ValidationError(
                    {"parameters": f"{key}의 정수 범위를 확인하세요."}
                )
        if kind == "BREAK_COVERAGE":
            groups = args.get("shift_families", {})
            ids = {
                str(i)
                for i in m.ShiftType.objects.filter(
                    workplace=self.workplace
                ).values_list("pk", flat=True)
            }
            if not isinstance(groups, dict) or any(
                k not in ids or not isinstance(v, str) or not v.strip()
                for k, v in groups.items()
            ):
                raise ValidationError("교대 ID와 근무군 이름의 매핑을 확인하세요.")
        if kind == "WEEKLY_REST":
            days = args.get("paid_rest_weekday_by_employee", {})
            ids = {
                str(i)
                for i in m.Employee.objects.filter(
                    workplace=self.workplace
                ).values_list("pk", flat=True)
            }
            if (
                args["min_days_off"] > 7
                or not isinstance(days, dict)
                or any(
                    k not in ids or type(v) is not int or not 0 <= v <= 6
                    for k, v in days.items()
                )
            ):
                raise ValidationError("직원 ID와 휴무 요일을 확인하세요.")


class StaffRuleSerializer(RuleSerializer):
    def to_representation(self, instance):
        result = super().to_representation(instance)
        # 타 직원 개인별 유급휴무 요일 및 승인자 계정 ID는 직원에게 공개하지 않는다.
        result.pop("approved_by_id", None)
        result["parameters"] = {
            k: v
            for k, v in result["parameters"].items()
            if k != "paid_rest_weekday_by_employee"
        }
        return result


class ScheduleSerializer(ScopedSerializer):
    class Meta:
        model = m.Schedule
        fields = ("id", "start_date", "end_date", "status")
        read_only_fields = ("status",)

    def validate(self, data):
        # 이력 검증에서 양쪽 7일을 조회하므로 지원 날짜 경계를 확인한다.
        if data["start_date"] < date(1000, 1, 8) or data["end_date"] > date(
            9999, 12, 24
        ):
            raise ValidationError("이력 조회가 가능한 날짜를 입력하세요.")
        if data["start_date"] > data["end_date"]:
            raise ValidationError("근무표 기간을 확인하세요.")
        if m.Schedule.objects.filter(
            workplace=self.workplace,
            start_date__lte=data["end_date"],
            end_date__gte=data["start_date"],
        ).exclude(status="archived").exists():
            raise ValidationError(
                "기간이 겹칩니다. 기존 근무표에서 새 버전을 생성하세요."
            )
        return data
