"""팀장 FastAPI의 최초 생성 형식과 웹의 실험용 계산 스냅샷을 연결한다."""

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


def engine_rules(rules):
    result = {"approved": False}
    for rule in rules:
        kind, parameters = rule["rule_type"], rule["parameters"]
        if rule["priority"] != "hard":
            raise ValidationError(f"팀장 엔진과의 선호 규칙 매핑이 필요합니다 ({kind}).")
        if kind in RULE_FIELDS:
            key, parameter, combine = RULE_FIELDS[kind]
            value = parameters[parameter]
            result[key] = combine(result.get(key, value), value)
        elif kind == "BREAK_MIN" and rule.get("law_version_id"):
            existing = {tier["work_minutes"]: tier["break_minutes"] for tier in result.get("break_tiers", [])}
            result["break_tiers"] = [
                {"work_minutes": threshold, "break_minutes": max(
                    existing.get(threshold, 0), parameters[f"at_{threshold}_minutes"],
                )}
                for threshold in (240, 480)
                if max(existing.get(threshold, 0), parameters[f"at_{threshold}_minutes"]) > 0
            ]
        elif kind == "MIN_STAFF" or (kind == "ONE_SHIFT_PER_DAY" and parameters.get("max", 1) == 1):
            continue
        else:
            raise ValidationError(f"팀장 엔진이 이 규칙을 지원하지 않습니다 ({kind}).")
    return result


def available_windows(employees, days, unavailable, approved_leave):
    blocked = {(row["employee_id"], row["work_date"]) for row in unavailable}
    leaves = {}
    for row in approved_leave:
        leaves.setdefault(row["employee_id"], []).append((
            datetime.fromisoformat(row["start_at"]), datetime.fromisoformat(row["end_at"])
        ))
    for day in days:
        midnight = timezone.make_aware(datetime.combine(day, time.min))
        date_key = day.isoformat()
        for employee in employees:
            emp_id = int(employee["emp_id"])
            if (emp_id, date_key) in blocked:
                continue
            windows = [(0, 1440)]
            for left, right in leaves.get(emp_id, []):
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


def to_engine_request(data):
    if data["mode"] != "GENERATE" or data["operation"] != "generate":
        raise Conflict("팀장 엔진은 최초 근무표 생성만 지원합니다.")
    if any(s["cross_midnight"] for s in data["shifts"]):
        raise ValidationError("팀장 엔진은 자정을 넘는 교대를 지원하지 않습니다.")
    rules = engine_rules(data["verified_rules"])
    if not {"min_rest_minutes", "max_consecutive_days"} <= rules.keys():
        raise ValidationError("근무 간 최소 휴식과 최대 연속 근무일 규칙을 등록하세요.")
    if data["historical_assignments"]:
        raise ValidationError("팀장 엔진은 선택 기간 밖의 확정 배정 및 이전 근무 이력을 아직 계산할 수 없습니다.")
    if any(d["minimum_staff"] != d["target_staff"] or any(d["skill_requirements"].values()) for d in data["demands"]):
        raise ValidationError("팀장 엔진은 최소·목표 인원이 같은 수요와 자격 제한이 없는 수요를 지원합니다.")
    if data["preferences"] or any(p["request_type"] != "unavailable_day" for p in data["unavailable"]):
        raise ValidationError("팀장 엔진 연동은 종일 근무 불가 요청을 지원합니다.")
    first, last = data["start_date"], data["end_date"]
    start = date.fromisoformat(first)
    span = (date.fromisoformat(last) - start).days + 1
    if span > 31:
        raise ValidationError("한 번에 최대 31일까지 계산할 수 있습니다.")
    days = [start + timedelta(days=index) for index in range(span)]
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
        employees.append({
            "emp_id": str(employee["id"]), "role": "STAFF",
            "max_weekly_minutes": applicable[0]["weekly_minutes"],
        })
    codes = {s["id"]: s["code"] for s in data["shifts"]}
    shifts = []
    for shift in data["shifts"]:
        start_time, end_time = shift["start_time"], shift["end_time"]
        start_hour, start_minute, start_second = start_time.split(":")
        end_hour, end_minute, end_second = end_time.split(":")
        if float(start_second) or float(end_second):
            raise ValidationError("교대 시각은 분 단위로 등록하세요.")
        shifts.append({
            "code": shift["code"],
            "start_minute": int(start_hour) * 60 + int(start_minute),
            "end_minute": int(end_hour) * 60 + int(end_minute),
            "break_minutes": shift["break_minutes"],
        })
    return {
        "mode": "GENERATE",
        "law_version": {
            "id": ",".join(str(row["id"]) for row in data["law_versions"]) or "web-demo",
            "confirmed": False,
        },
        "horizon": {"start_date": first, "end_date": last},
        "rules": rules,
        "employees": employees,
        "shifts": shifts,
        "demands": [
            {"date": d["work_date"], "shift_code": codes[d["shift_id"]], "required_count": d["minimum_staff"]}
            for d in data["demands"]
        ],
        "availability": list(available_windows(
            employees, days, data["unavailable"], data["approved_leave"]
        )),
        "fixed_assignments": [
            {"emp_id": str(a["employee_id"]), "date": a["work_date"], "shift_code": codes[a["shift_id"]], "is_locked": True}
            for a in data["fixed_assignments"]
        ],
        "time_limit_seconds": data["time_limit_seconds"],
    }


def engine_diagnostics(data, raw, shift_ids):
    demands = {
        (row["work_date"], row["shift_id"]): row["minimum_staff"]
        for row in data["demands"]
    }
    shortages = []
    seen = set()
    for row in raw.get("shortages", []):
        day, shift_id = row["date"], shift_ids[row["shift_code"]]
        key = day, shift_id
        required, assigned, missing = (
            row["required_count"], row["assigned_count"], row["missing_count"],
        )
        if (
            key in seen or key not in demands
            or any(type(count) is not int or count < 0 for count in (required, assigned, missing))
            or required != demands[key] or not 0 < missing == required - assigned
            or row.get("missing_role")
        ):
            raise ValueError("Invalid engine shortage")
        seen.add(key)
        shortages.append({
            "work_date": day, "shift_id": shift_id,
            "required": required, "assigned": assigned, "missing": missing,
        })
    suggestion = raw.get("suggestion")
    if suggestion is None:
        return {"shortages": shortages}
    if raw["status"] != "INFEASIBLE" or suggestion["status"] not in ("OPTIMAL", "FEASIBLE"):
        raise ValueError("Invalid engine suggestion")
    counts = {}
    for field in ("released_assignments", "extra_assignments", "shift_adjustments"):
        items = suggestion.get(field, [])
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise ValueError("Invalid engine suggestion")
        counts[field] = len(items)
    return {"shortages": shortages, "suggestion_counts": counts}


def from_engine_response(data, raw, echo):
    """로컬 엔진에서 받은 배정 행을 업무 ID로 변환한다."""
    if not isinstance(raw, dict) or raw.get("mode") != "GENERATE" or raw.get("demo_only") is not True:
        raise ValueError("Unexpected engine mode")
    status = raw.get("status")
    assignments = raw["assignments"]
    conflicts = raw.get("conflicts", [])
    if (
        status not in ("OPTIMAL", "FEASIBLE", "UNKNOWN", "INFEASIBLE")
        or not isinstance(assignments, list) or not isinstance(conflicts, list)
        or not isinstance(raw.get("shortages", []), list)
        or (status in ("UNKNOWN", "INFEASIBLE") and assignments)
    ):
        raise ValueError("Invalid engine response")
    shift_ids = {s["code"]: s["id"] for s in data["shifts"]}
    staff = {str(e["id"]): e["id"] for e in data["employees"]}
    if any(not isinstance(c["message"], str) for c in conflicts):
        raise ValueError("Invalid engine conflicts")
    return dict(
        {key: data[key] for key in echo},
        mock=False,
        solver_run=True,
        solver_contract="engine",
        engine_diagnostics=engine_diagnostics(data, raw, shift_ids),
        status=status,
        assignments=[
            {"employee_id": staff[a["emp_id"]], "work_date": a["date"], "shift_id": shift_ids[a["shift_code"]]}
            for a in assignments
        ],
        conflicts=[c["message"] for c in conflicts],
        validation={"pass": status in ("OPTIMAL", "FEASIBLE")},
        proposals=[],
    )
