"""최적화 엔진과 독립적으로 입력 스냅샷과 후보 배정을 검증한다."""

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from engine.rules.catalog import STRICTEST, HARD_RULES, allowed_params, engine_field, fixed_mismatch, int_params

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


# 규칙 종류와 매개변수는 engine/rules/catalog.py 에서만 정의한다.
HARD_RULE_FIELDS = {kind: allowed_params(kind) for kind in HARD_RULES}


def _rules(payload, first, last, report):
    laws = _index(payload.get("law_versions", []), payload["workplace_id"])
    policies = _index(payload.get("company_policies", []), payload["workplace_id"])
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
        if rule.get("company_policy_id") is not None and "company_policies" in payload:
            # 같은 제목의 규정 계열 중 기간 시작일에 시행 중인 버전이 있어야 한다.
            policy = policies.get(rule["company_policy_id"])
            if not policy or not any(
                p.get("title") == policy.get("title")
                and _day(p["effective_date"]) <= first
                and (p.get("end_date") is None or _day(p["end_date"]) >= first)
                for p in policies.values()
            ):
                report("POLICY_REVIEW_REQUIRED", rule=name)
        if rule.get("workplace_id", payload["workplace_id"]) != payload["workplace_id"]:
            report("WORKPLACE_MISMATCH")
        if rule.get("status") != "approved":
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
            or fixed_mismatch(name, args)
            or rule.get("relaxable", False) is not False
        ):
            report("UNSUPPORTED_HARD_RULE", rule=name)
            continue
        for key, minimum, maximum in int_params(name):
            value = _number(args[key], minimum)
            if maximum is not None and value > maximum:
                raise ValueError("규칙 값 범위 오류")
        if name == "BREAK_COVERAGE":
            if any(
                payload.get("shift_families", {}).get(sid) != family
                for sid, family in args.get("shift_families", {}).items()
            ):
                report("INCONSISTENT_SHIFT_FAMILY")
        if name == "WEEKLY_REST":
            if any(
                _number(v) > 6
                for v in args.get("paid_rest_weekday_by_employee", {}).values()
            ):
                raise ValueError("휴무 기준 오류")
        hard[name].append(args)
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
    # 독립 검증은 사업장 규칙만 확인한다. 같은 규칙이 여럿이면 catalog.STRICTEST 로 가장 엄격한 값을 쓴다.
    # 엔진 기본값(catalog.ENGINE_DEFAULTS: 휴식 660분, 연속 6일)은 여기서 적용하지 않는다.
    def strictest(kind, unlimited):
        field, parameter, bound = engine_field(kind)
        return STRICTEST[bound]((r[parameter] for r in rules[kind]), default=unlimited)

    daily_max = strictest("DAILY_MAX", 1440)
    weekly_max = strictest("WEEKLY_MAX", 10080)
    min_rest = strictest("MIN_REST", 0)
    max_streak = strictest("MAX_CONSECUTIVE_DAYS", None)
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
            if max_streak is not None and streak > max_streak:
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
            midnight = datetime.combine(day, time.min, SEOUL)
            if (
                any(a < midnight + DAY and b > midnight for a, b in spans[eid])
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
            # 자정을 넘는 근무는 엔진과 같이 시작일의 근로로 본다 (1일·주 한도, 연속 근무, 주휴, 휴무 요청).
            # 휴식·휴가·종일 불가 겹침은 spans 의 실제 시각으로 확인한다.
            daily[eid][day] += shift_minutes(shift)
            if not history:
                current[eid][day] += shift_minutes(shift)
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


VIOLATION_LABELS = {
    "APPROVED_LEAVE": "승인된 휴가와 겹치는 배정",
    "BREAK_COVERAGE": "휴게 중 근무군 최소 인원 미달",
    "BREAK_MIN": "교대 휴게시간이 최소 휴게 미달",
    "CONSENT_MISMATCH": "동의받은 변경과 다른 배정",
    "CONTRACT_WEEKLY_MAX": "계약 주 소정근로 초과",
    "DAILY_MAX": "1일 최대 실근로 초과",
    "FIXED_ASSIGNMENT": "고정 배정이 빠짐",
    "FIXED_PREFERENCE": "조율할 수 없는 날짜별 근무사항 위반",
    "HISTORY_INTERVALS_REQUIRED": "이전 근무 이력 확인 필요",
    "HISTORY_OVERLAP": "이전 근무 이력이 기간과 겹침",
    "INCONSISTENT_SHIFT_FAMILY": "근무군 안의 교대 시각이 다름",
    "INVALID_AVAILABILITY": "근무 불가 요청 형식 오류",
    "INVALID_CONTRACT": "계약 기간 오류",
    "INVALID_DEMAND": "인력 수요 오류",
    "INVALID_EMPLOYEE": "근무할 수 없는 직원에게 배정",
    "INVALID_PREFERENCE": "날짜별 근무사항 형식 오류",
    "INVALID_SHIFT": "없는 교대에 배정",
    "INVALID_STRUCTURE": "계산 결과 형식 오류",
    "LAW_REVIEW_REQUIRED": "법령 규칙 확인 필요",
    "LAW_VERSION_CHANGED": "법령 버전 변경",
    "MANDATORY_RULE_DOWNGRADED": "필수 규칙이 완화됨",
    "MAX_CONSECUTIVE_DAYS": "최대 연속 근무일 초과",
    "MIN_REST": "근무 간 최소 휴식 미달",
    "MIN_STAFF": "최소 인원 미달",
    "MISSING_INPUT": "직원 또는 교대 정보 없음",
    "NO_CONTRACT": "유효한 계약 없음",
    "NO_DEMAND": "인력 수요 없음",
    "ONE_SHIFT_PER_DAY": "하루 두 번 이상 배정",
    "OUT_OF_RANGE": "기간 밖 배정",
    "OVERLAP": "근무 시간 겹침",
    "PAID_REST": "유급휴일 근무",
    "POLICY_REVIEW_REQUIRED": "회사 규정 확인 필요",
    "SHIFT_FAMILY_REQUIRED": "교대 근무군 미지정",
    "SKILL_POLICY_REQUIRED": "자격 계산 방식 미지정",
    "SKILL_REQUIREMENT": "필수 자격자 없음",
    "UNAPPROVED_RULE": "승인되지 않은 규칙",
    "UNAVAILABLE": "근무 불가 요청 위반",
    "UNREQUESTED_SHIFT": "수요가 없는 교대에 배정",
    "UNSUPPORTED_HARD_RULE": "지원하지 않는 규칙",
    "WEEKLY_MAX": "주 최대 실근로 초과",
    "WEEKLY_REST": "주 최소 휴무일 미달",
    "WORKPLACE_MISMATCH": "다른 사업장 자료",
}


SOFT_RULE_LABELS = {"PREFERENCE": "근무 희망 반영", "FAIRNESS": "근무 공평성"}


def rule_label(name):
    return HARD_RULES.get(name, {}).get("label") or SOFT_RULE_LABELS.get(name, name)


def describe_violations(violations, limit=4):
    """같은 문장은 한 번만 쓰고, 많으면 앞의 몇 개와 나머지 건수만 보여준다."""
    texts = list(dict.fromkeys(describe_violation(v) for v in violations))
    shown = ", ".join(texts[:limit])
    return shown + (f" 외 {len(texts) - limit}건" if len(texts) > limit else "")


def describe_violation(violation):
    """화면 안내용 한국어 문장. 규칙·직원·날짜·주가 있으면 함께 적는다."""
    where = [
        rule_label(violation["rule"]) if violation.get("rule") else "",
        f"직원 #{violation['employee_id']}" if "employee_id" in violation else "",
        violation.get("work_date") or (f"{violation['week']} 주" if "week" in violation else ""),
    ]
    label = VIOLATION_LABELS.get(violation["code"], "근무 규칙 위반")
    return label + (f"({', '.join(w for w in where if w)})" if any(where) else "")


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
