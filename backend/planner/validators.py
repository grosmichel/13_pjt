"""최적화 엔진과 독립적으로 입력 스냅샷과 후보 배정을 검증한다."""

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

SEOUL = ZoneInfo("Asia/Seoul")
DAY = timedelta(days=1)


def _day(value):
    if type(value) is date:
        return value
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("날짜는 YYYY-MM-DD 형식으로 입력하세요.")
    return parsed


def _clock(value):
    clock = value if isinstance(value, time) else time.fromisoformat(value)
    if clock.tzinfo or clock.second or clock.microsecond:
        raise ValueError("시각은 한국 시간 기준 분 단위입니다.")
    return clock.hour * 60 + clock.minute


def _number(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError("정수 범위를 확인하세요.")
    return value


def _offsets(shift):
    get = shift.get if isinstance(shift, dict) else lambda k: getattr(shift, k)
    try:
        start, end = _clock(get("start_time")), _clock(get("end_time"))
        duration = _number(get("break_minutes"))
        pause = get("break_start")
        overnight = get("cross_midnight")
    except (TypeError, AttributeError, ValueError) as exc:
        raise ValueError("근무·휴게 시각 및 휴게 분을 확인하세요.") from exc
    if start == end or overnight is not (end < start):
        raise ValueError("시작·종료 시각과 익일 종료 여부를 확인하세요.")
    if overnight:
        end += 1440
    if not duration:
        if pause is not None:
            raise ValueError("휴게가 없으면 휴게 시작 시각을 비워 주세요.")
        return [(start, end)]
    if pause is None:
        raise ValueError("휴게 시작 시각을 지정하세요.")
    try:
        pause = _clock(pause)
    except TypeError as exc:
        raise ValueError("휴게 시작 시각을 확인하세요.") from exc
    if pause < start:
        pause += 1440
    if not start < pause < pause + duration < end:
        raise ValueError("휴게는 근무 도중에 시작하고 끝나야 합니다.")
    return [(start, pause), (pause + duration, end)]


def shift_minutes(shift):
    return sum(end - start for start, end in _offsets(shift))


def work_intervals(shift, work_date):
    """휴게를 제외한 한국 시간대 반개구간 목록."""
    midnight = datetime.combine(_day(work_date), time.min, SEOUL)
    return [
        (midnight + timedelta(minutes=a), midnight + timedelta(minutes=b))
        for a, b in _offsets(shift)
    ]


def _split(intervals):
    # 월요일 0시와 날짜 경계에서 나누어 야간 근로분을 실제 일·주에 귀속한다.
    for start, end in intervals:
        while start < end:
            stop = min(end, datetime.combine(start.date() + DAY, time.min, SEOUL))
            yield start.date(), (stop - start) // timedelta(minutes=1)
            start = stop


def _instant(value):
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("휴가 시각에 시간대가 필요합니다.")
    return dt.astimezone(SEOUL)


def _week(day):
    return day - timedelta(days=day.weekday())


def _index(rows, workplace):
    result = {}
    for row in rows:
        pk = _number(row["id"], 1)
        if pk in result or row.get("workplace_id", workplace) != workplace:
            raise ValueError("중복 키 또는 다른 사업장")
        result[pk] = row
    return result


HARD_RULE_FIELDS = {
    "ONE_SHIFT_PER_DAY": {"max"},
    "DAILY_MAX": {"minutes"},
    "WEEKLY_MAX": {"minutes", "week_start"},
    "CONTRACT_WEEKLY_MAX": set(),
    "BREAK_COVERAGE": {"minimum_present_by_family", "shift_families"},
    "BREAK_MIN": {"at_240_minutes", "at_480_minutes", "waiver_supported"},
    "WEEKLY_REST": {"min_days_off", "paid_rest_weekday_by_employee"},
    "APPROVED_LEAVE": set(),
    "MIN_STAFF": set(),
    "SKILL_REQUIREMENT": set(),
    "MIN_REST": {"minutes"},
    "MAX_CONSECUTIVE_DAYS": {"days"},
}


def _rules(payload, first, last, report):
    demo = payload.get("demo_only") is True
    laws = _index(payload.get("law_versions", []), payload["workplace_id"])
    policies = _index(payload.get("company_policies", []), payload["workplace_id"])
    if not demo:
        if payload.get("history_complete") is not True:
            report("HISTORY_INCOMPLETE")
        if not laws or payload.get("law_verified") is not True:
            report("LAW_REVIEW_REQUIRED")
    if payload.get("historical_work_minutes"):
        # 일별 합계만으로는 시간 충돌과 휴식 간격을 확인할 수 없다.
        report("HISTORY_INTERVALS_REQUIRED")
    hard = defaultdict(list)
    permitted = HARD_RULE_FIELDS
    for rule in payload.get("verified_rules", []):
        name = rule["rule_type"]
        if not isinstance(rule["parameters"], dict):
            raise ValueError("규칙 형식 오류")
        args = rule["parameters"].copy()
        if args.pop("demo_only", False) is not False and not demo:
            report("DEMO_RULE", rule=name)
        if rule.get("company_policy_id") is not None and (
            "company_policies" in payload or not demo
        ):
            policy = policies.get(rule["company_policy_id"])
            if not policy or _day(policy["effective_date"]) > first:
                report("POLICY_REVIEW_REQUIRED", rule=name)
        if rule.get("workplace_id", payload["workplace_id"]) != payload["workplace_id"]:
            report("WORKPLACE_MISMATCH")
        if rule.get("status") != "approved" and not (
            demo and rule.get("status") == "demo_only"
        ):
            report("UNAPPROVED_RULE", rule=name)
        if not demo and not rule.get("approved_by_id"):
            report("UNAPPROVED_RULE", rule=name)
        if rule.get("law_version_id") is not None:
            law = laws.get(rule["law_version_id"])
            if (
                not law
                or _day(law["effective_date"]) > first
                or rule.get("priority") != "hard"
            ):
                report("LAW_REVIEW_REQUIRED", rule=name)
            elif any(
                (v["external_law_id"], v["article_number"])
                == (law["external_law_id"], law["article_number"])
                and _day(law["effective_date"]) < _day(v["effective_date"]) <= last
                for v in laws.values()
            ):
                report("LAW_VERSION_CHANGED", rule=name)
        if rule["priority"] == "soft":
            if name in permitted:
                report("MANDATORY_RULE_DOWNGRADED", rule=name)
            continue
        if (
            rule["priority"] != "hard"
            or name not in permitted
            or set(args) - permitted[name]
            or args.get("week_start", "MON") != "MON"
            or args.get("max", 1) != 1
            or args.get("waiver_supported", False) is not False
            or rule.get("relaxable", False) is not False
        ):
            report("UNSUPPORTED_HARD_RULE", rule=name)
            continue
        if name in {"DAILY_MAX", "WEEKLY_MAX", "MIN_REST"}:
            _number(args["minutes"])
        if name == "MAX_CONSECUTIVE_DAYS":
            _number(args["days"], 1)
        if name == "BREAK_COVERAGE":
            _number(args["minimum_present_by_family"])
            if any(
                payload.get("shift_families", {}).get(sid) != family
                for sid, family in args.get("shift_families", {}).items()
            ):
                report("INCONSISTENT_SHIFT_FAMILY")
        if name == "BREAK_MIN":
            _number(args["at_240_minutes"])
            _number(args["at_480_minutes"])
        if name == "WEEKLY_REST":
            if _number(args["min_days_off"]) > 7 or any(
                _number(v) > 6
                for v in args.get("paid_rest_weekday_by_employee", {}).values()
            ):
                raise ValueError("휴무 기준 오류")
        hard[name].append(args)
    if (
        not demo
        and not {"DAILY_MAX", "WEEKLY_MAX", "WEEKLY_REST", "BREAK_MIN"} <= hard.keys()
    ):
        report("RULE_REVIEW_REQUIRED")
    return hard


def _staffing(payload, shifts, employees, counts, rules, report, metrics):
    shortage = excess = targets = 0
    groups = defaultdict(list)
    seen = set()
    for demand in payload["demands"]:
        day, sid = _day(demand["work_date"]), _number(demand["shift_id"], 1)
        key = day, sid
        if (
            sid not in shifts
            or key in seen
            or not _day(payload["start_date"]) <= day <= _day(payload["end_date"])
            or demand.get("workplace_id", payload["workplace_id"])
            != payload["workplace_id"]
        ):
            report("INVALID_DEMAND")
            continue
        seen.add(key)
        staff = counts.get(key, set())
        minimum = _number(demand["minimum_staff"])
        target = _number(demand["target_staff"], minimum)
        if len(staff) < minimum:
            report(
                "MIN_STAFF",
                work_date=day.isoformat(),
                shift_id=sid,
                actual=len(staff),
                required=minimum,
            )
        shortage += max(0, target - len(staff))
        excess += max(0, len(staff) - target)
        targets += target
        skills = demand["skill_requirements"]
        if len(skills) > 1 and payload.get("skill_counting") != "allow_overlap":
            report("SKILL_POLICY_REQUIRED", shift_id=sid)
        for skill, required in skills.items():
            if sum(skill in employees[e]["skill_codes"] for e in staff) < _number(
                required
            ):
                report(
                    "SKILL_REQUIREMENT",
                    work_date=day.isoformat(),
                    shift_id=sid,
                    skill=skill,
                )
        if rules["BREAK_COVERAGE"]:
            family = payload.get("shift_families", {}).get(str(sid))
            if not isinstance(family, str) or not family:
                report("SHIFT_FAMILY_REQUIRED", shift_id=sid)
            else:
                groups[day, family].append(sid)
    if not seen:
        report("NO_DEMAND")
    for day, sid in counts.keys() - seen:
        report("UNREQUESTED_SHIFT", work_date=day.isoformat(), shift_id=sid)

    # 근무군별 출퇴근과 휴게 경계에서만 현재 인원이 달라진다.
    for (day, family), ids in groups.items():
        events = Counter()
        bounds = set()
        for sid in ids:
            intervals = _offsets(shifts[sid])
            bounds.add((intervals[0][0], intervals[-1][1]))
            for a, b in intervals:
                events[a] += len(counts.get((day, sid), ()))
                events[b] -= len(counts.get((day, sid), ()))
        if len(bounds) != 1:
            report("INCONSISTENT_SHIFT_FAMILY", family=family)
            continue
        required = max(r["minimum_present_by_family"] for r in rules["BREAK_COVERAGE"])
        present = 0
        for minute in sorted(events)[:-1]:
            present += events[minute]
            if present < required:
                report(
                    "BREAK_COVERAGE",
                    family=family,
                    work_date=day.isoformat(),
                    minute=minute,
                    actual=present,
                    required=required,
                )
                break
    metrics.update(
        D=shortage,
        O=excess,
        coverage_percent=(
            round(100 * (targets - shortage) / targets, 2) if targets else None
        ),
    )


def _hours(payload, employees, daily, spans, rules, report, metrics):
    contracts = defaultdict(list)
    for row in payload["contracts"]:
        start = _day(row["effective_from"])
        end = _day(row["effective_to"]) if row.get("effective_to") else date.max
        eid = _number(row["employee_id"], 1)
        if (
            eid not in employees
            or end < start
            or any(start <= b and a <= end for a, b, _ in contracts[eid])
        ):
            report("INVALID_CONTRACT", employee_id=eid)
        contracts[eid].append((start, end, _number(row["weekly_minutes"])))
    ratios = defaultdict(list)
    daily_max = min((r["minutes"] for r in rules["DAILY_MAX"]), default=1440)
    weekly_max = min((r["minutes"] for r in rules["WEEKLY_MAX"]), default=10080)
    min_rest = max((r["minutes"] for r in rules["MIN_REST"]), default=0)
    weeks = sorted({_week(d) for values in daily.values() for d in values})
    start_week, end_week = _week(_day(payload["start_date"])), _week(
        _day(payload["end_date"])
    )
    for eid in employees:
        if not any(
            a <= _day(payload["end_date"]) and b >= _day(payload["start_date"])
            for a, b, _ in contracts[eid]
        ):
            report("NO_CONTRACT", employee_id=eid)
        shifts = sorted(spans[eid])
        for (_, end), (start, _) in zip(shifts, shifts[1:]):
            if start < end:
                report("OVERLAP", employee_id=eid, work_date=start.date().isoformat())
            elif start - end < timedelta(minutes=min_rest):
                report("MIN_REST", employee_id=eid, work_date=start.date().isoformat())
        previous, streak = None, 0
        totals, worked_days = Counter(), Counter()
        for day, minutes in sorted(daily[eid].items()):
            week = _week(day)
            totals[week] += minutes
            worked_days[week] += 1
            streak = streak + 1 if previous and day - previous == DAY else 1
            previous = day
            if any(streak > r["days"] for r in rules["MAX_CONSECUTIVE_DAYS"]):
                report(
                    "MAX_CONSECUTIVE_DAYS", employee_id=eid, work_date=day.isoformat()
                )
            if minutes > daily_max:
                report("DAILY_MAX", employee_id=eid, work_date=day.isoformat())
            if not any(a <= day <= b for a, b, _ in contracts[eid]):
                report("NO_CONTRACT", employee_id=eid, work_date=day.isoformat())
            for r in rules["WEEKLY_REST"]:
                if (
                    r.get("paid_rest_weekday_by_employee", {}).get(str(eid))
                    == day.weekday()
                ):
                    report("PAID_REST", employee_id=eid, work_date=day.isoformat())
        for week in weeks:
            total = totals[week]
            if total > weekly_max:
                report("WEEKLY_MAX", employee_id=eid, week=week.isoformat())
            if any(
                worked_days[week] > 7 - r["min_days_off"] for r in rules["WEEKLY_REST"]
            ):
                report("WEEKLY_REST", employee_id=eid, week=week.isoformat())
            # 주중 계약 변경이 있는 경우 더 엄격한 한도를 사용한다.
            cap = min(
                (c for a, b, c in contracts[eid] if a <= week + 6 * DAY and b >= week),
                default=0,
            )
            if total > cap:
                report("CONTRACT_WEEKLY_MAX", employee_id=eid, week=week.isoformat())
            if cap and start_week <= week <= end_week:
                ratios[week].append(total * 1000 // cap)
    metrics["F"] = max((max(v) - min(v) for v in ratios.values()), default=0)


def _requests(payload, chosen, spans, daily, employees, shifts, report, metrics):
    for item in payload.get("approved_leave", []):
        eid = _number(item["employee_id"], 1)
        start, end = _instant(item["start_at"]), _instant(item["end_at"])
        if eid not in employees or start >= end:
            raise ValueError("휴가 기간 또는 직원 오류")
        if any(a < end and b > start for a, b in spans[eid]):
            report("APPROVED_LEAVE", employee_id=eid)
    penalty = 0
    for pref in payload.get("unavailable", []):
        if pref["request_type"] not in ("unavailable_day", "unavailable_shift"):
            report("INVALID_AVAILABILITY")
    for pref in payload.get("preferences", []) + payload.get("unavailable", []):
        eid, day = _number(pref["employee_id"], 1), _day(pref["work_date"])
        kind, sid = pref["request_type"], pref.get("shift_id")
        if (
            eid not in employees
            or (kind.endswith("_shift") and _number(sid, 1) not in shifts)
            or (not kind.endswith("_shift") and sid is not None)
        ):
            report("INVALID_PREFERENCE", employee_id=eid)
            continue
        actual = chosen.get((eid, day))
        if kind in ("unavailable_day", "unavailable_shift"):
            if (
                day in daily[eid]
                if kind == "unavailable_day"
                else actual == _number(sid, 1)
            ):
                report("UNAVAILABLE", employee_id=eid, work_date=day.isoformat())
            continue
        violated = {
            "prefer_shift": actual != sid,
            "avoid_shift": actual == sid,
            "prefer_off": day in daily[eid],
        }[kind]
        if violated:
            penalty += _number(pref["weight"])
            if pref.get("relaxable") is not True:
                report("FIXED_PREFERENCE", employee_id=eid, work_date=day.isoformat())
    metrics["P"] = penalty
    locks = [r for r in payload.get("baseline", []) if r.get("is_locked")]
    for code, items in (
        ("FIXED_ASSIGNMENT", payload.get("fixed_assignments", []) + locks),
        ("CONSENT_MISMATCH", payload.get("accepted_changes", [])),
    ):
        for item in items:
            eid, day, sid = (
                _number(item["employee_id"], 1),
                _day(item["work_date"]),
                item["shift_id"],
            )
            if sid is not None:
                _number(sid, 1)
            if (
                eid not in employees
                or not _day(payload["start_date"]) <= day <= _day(payload["end_date"])
                or chosen.get((eid, day)) != sid
            ):
                report(code, employee_id=eid, work_date=day.isoformat())


def _validate(payload, assignments, report, metrics):
    first, last = _day(payload["start_date"]), _day(payload["end_date"])
    workplace = _number(payload["workplace_id"], 1)
    if last < first or payload.get("timezone", "Asia/Seoul") != "Asia/Seoul":
        raise ValueError("기간 또는 시간대 오류")
    if not isinstance(assignments, list):
        raise ValueError("배정 형식 오류")
    employees = _index(payload["employees"], workplace)
    shifts = _index(payload["shifts"], workplace)
    if not employees or not shifts:
        report("MISSING_INPUT")
    for shift in shifts.values():
        shift_minutes(shift)
    for employee in employees.values():
        if not isinstance(employee["skill_codes"], list) or any(
            not isinstance(c, str) or not c for c in employee["skill_codes"]
        ):
            raise ValueError("직원 자격 형식 오류")
    rules = _rules(payload, first, last, report)
    counts, spans = defaultdict(set), defaultdict(list)
    daily, current = defaultdict(Counter), defaultdict(Counter)
    chosen, seen = {}, set()
    for history, rows in (
        (False, assignments),
        (True, payload.get("historical_assignments", [])),
    ):
        for row in rows:
            day = _day(row["work_date"])
            eid, sid = _number(row["employee_id"], 1), _number(row["shift_id"], 1)
            if _number(row.get("workplace_id", workplace), 1) != workplace:
                report("WORKPLACE_MISMATCH")
            if eid not in employees or employees[eid].get("is_active") is not True:
                report("INVALID_EMPLOYEE", employee_id=eid)
                continue
            if sid not in shifts:
                report("INVALID_SHIFT", shift_id=sid)
                continue
            if (first <= day <= last) == history:
                report(
                    "HISTORY_OVERLAP" if history else "OUT_OF_RANGE",
                    work_date=day.isoformat(),
                )
                continue
            if (eid, day) in seen:
                report("ONE_SHIFT_PER_DAY", employee_id=eid, work_date=day.isoformat())
                continue
            seen.add((eid, day))
            shift = shifts[sid]
            intervals = work_intervals(shift, day)
            spans[eid].append((intervals[0][0], intervals[-1][1]))
            for work_day, minutes in _split(intervals):
                daily[eid][work_day] += minutes
                if not history:
                    current[eid][work_day] += minutes
            if not history:
                chosen[eid, day] = sid
                counts[day, sid].add(eid)
                for rule in rules["BREAK_MIN"]:
                    required = max(
                        (
                            rule[f"at_{n}_minutes"]
                            for n in (240, 480)
                            if shift_minutes(shift) >= n
                        ),
                        default=0,
                    )
                    if shift["break_minutes"] < required:
                        report("BREAK_MIN", shift_id=sid, work_date=day.isoformat())

    _hours(payload, employees, daily, spans, rules, report, metrics)
    _requests(payload, chosen, spans, daily, employees, shifts, report, metrics)
    _staffing(payload, shifts, employees, counts, rules, report, metrics)
    metrics["working_minutes"] = {str(e): sum(current[e].values()) for e in employees}
    metrics["daily_minutes"] = {
        str(e): {d.isoformat(): m for d, m in current[e].items()} for e in employees
    }


def validate_schedule(payload, assignments):
    """잘못된 응답을 확정 가능한 빈 근무표로 해석하지 않는다."""
    violations, metrics = [], {}

    def report(code, **details):
        violations.append({"code": code, **details})

    try:
        _validate(payload, assignments, report, metrics)
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        report("INVALID_STRUCTURE")
    return {"passed": not violations, "violations": violations, "metrics": metrics}
