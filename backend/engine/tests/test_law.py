"""법령 파라미터 변환 테스트. 실행: python -m pytest engine -q"""
from engine.api.schemas import Rules
from engine.rules.law import law_to_rules

LAW = {
    "daily_work_limit": 480,
    "weekly_work_limit": 2400,
    "weekly_overtime_limit": 720,
    "overtime_agreement_required": True,
    "break_rules": [{"work_minutes": 240, "break_minutes": 30}, {"work_minutes": 480, "break_minutes": 60}],
    "weekly_rest_min_days": 1,
    "weekly_rest_eligibility": {"min_weekly_minutes": 900, "reference_weeks": 4, "attendance_required": True},
    "night_work_period": {"start": "22:00", "end": "06:00"},
}


def test_law_maps_to_rules_without_overtime():
    assert law_to_rules(LAW) == {
        "max_daily_minutes": 480,
        "max_weekly_minutes": 2400,  # 연장 720분은 더하지 않는다
        "weekly_rest_min_days": 1,
        "break_tiers": [{"work_minutes": 240, "break_minutes": 30}, {"work_minutes": 480, "break_minutes": 60}],
    }


def test_result_is_valid_rules_and_merges_with_policy():
    rules = Rules(**law_to_rules(LAW), min_rest_minutes=660, approved=True)
    assert rules.max_weekly_minutes == 2400 and rules.min_rest_minutes == 660


def test_missing_fields_are_omitted():
    assert law_to_rules({"weekly_work_limit": 2400}) == {"max_weekly_minutes": 2400}
    assert law_to_rules({}) == {}
