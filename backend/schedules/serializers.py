from rest_framework import serializers

from .models import Employee, ScheduleAssignment, Shift


class ScheduleAssignmentSerializer(serializers.ModelSerializer):
    emp_id = serializers.CharField(source="employee.emp_id")
    emp_name = serializers.CharField(source="employee.name")
    shift_code = serializers.CharField(source="shift.code")
    start_time = serializers.SerializerMethodField()
    end_time = serializers.SerializerMethodField()
    break_minutes = serializers.IntegerField(source="shift.break_minutes")
    worked_minutes = serializers.SerializerMethodField()

    class Meta:
        model = ScheduleAssignment
        fields = [
            "id", "date", "emp_id", "emp_name", "shift_code",
            "start_time", "end_time", "break_minutes", "worked_minutes", "is_confirmed",
        ]

    def get_start_time(self, obj):
        return minutes_to_hhmm(obj.shift.start_minute)

    def get_end_time(self, obj):
        return minutes_to_hhmm(obj.shift.end_minute)

    def get_worked_minutes(self, obj):
        return obj.shift.end_minute - obj.shift.start_minute - obj.shift.break_minutes


def minutes_to_hhmm(minutes):
    """정수 분을 'HH:MM' 으로. 1440 이상이면 다음날 표시(+1)."""
    day, rest = divmod(minutes, 24 * 60)
    text = f"{rest // 60:02d}:{rest % 60:02d}"
    return f"{text}(+1)" if day else text


class FeasibilityRequestSerializer(serializers.Serializer):
    REQUEST_TYPES = ["LEAVE", "SHIFT_ASSIGN"]

    emp_id = serializers.CharField()
    date = serializers.DateField()
    request_type = serializers.ChoiceField(choices=REQUEST_TYPES)
    target_shift = serializers.CharField(required=False, allow_null=True, allow_blank=True)

    def validate_emp_id(self, value):
        if not Employee.objects.filter(emp_id=value).exists():
            raise serializers.ValidationError(f"존재하지 않는 직원입니다: {value}")
        return value

    def validate(self, attrs):
        if attrs["request_type"] == "SHIFT_ASSIGN":
            code = attrs.get("target_shift")
            if not code:
                raise serializers.ValidationError({"target_shift": "SHIFT_ASSIGN 요청에는 target_shift 가 필요합니다."})
            if not Shift.objects.filter(code=code).exists():
                raise serializers.ValidationError({"target_shift": f"존재하지 않는 근무 코드입니다: {code}"})
        return attrs
