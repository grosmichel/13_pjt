"""팀장 엔진(FastAPI) 요청·응답과 웹의 계산 스냅샷을 연결한다. 생성, 조율 재계산, 확정 재검증 모두 이 경로를 쓴다."""

from datetime import date, datetime, time, timedelta
from math import ceil, floor
from urllib.parse import urlsplit

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .common import Conflict


RULE_FIELDS = {
    "DAILY_MAX": ("max_daily_minutes", "minutes", min),
    "WEEKLY_MAX": ("max_weekly_minutes", "minutes", min),
    "MIN_REST": ("min_rest_minutes", "minutes", max),
    "MAX_CONSECUTIVE_DAYS": ("max_consecutive_days", "days", min),
}
# 엔진 입력의 다른 자리로 이미 표현되는 규칙: 계약 주 상한(employees.max_weekly_minutes),
# 승인 휴가(availability), 최소·권장 인원(demands), 자격(demands.required_role), 선호·형평(목표 P·F)
REPRESENTED = {"CONTRACT_WEEKLY_MAX", "APPROVED_LEAVE", "MIN_STAFF", "SKILL_REQUIREMENT", "PREFERENCE", "FAIRNESS"}


def loopback_engine(url):
    try:
        address = urlsplit(url)
        return (
            address.scheme == "http"
            and address.hostname in ("127.0.0.1", "::1")
            and address.port is not None
            and not (address.username or address.password or address.path or address.query or address.fragment)
        )
    except ValueError:
        return False


def engine_rule_inputs(rules):
    """반환: (엔진 rules, 직원 ID 문자열별 지정 휴무 요일)"""
    result = {"approved": False}
    rest_weekdays = {}
    for rule in rules:
        kind, parameters = rule["rule_type"], rule["parameters"]
        if kind in RULE_FIELDS:
            key, parameter, combine = RULE_FIELDS[kind]
            value = parameters[parameter]
            result[key] = combine(result.get(key, value), value)
        elif kind == "WEEKLY_REST":
            days = parameters["min_days_off"]
            result["weekly_rest_min_days"] = max(result.get("weekly_rest_min_days", days), days)
            rest_weekdays.update(parameters.get("paid_rest_weekday_by_employee", {}))
        elif kind == "BREAK_MIN":
            tiers = [
                {"work_minutes": work, "break_minutes": parameters[name]}
                for work, name in ((240, "at_240_minutes"), (480, "at_480_minutes"))
                if parameters.get(name)
            ]
            result["break_tiers"] = sorted((result.get("break_tiers") or []) + tiers, key=lambda t: t["work_minutes"])
        elif kind == "BREAK_COVERAGE":
            value = parameters["minimum_present_by_family"]
            result["break_coverage_min"] = max(result.get("break_coverage_min", value), value)
        elif kind == "ONE_SHIFT_PER_DAY" and parameters.get("max", 1) == 1:
            continue
        elif kind in REPRESENTED:
            continue
        else:
            raise ValidationError(f"팀장 엔진이 이 규칙을 지원하지 않습니다 ({kind}).")
    return result, rest_weekdays


def clock_minutes(value):
    hour, minute, second = value.split(":")
    if float(second):
        raise ValidationError("교대 시각은 분 단위로 등록하세요.")
    return int(hour) * 60 + int(minute)


def shift_minutes(shift):
    start, end = clock_minutes(shift["start_time"]), clock_minutes(shift["end_time"])
    if shift["cross_midnight"]:
        end += 1440  # 엔진은 다음 날로 넘어간 종료를 1440 이상으로 받는다 (시작일 근무로 계산)
    return start, end


def break_start_minute(shift, start):
    if not shift.get("break_start"):
        return None
    minute = clock_minutes(shift["break_start"])
    return minute + 1440 if minute < start else minute  # 자정 이후 휴게


def pattern_windows(patterns, days):
    """근무 가능 패턴 -> {(직원 ID, 날짜): [(시작 분, 종료 분)]}. 패턴이 없는 날은 근무 불가.
    자정을 넘는 패턴은 당일 끝까지와 다음 날 0시부터로 나눈다."""
    result = {}
    wanted = set(days)
    for p in patterns:
        start, end = clock_minutes(p["start_time"]), clock_minutes(p["end_time"])
        if end <= start:
            end += 1440
        first = date.fromisoformat(p["effective_from"])
        last = date.fromisoformat(p["effective_to"]) if p["effective_to"] else date.max
        for day in [days[0] - timedelta(days=1), *days]:
            if day.weekday() != p["weekday"] or not first <= day <= last:
                continue
            for offset, a, b in ((0, start, min(end, 1440)), (1, 0, end - 1440)):
                target = day + timedelta(days=offset)
                if a < b and target in wanted:
                    result.setdefault((p["employee_id"], target), []).append((a, b))
    for key, parts in result.items():
        merged = []
        for a, b in sorted(parts):
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        result[key] = merged
    return result


def available_windows(employees, days, unavailable, approved_leave, shifts, patterns):
    """날짜별 근무 가능 시간대. 근무 가능 패턴에서 시작해, 종일 불가는 그날을 빼고
    승인 휴가와 특정 교대 불가는 그 시간만큼 잘라 낸다."""
    base = pattern_windows(patterns, days)
    configured_employees = {pattern["employee_id"] for pattern in patterns}
    blocked = {(row["employee_id"], row["work_date"]) for row in unavailable if row["request_type"] == "unavailable_day"}
    cuts = {}
    for row in approved_leave:
        cuts.setdefault(row["employee_id"], []).append((
            datetime.fromisoformat(row["start_at"]), datetime.fromisoformat(row["end_at"])
        ))
    for row in unavailable:
        if row["request_type"] == "unavailable_shift":
            start, end = shifts[row["shift_id"]]
            midnight = timezone.make_aware(datetime.combine(date.fromisoformat(row["work_date"]), time.min))
            cuts.setdefault(row["employee_id"], []).append(
                (midnight + timedelta(minutes=start), midnight + timedelta(minutes=end))
            )
    for day in days:
        midnight = timezone.make_aware(datetime.combine(day, time.min))
        date_key = day.isoformat()
        for employee in employees:
            emp_id = int(employee["emp_id"])
            if (emp_id, date_key) in blocked:
                continue
            default = [] if emp_id in configured_employees else [(0, 1440)]
            windows = list(base.get((emp_id, day), default))
            for left, right in cuts.get(emp_id, []):
                start = floor((left - midnight).total_seconds() / 60)
                end = ceil((right - midnight).total_seconds() / 60)
                if start >= 1440 or end <= 0:
                    continue
                windows = [
                    part for a, b in windows
                    for part in ((a, min(b, start)), (max(a, end), b))
                    if part[0] < part[1]
                ]
            if windows:
                yield {
                    "emp_id": employee["emp_id"],
                    "date": date_key,
                    "windows": [{"start_minute": a, "end_minute": b} for a, b in windows],
                }


def leave_days(approved_leave, days):
    """승인 휴가가 걸친 날 -> {(직원 ID, 날짜 문자열): [휴가 ID]}."""
    result = {}
    for row in approved_leave:
        left, right = datetime.fromisoformat(row["start_at"]), datetime.fromisoformat(row["end_at"])
        for day in days:
            midnight = timezone.make_aware(datetime.combine(day, time.min))
            if left < midnight + timedelta(days=1) and right > midnight:
                result.setdefault((row["employee_id"], day.isoformat()), []).append(row["id"])
    return result


def adjustable_leave(employees, days, data, spans, normal, protected=frozenset()):
    """휴가 때문에 근무 가능 시간이 줄어든 날. 해결안이 '휴가 조정 요청' 후보로만 쓴다.
    windows 는 휴가가 없을 때의 근무 가능 시간이다 (종일 불가 제출·패턴 밖 시간은 그대로 둔다).
    protected: 이번 계산이 검토 중인 휴가 ID. 그 휴가 자체를 취소하라는 해결안은 만들지 않는다."""
    movable = [row for row in data["approved_leave"] if row["id"] not in protected]
    kept = [row for row in data["approved_leave"] if row["id"] in protected]
    touched = leave_days(movable, days)
    current = {(item["emp_id"], item["date"]): item["windows"] for item in normal}
    for item in available_windows(
        employees, days, data["unavailable"], kept, spans, data.get("availability_patterns", [])
    ):
        key = (item["emp_id"], item["date"])
        if (int(item["emp_id"]), item["date"]) in touched and current.get(key) != item["windows"]:
            yield item


def required_role(demand):
    needed = {code: count for code, count in demand["skill_requirements"].items() if count}
    if not needed:
        return ""
    if len(needed) > 1 or next(iter(needed.values())) != 1:
        raise ValidationError("팀장 엔진은 수요마다 자격 한 종류, 1명 이상 조건만 지원합니다.")
    return next(iter(needed))


def to_engine_request(data):
    """웹 계산 입력 -> 엔진 요청.
    GENERATE 는 새 근무표(최초 생성, 최초 실패 조율), REPAIR·LEAVE_CHECK 는 기존 근무표(baseline)를 가능한 한 적게 바꾸는 재계산이다.
    operation=finalize 는 동의받은 대안 전체(target_assignments)를 잠그고 기준표로도 넣어, 대안에 없는 배정이 더해지지 않게 다시 검증한다.
    기간 앞의 확정 배정·직접 입력 이력은 기간을 앞으로 넓혀 잠금 배정으로 넣는다 (휴식·연속 근무·주간 한도 연결).
    기간 뒤의 확정 배정은 넣지 않고 Django 독립 검증이 경계를 확인한다."""
    if data["mode"] not in ("GENERATE", "REPAIR", "LEAVE_CHECK"):
        raise Conflict("지원하지 않는 계산 방식입니다.")
    rules, rest_weekdays = engine_rule_inputs(data["verified_rules"])
    first, last = data["start_date"], data["end_date"]
    start = date.fromisoformat(first)
    span = (date.fromisoformat(last) - start).days + 1
    if span > 31:
        raise ValidationError("한 번에 최대 31일까지 계산할 수 있습니다.")
    days = [start + timedelta(days=index) for index in range(span)]
    roles = {required_role(d) for d in data["demands"]} - {""}
    if len(roles) > 1:
        raise ValidationError("팀장 엔진은 사업장마다 자격 한 종류만 지원합니다.")
    role = next(iter(roles), "")
    contracts = {}
    for contract in data["contracts"]:
        if contract["effective_from"] <= last and (contract["effective_to"] or last) >= first:
            contracts.setdefault(contract["employee_id"], []).append(contract)
    employees = []
    for employee in data["employees"]:
        applicable = contracts.get(employee["id"], [])
        if len(applicable) != 1 or applicable[0]["effective_from"] > first or (
            applicable[0]["effective_to"] and applicable[0]["effective_to"] < last
        ):
            raise ValidationError("각 직원은 전체 기간에 유효한 계약이 하나 있어야 합니다.")
        row = {
            "emp_id": str(employee["id"]),
            "role": role if role and role in employee.get("skill_codes", []) else "STAFF",
            "max_weekly_minutes": applicable[0]["weekly_minutes"],
        }
        if str(employee["id"]) in rest_weekdays:
            row["rest_weekday"] = rest_weekdays[str(employee["id"])]
        employees.append(row)
    codes = {s["id"]: s["code"] for s in data["shifts"]}
    spans = {s["id"]: shift_minutes(s) for s in data["shifts"]}
    families = data.get("shift_families", {})
    shifts = [
        {"code": s["code"], "start_minute": spans[s["id"]][0], "end_minute": spans[s["id"]][1],
         "break_minutes": s["break_minutes"], "family": families.get(str(s["id"]), ""),
         "break_start_minute": break_start_minute(s, spans[s["id"]][0])}
        for s in data["shifts"]
    ]

    def ref(row):
        return {"emp_id": str(row["employee_id"]), "date": row["work_date"], "shift_code": codes[row["shift_id"]]}

    staff_ids = {e["emp_id"] for e in employees}
    earlier = [
        h for h in data["historical_assignments"]
        if h["work_date"] < first and str(h["employee_id"]) in staff_ids
    ]
    locked = {}
    for row in [*earlier, *data["fixed_assignments"], *data.get("target_assignments", [])]:
        item = dict(ref(row), is_locked=True)
        locked[(item["date"], item["emp_id"], item["shift_code"])] = item
    event = data.get("event") or {}
    protected = {event.get("leave_request_id"), *event.get("parameters", {}).get("pending_ids", [])} - {None}
    availability = list(available_windows(
        employees, days, data["unavailable"], data["approved_leave"], spans, data.get("availability_patterns", [])
    ))
    leave_options = list(adjustable_leave(employees, days, data, spans, availability, protected))
    # 날짜별 요청 중 희망(선호·회피·휴무 선호)은 목표 P 로, 불가는 위에서 근무 가능 시간으로 반영했다.
    preferred, avoided, off = {}, {}, set()
    for p in data["preferences"]:
        key = (str(p["employee_id"]), p["work_date"])
        if p["request_type"] == "prefer_shift" and p.get("shift_id") in codes:
            preferred.setdefault(key, []).append(codes[p["shift_id"]])
        elif p["request_type"] == "avoid_shift" and p.get("shift_id") in codes:
            avoided.setdefault(key, []).append(codes[p["shift_id"]])
        elif p["request_type"] == "prefer_off":
            off.add(key)
    for item in availability:
        key = (item["emp_id"], item["date"])
        item["preferred_shift_codes"] = preferred.get(key, [])
        item["avoided_shift_codes"] = avoided.get(key, [])
        item["prefer_off"] = key in off
    return {
        "mode": data["mode"],
        "law_version": {"id": "web-demo", "confirmed": False},
        "horizon": {"start_date": min([first] + [h["work_date"] for h in earlier]), "end_date": last},
        "rules": rules,
        "employees": employees,
        "shifts": shifts,
        "demands": [
            {"date": d["work_date"], "shift_code": codes[d["shift_id"]], "required_count": d["minimum_staff"],
             "target_count": d["target_staff"], "required_role": required_role(d)}
            for d in data["demands"]
        ],
        "availability": availability,
        "fixed_assignments": [locked[key] for key in sorted(locked)],
        "baseline": [ref(row) for row in data.get("target_assignments", data["baseline"])],
        "adjustable_leave": leave_options,
        "time_limit_seconds": data["time_limit_seconds"],
    }


def suggestion_rows(raw, staff, shift_ids, leaves=None, window=None):
    """엔진 suggestion(INFEASIBLE 때의 최선 해결안)을 업무 ID로 바꾼다.
    leaves: {(직원 ID, 날짜): [휴가 ID]} — 휴가 조정 요청에 대상 휴가를 붙인다.
    window: (첫날, 마지막 날) — 기간 앞 이력(잠금 배정)은 결과에서 뺀다."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("Invalid suggestion")

    def refs(rows):
        return sorted(
            (
                {"employee_id": staff[r["emp_id"]], "work_date": r["date"], "shift_id": shift_ids[r["shift_code"]]}
                for r in rows
                if window is None or window[0] <= r["date"] <= window[1]
            ),
            key=lambda r: (r["employee_id"], r["work_date"]),
        )

    leaves = leaves or {}
    adjustments = [
        dict(row, leave_request_ids=leaves.get((row["employee_id"], row["work_date"]), []))
        for row in refs(raw.get("extra_assignments", []))
    ]
    return {
        "status": raw["status"],
        "leave_adjustments": adjustments,
        "released_assignments": refs(raw.get("released_assignments", [])),
        "shift_adjustments": [
            {"shift_id": shift_ids[s["code"]], "break_minutes": s["break_minutes"]}
            for s in raw.get("shift_adjustments", [])
        ],
        "remaining_shortages": [
            {"work_date": s["date"], "shift_codes": s["shift_code"].split("+"),
             "missing_count": s["missing_count"], "missing_role": s["missing_role"]}
            for s in raw.get("shortages", [])
        ],
        "assignment_count": len(raw.get("assignments", [])),
        # 해결안을 적용한 근무표. 실패 버전의 AI 검토 대상이다.
        "assignments": refs(raw.get("assignments", [])),
    }


SOLVED = ("OPTIMAL", "FEASIBLE")


def proposals_from(data, result):
    """조율 대안 계산(operation=calculate): 재계산 해 또는 휴가 조정 해결안을 대안 하나로 만든다.
    대안이 없으면 원래 계산 상태와 업무상 결과를 함께 반환한다."""
    suggestion = result["suggestion"] or {}
    unchanged = result["assignments"] == sorted(data["baseline"], key=lambda r: (r["employee_id"], r["work_date"]))
    leave_rows = [r for r in suggestion.get("leave_adjustments", []) if r["leave_request_ids"]]
    if result["status"] in SOLVED and data["mode"] != "GENERATE" and not unchanged:
        option = dict(
            assignments=result["assignments"], relax_preference_ids=[], leave_request_ids=[],
            explanation="기존 근무표를 가장 적게 바꾸는 재배정입니다.",
        )
        return dict(status=result["status"], proposals=[option], assignments=[], conflicts=[])
    if leave_rows and len(leave_rows) == len(suggestion["leave_adjustments"]) and not suggestion["remaining_shortages"]:
        ids = sorted({i for r in leave_rows for i in r["leave_request_ids"]})
        option = dict(
            assignments=suggestion["assignments"], relax_preference_ids=[], leave_request_ids=ids,
            explanation=f"승인된 휴가 {len(ids)}건을 조정하면 최소 인원을 채울 수 있습니다. "
                        "동의한 직원의 휴가는 취소되고 연차가 복구되며, 해당 날짜에 근무합니다.",
        )
        return dict(status=suggestion["status"], proposals=[option], assignments=[], conflicts=[])
    status = result["status"]
    if status in SOLVED:
        reason = ("현재 확정표를 바꿀 필요가 없습니다." if unchanged
                  else "현재 조건으로는 근무표를 바로 만들 수 있습니다. 근무표 화면에서 새로 생성하세요.")
        outcome = "unchanged" if unchanged else "regenerate"
    elif status == "UNKNOWN":
        reason = "제한 시간 내에 가능한 대안을 판정하지 못했습니다."
        outcome = "undetermined"
    elif suggestion.get("remaining_shortages"):
        reason = "조정할 수 있는 승인 휴가로도 최소 인원을 채울 수 없습니다. 인원 충원이나 수요 조정이 필요합니다."
        outcome = "infeasible"
    else:
        reason = "현재 조건을 충족하는 대안을 만들 수 없습니다."
        outcome = "infeasible"
    return dict(
        status=status, proposals=[], assignments=[],
        calculation={"outcome": outcome, "message": reason, "reasons": result["conflicts"]},
    )


def engine_rules(rules):
    return engine_rule_inputs(rules)[0]


def engine_diagnostics(data, raw, shift_ids):
    demands = {(row["work_date"], row["shift_id"]): row for row in data["demands"]}
    shortages = []
    seen = set()
    for row in raw.get("shortages", []):
        key = (row["date"], shift_ids[row["shift_code"]])
        role = row.get("missing_role") or ""
        required, assigned, missing = (row["required_count"], row["assigned_count"], row["missing_count"])
        demand = demands.get(key)
        if (
            demand is None or (key, role) in seen
            or any(type(count) is not int or count < 0 for count in (required, assigned, missing))
            or required != (demand["skill_requirements"].get(role) if role else demand["minimum_staff"])
            or not 0 < missing == required - assigned
        ):
            raise ValueError("Invalid engine shortage")
        seen.add((key, role))
        shortage = dict(work_date=key[0], shift_id=key[1], required=required, assigned=assigned, missing=missing)
        if role:
            shortage["role"] = role
        shortages.append(shortage)
    diagnostics = {"shortages": shortages}
    if suggestion := raw.get("suggestion"):
        if raw["status"] != "INFEASIBLE" or suggestion["status"] not in SOLVED:
            raise ValueError("Invalid engine suggestion")
        diagnostics["suggestion_counts"] = {
            key: len(suggestion.get(key, []))
            for key in ("released_assignments", "extra_assignments", "shift_adjustments")
        }
    return diagnostics


def from_engine_response(data, raw, echo):
    """엔진 응답 -> 웹 계산 결과(업무 ID). 기간 앞 이력(잠금 배정)은 결과에서 뺀다.
    배정은 (직원, 날짜) 순으로 정렬한다 (저장 후 다시 읽은 배정과 해시를 비교하기 때문).
    operation=calculate 는 대안 목록(proposals)으로, finalize 는 대안과 같은 선호 완화 목록을 함께 돌려준다."""
    if not isinstance(raw, dict) or raw.get("mode") != data["mode"] or raw.get("demo_only") is not True:
        raise ValueError("Unexpected engine mode")
    status = raw.get("status")
    assignments = raw["assignments"]
    conflicts = raw.get("conflicts", [])
    if (
        status not in ("OPTIMAL", "FEASIBLE", "UNKNOWN", "INFEASIBLE")
        or not isinstance(assignments, list) or not isinstance(conflicts, list)
        or (status in ("UNKNOWN", "INFEASIBLE") and assignments)
    ):
        raise ValueError("Invalid engine response")
    shift_ids = {s["code"]: s["id"] for s in data["shifts"]}
    staff = {str(e["id"]): e["id"] for e in data["employees"]}
    if any(not isinstance(c["message"], str) for c in conflicts):
        raise ValueError("Invalid engine conflicts")
    window = (data["start_date"], data["end_date"])
    extra_dates = {r["date"] for r in (raw.get("suggestion") or {}).get("extra_assignments", [])}
    result = dict(
        {key: data[key] for key in echo},
        solver_run=True,
        mock=False,
        solver_contract="engine",
        engine_diagnostics=engine_diagnostics(data, raw, shift_ids),
        status=status,
        assignments=sorted(
            (
                {"employee_id": staff[a["emp_id"]], "work_date": a["date"], "shift_id": shift_ids[a["shift_code"]]}
                for a in assignments
                if window[0] <= a["date"] <= window[1]
            ),
            key=lambda r: (r["employee_id"], r["work_date"]),
        ),
        conflicts=[c["message"] for c in conflicts],
        suggestion=suggestion_rows(
            raw.get("suggestion"), staff, shift_ids,
            leave_days(data["approved_leave"], [date.fromisoformat(d) for d in extra_dates]),
            window,
        ),
        proposals=[],
    )
    if data["operation"] == "calculate":
        result.update(proposals_from(data, result))
    elif data["operation"] == "finalize":
        result["relax_preference_ids"] = list(data["relax_preference_ids"])
    result["validation"] = {"pass": result["status"] in SOLVED}
    return result


def to_review_request(data, rows, failure=None):
    """저장된 버전 입력과 배정 -> 엔진 검토 요청. 직원은 ID 로만 보낸다.
    failure: 생성 실패 버전이면 {conflicts, suggestion} — rows 는 해결안을 적용한 근무표다."""
    codes = {s["id"]: s["code"] for s in data["shifts"]}

    def refs(items):
        return [
            {"date": r["work_date"], "emp_id": str(r["employee_id"]), "shift_code": codes[r["shift_id"]]}
            for r in items
        ]

    body = {"request": to_engine_request(data), "assignments": refs(rows)}
    if failure:
        suggestion = failure["suggestion"]
        body["context"] = {
            "conflicts": failure["conflicts"],
            "leave_adjustments": refs(suggestion.get("leave_adjustments", [])),
            "released_assignments": refs(suggestion.get("released_assignments", [])),
            "remaining_shortage": sum(s["missing_count"] for s in suggestion.get("remaining_shortages", [])),
        }
    return body


REVIEW_LEVELS = ("violation", "caution", "info")


def from_review_response(raw):
    """엔진 검토 응답 검증. 직원 표기는 'EMP<직원 ID>' 이며 화면에서 이름으로 바꾼다."""
    if not isinstance(raw, dict) or raw.get("verdict") not in ("pass", "caution", "fail"):
        raise ValueError("Invalid review")
    findings = raw["findings"]
    if not isinstance(findings, list) or any(f.get("level") not in REVIEW_LEVELS for f in findings):
        raise ValueError("Invalid review findings")
    return {
        "model": str(raw["model"]),
        "prompt_version": str(raw["prompt_version"]),
        "verdict": raw["verdict"],
        "summary": str(raw["summary"]),
        "findings": [
            {"level": f["level"], "topic": str(f["topic"]), "detail": str(f["detail"]),
             "employees": [str(e) for e in f.get("employees", [])]}
            for f in findings
        ],
        "recommendations": [str(r) for r in raw["recommendations"]],
        "checks": [
            {"rule": str(c["rule"]), "limit": c["limit"], "actual": c["actual"], "ok": bool(c["ok"])}
            for c in raw["checks"]
        ],
    }
