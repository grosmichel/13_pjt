"""솔버 없이도 검증할 수 있는 합성 경계 사례."""

import copy
import json
import os
from zipfile import ZipFile

import pytest

from .validators import shift_minutes, validate_schedule, work_intervals

MON = "2027-01-04"
SUN = "2027-01-03"
TUE = "2027-01-05"
SHIFT = dict(
    id=1,
    workplace_id=1,
    start_time="06:00",
    end_time="14:00",
    break_start="08:00",
    break_minutes=60,
    cross_midnight=False,
)
NIGHT = dict(
    SHIFT,
    start_time="22:00",
    end_time="06:00",
    break_start="02:00",
    cross_midnight=True,
)
ASSIGN = dict(employee_id=1, work_date=MON, shift_id=1)
DEMAND = dict(
    work_date=MON, shift_id=1, minimum_staff=1, target_staff=2, skill_requirements={}
)


def rule(kind, **params):
    return dict(rule_type=kind, parameters=params, priority="hard", status="approved")


@pytest.fixture
def data():
    return dict(
        workplace_id=1,
        demo_only=True,
        start_date=MON,
        end_date=MON,
        employees=[dict(id=1, workplace_id=1, is_active=True, skill_codes=["general"])],
        contracts=[
            dict(employee_id=1, effective_from="2026-01-01", weekly_minutes=2400)
        ],
        shifts=[SHIFT.copy()],
        demands=[DEMAND.copy()],
        verified_rules=[],
    )


def errors(payload, assignments=None):
    result = validate_schedule(
        payload, [ASSIGN] if assignments is None else assignments
    )
    assert not result["passed"], result
    return {v["code"] for v in result["violations"]}


def test_schedule_is_pure_and_distinguishes_target(data):
    original = copy.deepcopy(data)
    result = validate_schedule(data, [ASSIGN])
    assert result["passed"] and result["metrics"]["D"] == 1
    assert result["metrics"]["coverage_percent"] == 50
    assert result["metrics"]["working_minutes"] == {"1": 420}
    assert data == original
    json.dumps(result)
    data["demands"][0]["minimum_staff"] = 2
    assert "MIN_STAFF" in errors(data)


@pytest.mark.parametrize(
    "invalid",
    [
        {"start_time": "14:00"},
        {"break_start": "04:00"},
        {"break_start": "13:00"},
        {"break_start": None},
        {"break_minutes": -1},
        {"start_time": "06:00:30"},
        {"cross_midnight": True},
        {"break_minutes": False},
        {"end_time": "24:00"},
    ],
)
def test_bad_shifts(invalid):
    with pytest.raises(ValueError):
        shift_minutes(dict(SHIFT, **invalid))


def test_midnight_and_week_split(data):
    assert shift_minutes(SHIFT) == 420
    intervals = work_intervals(NIGHT, SUN)
    assert intervals[1][0].isoformat() == MON + "T03:00:00+09:00"
    data.update(
        shifts=[NIGHT],
        start_date=SUN,
        end_date=SUN,
        demands=[dict(DEMAND, work_date=SUN)],
        verified_rules=[rule("WEEKLY_MAX", minutes=300)],
    )
    result = validate_schedule(data, [dict(ASSIGN, work_date=SUN)])
    assert result["passed"]
    assert result["metrics"]["daily_minutes"] == {"1": {SUN: 120, MON: 300}}


@pytest.mark.parametrize(
    ("patch", "code"),
    [
        ({"employee_id": 2}, "INVALID_EMPLOYEE"),
        ({"shift_id": 2}, "INVALID_SHIFT"),
        ({"workplace_id": 2}, "WORKPLACE_MISMATCH"),
        ({"work_date": SUN}, "OUT_OF_RANGE"),
        ({"employee_id": True}, "INVALID_STRUCTURE"),
        ({"work_date": "20270104"}, "INVALID_STRUCTURE"),
    ],
)
def test_bad_assignment(data, patch, code):
    assert code in errors(data, [dict(ASSIGN, **patch)])


def test_duplicate_and_shift_skill(data):
    data["shifts"].append(dict(SHIFT, id=2))
    assert "ONE_SHIFT_PER_DAY" in errors(data, [ASSIGN, dict(ASSIGN, shift_id=2)])
    data["demands"][0]["skill_requirements"] = {"qualified": 1}
    assert "SKILL_REQUIREMENT" in errors(data)
    data["demands"][0]["skill_requirements"]["general"] = 1
    data["employees"][0]["skill_codes"].append("qualified")
    assert "SKILL_POLICY_REQUIRED" in errors(data)
    data["skill_counting"] = "allow_overlap"
    assert validate_schedule(data, [ASSIGN])["passed"]


def test_contract_and_boundary(data):
    data["contracts"][0]["effective_to"] = MON
    data["shifts"] = [NIGHT]
    assert "NO_CONTRACT" in errors(data)
    data["contracts"][0].update(effective_to=TUE, weekly_minutes=419)
    assert "CONTRACT_WEEKLY_MAX" in errors(data)
    data["contracts"].append(dict(data["contracts"][0], effective_from=TUE))
    assert "INVALID_CONTRACT" in errors(data)


def test_week_exceeds_cap_with_prior_hours(data):
    data.update(
        start_date="2027-01-09",
        end_date="2027-01-09",
        demands=[dict(DEMAND, work_date="2027-01-09")],
        shifts=[dict(SHIFT, end_time="15:00")],
        historical_assignments=[
            dict(ASSIGN, work_date=f"2027-01-0{d}") for d in range(4, 9)
        ],
        verified_rules=[
            rule("WEEKLY_MAX", minutes=2400),
            rule("DAILY_MAX", minutes=470),
            rule("WEEKLY_REST", min_days_off=2),
            rule("MAX_CONSECUTIVE_DAYS", days=5),
        ],
    )
    assert {
        "WEEKLY_MAX",
        "CONTRACT_WEEKLY_MAX",
        "DAILY_MAX",
        "WEEKLY_REST",
        "MAX_CONSECUTIVE_DAYS",
    } <= errors(data, [dict(ASSIGN, work_date="2027-01-09")])


def test_history_and_rest(data):
    data["historical_assignments"] = [dict(ASSIGN, work_date=SUN, shift_id=2)]
    data["shifts"].append(
        dict(SHIFT, id=2, start_time="13:00", end_time="21:00", break_start="16:00")
    )
    assert validate_schedule(data, [ASSIGN])["passed"]
    data["verified_rules"] = [rule("MIN_REST", minutes=660)]
    assert "MIN_REST" in errors(data)
    data["shifts"][1] = dict(NIGHT, id=2, end_time="07:00")
    assert "OVERLAP" in errors(data)
    data["historical_assignments"] = [ASSIGN]
    assert "HISTORY_OVERLAP" in errors(data)
    data["historical_work_minutes"] = [420]
    assert "HISTORY_INTERVALS_REQUIRED" in errors(data)


def test_leave_exclusive_end_and_timezone(data):
    data["approved_leave"] = [
        dict(employee_id=1, start_at=SUN + "T20:00:00Z", end_at=SUN + "T21:00:00Z")
    ]
    assert validate_schedule(data, [ASSIGN])["passed"]
    data["approved_leave"][0]["end_at"] = MON + "T06:01:00+09:00"
    assert "APPROVED_LEAVE" in errors(data)


def test_unavailable_next_day_and_fixed_off(data):
    data.update(
        shifts=[NIGHT],
        unavailable=[
            dict(ASSIGN, request_type="unavailable_day", work_date=TUE, shift_id=None)
        ],
        fixed_assignments=[dict(ASSIGN, shift_id=None)],
        accepted_changes=[dict(ASSIGN, shift_id=None)],
    )
    assert {"UNAVAILABLE", "FIXED_ASSIGNMENT", "CONSENT_MISMATCH"} <= errors(data)


def test_preference_vs_mandatory(data):
    data["preferences"] = [
        dict(ASSIGN, request_type="avoid_shift", weight=3, relaxable=True)
    ]
    result = validate_schedule(data, [ASSIGN])
    assert result["passed"] and result["metrics"]["P"] == 3
    data["preferences"][0]["relaxable"] = False
    assert "FIXED_PREFERENCE" in errors(data)


def test_break_minimum_coverage_and_weekday(data):
    data["verified_rules"] = [rule("BREAK_COVERAGE", minimum_present_by_family=1)]
    assert "SHIFT_FAMILY_REQUIRED" in errors(data)
    data["shift_families"] = {"1": "morning"}
    assert "BREAK_COVERAGE" in errors(data)
    data["shifts"] = [dict(SHIFT, break_minutes=0, break_start=None)]
    assert validate_schedule(data, [ASSIGN])["passed"]
    data["verified_rules"] += [
        rule("BREAK_MIN", at_240_minutes=30, at_480_minutes=60),
        rule("WEEKLY_REST", min_days_off=2, paid_rest_weekday_by_employee={"1": 0}),
    ]
    assert {"BREAK_MIN", "PAID_REST"} <= errors(data)


def test_laws_and_unknown_rules(data):
    data.update(
        demo_only=False,
        law_versions=[dict(id=1, effective_date=TUE)],
        verified_rules=[
            dict(
                rule("DAILY_MAX", minutes=480, demo_only=True),
                law_version_id=1,
                status="demo_only",
            ),
            rule("UNKNOWN_RULE"),
            rule("MIN_REST", minutes=1, extra=True),
        ],
    )
    assert {
        "UNSUPPORTED_HARD_RULE",
        "DEMO_RULE",
        "UNAPPROVED_RULE",
        "HISTORY_INCOMPLETE",
        "LAW_REVIEW_REQUIRED",
    } <= errors(data)


def test_approved_policy_effective_date(data):
    data.update(
        company_policies=[dict(id=1, effective_date=TUE)],
        verified_rules=[dict(rule("DAILY_MAX", minutes=480), company_policy_id=1)],
    )
    assert "POLICY_REVIEW_REQUIRED" in errors(data)


@pytest.mark.skipif(
    not os.getenv("V4_ZIP"), reason="원본 v4 ZIP 경로를 V4_ZIP에 지정하세요."
)
def test_v4_synthetic_baselines():
    # 원본 비공개 자료를 테스트 파일에 복제하지 않고 각 사업장별로 관계를 재구성한다.
    with ZipFile(os.environ["V4_ZIP"]) as archive:

        def read(name):
            return json.loads(archive.read("roster_prepared_v4/" + name + ".json"))

        families = {
            key: item["family"]
            for key, item in read("synthetic/shift_metadata").items()
        }
        schedules = read("db/schedule")
        assert len(schedules) == 5
        total = 0
        for schedule in schedules:

            def scoped(name):
                return [
                    row
                    for row in read("db/" + name)
                    if row["workplace_id"] == schedule["workplace_id"]
                ]

            staff = scoped("employee")
            ids = {row["id"] for row in staff}
            versions = {
                row["id"]
                for row in read("db/schedule_version")
                if row["schedule_id"] == schedule["id"]
            }
            payload = dict(
                schedule,
                demo_only=True,
                shift_families=families,
                employees=staff,
                shifts=scoped("shift_type"),
                demands=scoped("staffing_demand"),
                verified_rules=scoped("constraint_rule"),
                company_policies=scoped("company_policy"),
                contracts=[
                    r for r in read("db/employment_contract") if r["employee_id"] in ids
                ],
                preferences=[
                    r for r in read("db/work_preference") if r["employee_id"] in ids
                ],
            )
            assignments = [
                r for r in read("db/shift_assignment") if r["version_id"] in versions
            ]
            result = validate_schedule(payload, assignments)
            assert result["passed"], result["violations"]
            total += len(assignments)

            # 합성 결근 사례의 기존 배정은 거부하고 교환안과 OFF 동의를 함께 대조한다.
            request = next(
                r
                for r in read("db/adjustment_request")
                if r["base_version_id"] in versions and r["event_type"] == "absence"
            )
            proposal = next(
                r
                for r in read("db/adjustment_proposal")
                if r["request_id"] == request["id"]
            )
            changes = [
                r
                for r in read("db/assignment_change")
                if r["proposal_id"] == proposal["id"]
            ]
            assert len(changes) == 4
            payload["unavailable"] = [
                dict(request["event_parameters"], request_type="unavailable_day")
            ]
            assert "UNAVAILABLE" in errors(payload, assignments)
            updated = {
                (r["employee_id"], r["work_date"]): r["shift_id"] for r in assignments
            }
            payload["accepted_changes"] = []
            for change in changes:
                eid, day = change["employee_id"], change["work_date"]
                assert updated.get((eid, day)) == change["old_shift_id"]
                updated[eid, day] = change["new_shift_id"]
                payload["accepted_changes"].append(
                    dict(
                        employee_id=eid, work_date=day, shift_id=change["new_shift_id"]
                    )
                )
            candidate = [
                dict(employee_id=eid, work_date=day, shift_id=sid)
                for (eid, day), sid in updated.items()
                if sid is not None
            ]
            result = validate_schedule(payload, candidate)
            assert result["passed"], result["violations"]

        assert total == 1680
