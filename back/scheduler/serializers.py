"""입력 검증(요청 Serializer)과 출력 직렬화(ModelSerializer).

엔진 입력(instance)의 형식·값 검증은 engine.model.validate_instance를 그대로 재사용한다.
"""
from datetime import date

from rest_framework import serializers

from engine import Instance
from engine.model import MODES, validate_instance

from .models import AdjustmentProposal, AdjustmentRequest, LeaveReview, ScheduleVersion


# =====================================================================
# 공통 필드
# =====================================================================
class InstanceField(serializers.JSONField):
    """JSON 객체 → engine.Instance.

    strict=True면 validate_instance 오류가 있을 때 ValidationError.
    strict=False면 파싱만 하고 값 검증 결과는 호출 측에서 다룬다 (/validate/ 용).
    """

    def __init__(self, *, strict=True, **kwargs):
        self.strict = strict
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        data = super().to_internal_value(data)
        if not isinstance(data, dict):
            raise serializers.ValidationError("JSON 객체여야 합니다.")
        try:
            inst = Instance.from_dict(data)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise serializers.ValidationError(f"입력 형식 오류: {exc!r}")
        if self.strict and (errs := validate_instance(inst)):
            raise serializers.ValidationError(errs)
        return inst


class EmployeeDateSerializer(serializers.Serializer):
    employee = serializers.CharField()
    date = serializers.DateField()

    def to_internal_value(self, data):
        v = super().to_internal_value(data)
        return v["employee"], v["date"].isoformat()     # 엔진 키 형식 (employee, 'YYYY-MM-DD')


# =====================================================================
# 요청 Serializer
# =====================================================================
class SampleQuerySerializer(serializers.Serializer):
    seed = serializers.IntegerField(default=1)
    n_emp = serializers.IntegerField(default=5, min_value=1, max_value=50)
    n_days = serializers.IntegerField(default=7, min_value=1, max_value=31)
    n_shifts = serializers.IntegerField(default=2, min_value=1, max_value=3)
    start = serializers.DateField(default=date(2026, 12, 14))


class InstanceRequestSerializer(serializers.Serializer):
    instance = InstanceField()


class ValidateRequestSerializer(serializers.Serializer):
    instance = InstanceField(strict=False)


class DiagnoseRequestSerializer(InstanceRequestSerializer):
    time_limit_ms = serializers.IntegerField(default=5000, min_value=100, max_value=60_000)


class CompareRequestSerializer(InstanceRequestSerializer):
    mode = serializers.ChoiceField(choices=MODES, default="GENERATE")


class GenerateRequestSerializer(InstanceRequestSerializer):
    title = serializers.CharField(required=False, allow_blank=True, max_length=100)
    mode = serializers.ChoiceField(choices=MODES, default="GENERATE")
    solver = serializers.ChoiceField(choices=["cpsat", "greedy", "exhaustive"], default="cpsat")
    alternatives = serializers.IntegerField(default=0, min_value=0, max_value=2)

    def validate(self, attrs):
        if attrs["alternatives"] and attrs["solver"] != "cpsat":
            raise serializers.ValidationError({"alternatives": ["대안 탐색은 cpsat 솔버에서만 지원합니다."]})
        return attrs


class ConfirmRequestSerializer(serializers.Serializer):
    """담당자 검토 항목. 생략하면 스냅샷의 기존 값 유지."""
    weekly_holiday_confirmed = serializers.BooleanField(required=False)
    contract_minimum_verified = serializers.BooleanField(required=False)


class RepairRequestSerializer(serializers.Serializer):
    absences = EmployeeDateSerializer(many=True, allow_empty=False)
    mode = serializers.ChoiceField(choices=["REPAIR", "LEAVE_CHECK"], default="REPAIR")
    alternatives = serializers.IntegerField(default=2, min_value=0, max_value=2)
    today = serializers.DateField(required=False)
    reason = serializers.CharField(default="결근 재배정", max_length=200)


class LeaveReviewRequestSerializer(serializers.Serializer):
    requests = EmployeeDateSerializer(many=True, allow_empty=False)


class RobustnessRequestSerializer(serializers.Serializer):
    p = serializers.FloatField(default=0.05, min_value=0, max_value=1)
    time_limit_ms = serializers.IntegerField(default=2000, min_value=100, max_value=10_000)


class AdoptRequestSerializer(serializers.Serializer):
    title = serializers.CharField(required=False, allow_blank=True, max_length=100)


# =====================================================================
# 출력 Serializer
# =====================================================================
class AdjustmentProposalSerializer(serializers.ModelSerializer):
    adopted_version = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = AdjustmentProposal
        fields = ["id", "rank", "base_revision", "metrics", "input_snapshot", "adopted_version"]
        read_only_fields = fields


class AdjustmentRequestSerializer(serializers.ModelSerializer):
    proposals = AdjustmentProposalSerializer(many=True, read_only=True)

    class Meta:
        model = AdjustmentRequest
        fields = ["id", "schedule_version", "reason", "event_parameters", "created_at", "proposals"]
        read_only_fields = fields


class LeaveReviewSerializer(serializers.ModelSerializer):
    """PATCH로는 decision만 변경 가능."""

    class Meta:
        model = LeaveReview
        fields = ["id", "schedule_version", "requests", "analysis_result", "decision", "created_at"]
        read_only_fields = ["id", "schedule_version", "requests", "analysis_result", "created_at"]


class LeaveReviewBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeaveReview
        fields = ["id", "requests", "decision", "created_at"]
        read_only_fields = fields


class ScheduleVersionListSerializer(serializers.ModelSerializer):
    # 공통 결과 JSON(metrics)에서 꺼내는 요약 필드
    validation_passed = serializers.SerializerMethodField()
    confirmable = serializers.SerializerMethodField()
    objective_values = serializers.SerializerMethodField()

    class Meta:
        model = ScheduleVersion
        fields = ["id", "title", "parent", "mode", "solver", "status", "input_revision",
                  "confirmed", "confirmed_at", "created_at",
                  "validation_passed", "confirmable", "objective_values"]
        read_only_fields = fields

    def get_validation_passed(self, obj):
        return obj.metrics.get("validation_passed")

    def get_confirmable(self, obj):
        return obj.metrics.get("confirmable")

    def get_objective_values(self, obj):
        return obj.metrics.get("objective_values")


class ScheduleVersionDetailSerializer(ScheduleVersionListSerializer):
    adjustment_requests = AdjustmentRequestSerializer(many=True, read_only=True)
    leave_reviews = LeaveReviewBriefSerializer(many=True, read_only=True)

    class Meta(ScheduleVersionListSerializer.Meta):
        fields = ScheduleVersionListSerializer.Meta.fields + [
            "input_snapshot", "metrics", "adjustment_requests", "leave_reviews"]
        read_only_fields = fields
