"""v4 기반 초안. 서버 변환과 법령·이력 검증 완료 전에는 운영을 닫아 둔다."""

import hashlib
import json
from datetime import date, timedelta

import requests
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from .common import Conflict
from .validators import validate_schedule
from .models import (
    AssignmentChange,
    CompanyPolicy,
    ConstraintRule,
    Employee,
    EmploymentContract,
    LawVersion,
    LeaveRequest,
    ScheduleVersion,
    ShiftAssignment,
    ShiftType,
    StaffingDemand,
    WorkPreference,
)


class BadResponse(APIException):
    status_code = 502
    default_detail = "계산 서버 응답 형식 또는 검증 결과가 올바르지 않습니다."


class Offline(APIException):
    status_code = 503
    default_detail = "계산 서버에 연결할 수 없습니다."


class TimedOut(APIException):
    status_code = 504
    default_detail = "계산 서버 응답 시간이 초과되었습니다."


def digest(data):
    return hashlib.sha256(
        json.dumps(
            data,
            cls=DjangoJSONEncoder,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def json_data(data):
    return json.loads(json.dumps(data, cls=DjangoJSONEncoder))


def rows(qs, *fields):
    return list(qs.order_by("id").values(*fields))


def assignment_rows(qs):
    return json_data(
        list(
            qs.order_by("employee_id", "work_date").values(
                "employee_id", "work_date", "shift_id"
            )
        )
    )


def minutes(t):
    return t.hour * 60 + t.minute


def duration(s):
    return (minutes(s.end_time) - minutes(s.start_time)) % 1440 - s.break_minutes


def families(shifts, rules):
    # v4 메타데이터가 같은 교대인지 대조한다. 코드 접두사로 추정하지 않는다.
    mapping = {}
    path = settings.BASE_DIR / "fixtures" / "shift_metadata.json"
    if settings.APP_MODE == "demo" and path.exists():
        meta = json.loads(path.read_text(encoding="utf-8"))
        for s in shifts:
            m = meta.get(str(s.id))
            if (
                m
                and m["w"] == s.workplace_id
                and m["start"] % 1440 == minutes(s.start_time)
                and m["end"] % 1440 == minutes(s.end_time)
                and m["minutes"] == duration(s)
                and s.break_start
                and m["break_start"] % 1440 == minutes(s.break_start)
            ):
                mapping[str(s.id)] = m["family"]
    for r in rules:
        if r["rule_type"] == "BREAK_COVERAGE":
            groups = r["parameters"].get("shift_families", {})
            if not isinstance(groups, dict):
                raise ValidationError("교대 그룹은 교대 ID별 객체여야 합니다.")
            mapping.update(groups)
    return mapping


def merge_history(automatic, manual, start, staff, shifts, contracts):
    # 같은 직원·날짜의 실적과 확정 예정표를 동시에 합산하지 않는다.
    if not isinstance(manual, list) or len(manual) > 7 * len(staff):
        raise ValidationError("이전 7일의 직원별 교대 목록을 확인하세요.")
    eligible = {e.pk for e in staff}
    types = {s.pk for s in shifts}
    used = {(a["employee_id"], a["work_date"]) for a in automatic}
    result = list(automatic)
    for row in manual:
        if not isinstance(row, dict) or set(row) != {
            "employee_id",
            "shift_id",
            "work_date",
        }:
            raise ValidationError("이력은 직원 번호, 교대 번호, 근무일만 입력하세요.")
        eid, sid, day = row["employee_id"], row["shift_id"], row["work_date"]
        try:
            when = date.fromisoformat(day)
        except (TypeError, ValueError) as exc:
            raise ValidationError("이력 날짜를 확인하세요.") from exc
        if (
            type(eid) is not int
            or type(sid) is not int
            or eid not in eligible
            or sid not in types
            or when.isoformat() != day
            or not start - timedelta(days=7) <= when < start
            or (eid, day) in used
            or not any(
                c.employee_id == eid
                and c.effective_from <= when
                and (c.effective_to is None or when <= c.effective_to)
                for c in contracts
            )
        ):
            raise ValidationError(
                "이력의 직원, 교대, 계약, 날짜 또는 중복을 확인하세요."
            )
        used.add((eid, day))
        result.append(row)
    return sorted(result, key=lambda r: (r["employee_id"], r["work_date"]))


def payload(schedule, revision, key, adj=None, proposal=None, manual=None):
    demo = settings.APP_MODE == "demo"
    if not demo:
        raise Conflict(
            "법령 최신성 및 근무 실적 이력 검증 연동 전에는 운영 계산이 차단됩니다."
        )
    w = schedule.workplace_id
    start, end = schedule.start_date, schedule.end_date
    if start.year < 1001 or end.year > 9998:
        raise ValidationError("이력 조회가 가능한 날짜를 입력하세요.")
    # 전후 주 경계와 장기 연속 근무 제한을 모두 포함한다.
    limits = ConstraintRule.objects.filter(
        workplace_id=w,
        status__in=["approved", "demo_only"],
        rule_type__in=["MAX_CONSECUTIVE_DAYS", "MIN_REST"],
    )
    span = 7
    for rule in limits:
        value = rule.parameters.get(
            "days" if rule.rule_type == "MAX_CONSECUTIVE_DAYS" else "minutes"
        )
        if type(value) is not int or value < 0:
            raise ValidationError("근무 이력 범위 규칙을 확인하세요.")
        span = max(
            span,
            value if rule.rule_type == "MAX_CONSECUTIVE_DAYS" else value // 1440 + 2,
        )
    if span > 365:
        raise ValidationError("1년이 넘는 이력 규칙은 지원하지 않습니다.")
    window = (start - timedelta(days=span), end + timedelta(days=span))
    staff = Employee.objects.filter(workplace_id=w, is_active=True)
    shifts = ShiftType.objects.filter(workplace_id=w)
    demands = StaffingDemand.objects.filter(
        workplace_id=w, work_date__range=(start, end)
    )
    contracts = EmploymentContract.objects.filter(employee__in=staff)
    requests_qs = WorkPreference.objects.filter(
        employee__in=staff, work_date__range=(start, end + timedelta(days=1))
    )
    leave = LeaveRequest.objects.filter(
        employee__in=staff,
        status="approved",
        start_at__date__lte=window[1],
        end_at__date__gte=window[0],
    )
    base = adj.base_version if adj else None
    if base:
        manual = base.metrics.get("manual_history", [])
    baseline = ShiftAssignment.objects.filter(version=base)
    history = ShiftAssignment.objects.filter(
        version__schedule__workplace_id=w,
        version__status="confirmed",
        work_date__range=window,
    ).exclude(version__schedule=schedule)
    if history.filter(work_date__range=(start, end)).exists():
        raise Conflict("다른 확정표 기간과 겹칩니다.")
    rules = rows(
        ConstraintRule.objects.filter(
            workplace_id=w, status__in=["approved", "demo_only"]
        ),
        "id",
        "workplace_id",
        "rule_type",
        "parameters",
        "priority",
        "relaxable",
        "status",
        "law_version_id",
        "company_policy_id",
    )
    policies = CompanyPolicy.objects.filter(workplace_id=w, effective_date__lte=end)
    law_ids = [r["law_version_id"] for r in rules if r["law_version_id"]]
    laws = LawVersion.objects.filter(pk__in=law_ids)
    if laws.filter(effective_date__gt=start).exists():
        raise Conflict("시행일이 기간 시작보다 늦은 법령은 구간별 검토가 필요합니다.")
    if (
        not shifts
        or not demands
        or not staff
        or staff.exclude(id__in=contracts.values("employee_id")).exists()
    ):
        raise ValidationError("교대, 수요, 활성 직원과 각 직원의 계약을 확인하세요.")
    prefs = rows(requests_qs)
    unavailable = [p for p in prefs if p["request_type"].startswith("unavailable")]
    event = {}
    mode = "GENERATE"
    if adj:
        event = dict(type=adj.event_type, parameters=adj.event_parameters)
        if adj.event_type != "initial":
            mode = "LEAVE_CHECK" if adj.event_type == "leave" else "REPAIR"
        if adj.event_type == "absence":
            unavailable.append(
                dict(
                    employee_id=adj.event_parameters["employee_id"],
                    work_date=adj.event_parameters["work_date"],
                    request_type="unavailable_day",
                    shift_id=None,
                    relaxable=False,
                )
            )
        if adj.event_type == "leave":
            if adj.event_parameters.get("review_pending"):
                # LEAVE_CHECK 가정 안에서 이 신청 하나만 고정한다. DB 상태는 대기로 유지한다.
                pending = LeaveRequest.objects.filter(
                    pk=adj.leave_request_id,
                    employee__in=staff,
                    status="pending",
                    start_at__date__lte=end + timedelta(days=1),
                    end_at__date__gte=start,
                )
                if not pending.exists():
                    raise Conflict("대기 중인 휴가를 다시 확인하세요.")
                leave = leave | pending
                event["parameters"] = {"pending_ids": [adj.leave_request_id]}
            if not leave.filter(
                pk=adj.leave_request_id,
                start_at__date__lte=end + timedelta(days=1),
                end_at__date__gte=start,
            ).exists():
                raise Conflict("이 기간에 해당하는 휴가가 필요합니다.")
            event["leave_request_id"] = adj.leave_request_id
    relaxed = proposal.metrics["relax_preference_ids"] if proposal else []
    accepted = []
    if proposal:
        accepted = rows(
            proposal.assignmentchange_set.all(),
            "employee_id",
            "work_date",
            "new_shift_id",
        )
        for change in accepted:
            change["shift_id"] = change.pop("new_shift_id")
    data = json_data(
        dict(
            schema_version="1-draft",
            workplace_id=w,
            revision=revision,
            schedule_id=schedule.id,
            base_version_id=base.id if base else None,
            mode=mode,
            demo_only=demo,
            timezone="Asia/Seoul",
            start_date=start,
            end_date=end,
            employees=rows(staff, "id", "workplace_id", "is_active", "skill_codes"),
            contracts=rows(contracts),
            shifts=rows(shifts),
            demands=rows(demands),
            preferences=[
                p
                for p in prefs
                if p["work_date"] <= end
                and p not in unavailable
                and p["id"] not in relaxed
            ],
            unavailable=unavailable,
            approved_leave=[
                dict(
                    id=l.id,
                    employee_id=l.employee_id,
                    start_at=timezone.localtime(l.start_at).isoformat(),
                    end_at=timezone.localtime(l.end_at).isoformat(),
                )
                for l in leave.order_by("id")
            ],
            baseline=assignment_rows(baseline),
            fixed_assignments=assignment_rows(baseline.filter(is_locked=True)),
            verified_rules=rules,
            law_versions=[
                dict(
                    id=l.id,
                    external_law_id=l.external_law_id,
                    article_number=l.article_number,
                    effective_date=l.effective_date,
                    content_hash=digest(l.content),
                )
                for l in laws.order_by("id")
            ],
            company_policies=[
                dict(
                    id=p.id,
                    version=p.version,
                    effective_date=p.effective_date,
                    content_hash=digest(p.content),
                )
                for p in policies.order_by("id")
            ],
            historical_assignments=merge_history(
                assignment_rows(history),
                [] if manual is None else manual,
                start,
                staff,
                shifts,
                contracts,
            ),
            historical_work_minutes=[],
            history_complete=False,
            shift_families=families(shifts, rules),
            event=event,
            accepted_changes=accepted,
            relax_preference_ids=relaxed,
            time_limit_seconds=30 if len(staff) >= 100 else 10,
            operation="finalize" if proposal else ("calculate" if adj else "generate"),
        )
    )
    return dict(data, input_hash=digest(data), request_id=key)


ECHO = ("schema_version", "request_id", "workplace_id", "revision", "input_hash")
SUCCESS = ("FEASIBLE", "OPTIMAL")


def clock_minute(value):
    """"09:00:00" -> 540"""
    hour, minute = str(value).split(":")[:2]
    return int(hour) * 60 + int(minute)


def horizon_days(data):
    first = date.fromisoformat(data["start_date"])
    count = (date.fromisoformat(data["end_date"]) - first).days + 1
    return [(first + timedelta(days=i)).isoformat() for i in range(count)]


def engine_rules(data):
    """승인·시연 하드 규칙을 엔진 rules 로 옮긴다. 같은 종류가 여럿이면 가장 엄격한 값을 쓴다."""
    rules = {
        "approved": bool(data["verified_rules"])
        and all(r["status"] == "approved" for r in data["verified_rules"])
    }
    for rule in data["verified_rules"]:
        if rule["priority"] != "hard":
            continue
        args, kind = rule["parameters"], rule["rule_type"]
        if kind == "MIN_REST":
            rules["min_rest_minutes"] = max(
                rules.get("min_rest_minutes", 0), args["minutes"]
            )
        elif kind in ("MAX_CONSECUTIVE_DAYS", "DAILY_MAX", "WEEKLY_MAX"):
            key, value = {
                "MAX_CONSECUTIVE_DAYS": ("max_consecutive_days", args.get("days")),
                "DAILY_MAX": ("max_daily_minutes", args.get("minutes")),
                "WEEKLY_MAX": ("max_weekly_minutes", args.get("minutes")),
            }[kind]
            rules[key] = min(rules.get(key, value), value)
        elif kind == "BREAK_MIN":
            rules["break_tiers"] = [
                {"work_minutes": work, "break_minutes": args[name]}
                for work, name in ((240, "at_240_minutes"), (480, "at_480_minutes"))
                if args.get(name)
            ]
    return rules


def to_engine_request(data):
    """웹 계산 스냅샷 -> 엔진 SolveRequest. 엔진은 근무표 생성(GENERATE)만 지원한다."""
    if data["operation"] != "generate" or data["mode"] != "GENERATE":
        raise Conflict("실제 엔진은 아직 근무표 생성만 지원합니다. 조건 조율은 모의 모드에서 확인하세요.")
    if any(s["cross_midnight"] for s in data["shifts"]):
        raise ValidationError("실제 엔진은 자정을 넘는 교대를 지원하지 않습니다.")
    first, last = data["start_date"], data["end_date"]
    codes = {s["id"]: s["code"] for s in data["shifts"]}
    spans = {
        s["id"]: (clock_minute(s["start_time"]), clock_minute(s["end_time"]))
        for s in data["shifts"]
    }
    # 엔진 자격은 직원 1개·수요 1개다. 수요에 쓰이는 자격을 우선 고른다.
    needed = {k for d in data["demands"] for k, n in d["skill_requirements"].items() if n}
    caps = {}
    for c in data["contracts"]:
        if c["effective_from"] <= last and (c["effective_to"] or last) >= first:
            caps[c["employee_id"]] = min(
                caps.get(c["employee_id"], c["weekly_minutes"]), c["weekly_minutes"]
            )
    # 근무 불가·승인 휴가는 그날을 비우고, 교대 단위 불가는 그 교대 시간만 뺀다.
    blocked_days, blocked_spans, preferred = set(), {}, {}
    for u in data["unavailable"]:
        key = (u["employee_id"], u["work_date"])
        if u["request_type"] == "unavailable_shift" and u.get("shift_id"):
            blocked_spans.setdefault(key, []).append(spans[u["shift_id"]])
        else:
            blocked_days.add(key)
    for leave in data["approved_leave"]:
        for day in horizon_days(data):
            if leave["start_at"][:10] <= day <= leave["end_at"][:10]:
                blocked_days.add((leave["employee_id"], day))
    for p in data["preferences"]:
        if p["request_type"] == "prefer_shift" and p.get("shift_id"):
            preferred.setdefault((p["employee_id"], p["work_date"]), []).append(
                codes[p["shift_id"]]
            )
    availability = []
    for e in data["employees"]:
        for day in horizon_days(data):
            key = (e["id"], day)
            if key in blocked_days:
                continue
            windows = [(0, 1440)]
            for start, end in blocked_spans.get(key, []):
                windows = [
                    part
                    for a, b in windows
                    for part in ((a, min(b, start)), (max(a, end), b))
                    if part[0] < part[1]
                ]
            if windows:
                availability.append(
                    {
                        "emp_id": str(e["id"]),
                        "date": day,
                        "windows": [
                            {"start_minute": a, "end_minute": b} for a, b in windows
                        ],
                        "preferred_shift_codes": preferred.get(key, []),
                    }
                )
    return {
        "mode": "GENERATE",
        "law_version": {
            "id": ",".join(str(l["id"]) for l in data["law_versions"]) or "none",
            "confirmed": False,
        },
        "horizon": {"start_date": first, "end_date": last},
        "rules": engine_rules(data),
        "shifts": [
            {
                "code": s["code"],
                "start_minute": spans[s["id"]][0],
                "end_minute": spans[s["id"]][1],
                "break_minutes": s["break_minutes"],
            }
            for s in data["shifts"]
        ],
        "employees": [
            {
                "emp_id": str(e["id"]),
                "role": next((k for k in e["skill_codes"] if k in needed), "STAFF"),
                "max_weekly_minutes": caps.get(e["id"], 0),
            }
            for e in data["employees"]
        ],
        "demands": [
            {
                "date": d["work_date"],
                "shift_code": codes[d["shift_id"]],
                "required_count": d["target_staff"],
                "required_role": min(
                    (k for k, n in d["skill_requirements"].items() if n), default=""
                ),
            }
            for d in data["demands"]
        ],
        "availability": availability,
        "fixed_assignments": [
            {
                "date": a["work_date"],
                "emp_id": str(a["employee_id"]),
                "shift_code": codes[a["shift_id"]],
                "is_locked": True,
            }
            for a in data["fixed_assignments"]
        ],
        "time_limit_seconds": data["time_limit_seconds"],
    }


def from_engine_response(data, raw):
    """엔진 SolveResponse -> 웹 계산 결과. 성공 배정은 Django 검증기로 다시 확인한다."""
    if (
        not isinstance(raw, dict)
        or raw.get("status") not in (*SUCCESS, "UNKNOWN", "INFEASIBLE")
        or not isinstance(raw.get("assignments"), list)
    ):
        raise BadResponse()
    shift_ids = {s["code"]: s["id"] for s in data["shifts"]}
    staff = {str(e["id"]): e["id"] for e in data["employees"]}
    try:
        assignments = [
            dict(
                employee_id=staff[a["emp_id"]],
                work_date=a["date"],
                shift_id=shift_ids[a["shift_code"]],
            )
            for a in raw["assignments"]
        ]
        conflicts = [c["message"] for c in raw.get("conflicts", [])]
    except (KeyError, TypeError) as error:
        raise BadResponse() from error
    status = raw["status"]
    validation = {"pass": False}
    if status in SUCCESS:
        assignments.sort(key=lambda a: (a["employee_id"], a["work_date"]))
        check = validate_schedule(data, assignments)
        if not check["passed"]:
            raise BadResponse(
                "독립 검증 실패 · "
                + ", ".join(str(v["code"]) for v in check["violations"][:4])
            )
        validation = {"pass": True, "violations": []}
    else:
        assignments = []
    result = {k: data[k] for k in ECHO}
    result.update(
        mock=False,
        solver_run=True,
        status=status,
        assignments=assignments,
        conflicts=conflicts,
        validation=validation,
        proposals=[],
        engine=dict(
            demo_only=raw.get("demo_only"),
            objective=raw.get("objective"),
            shortages=raw.get("shortages", []),
            solve_time_ms=raw.get("solve_time_ms"),
        ),
    )
    return result


def valid_check(check):
    # 최상위 성공 여부와 개별 위반 목록이 서로 모순되면 저장하지 않는다.
    return (
        isinstance(check, dict)
        and check.get("pass") is True
        and check.get("violations", []) == []
        and check.get("errors", []) == []
    )


def solve(data):
    # 모의 모드 폐기: 항상 계산 서버 호출
    if not settings.AI_SERVER_URL or not settings.AI_INTERNAL_TOKEN:
        raise Offline()
    # draft: 웹 계약 초안 그대로 전송, engine: 팀장 FastAPI 엔진(engine/api/schemas.py) 형식으로 변환
    engine = settings.AI_CONTRACT == "engine"
    body = to_engine_request(data) if engine else data
    try:
        response = requests.post(
            settings.AI_SERVER_URL.rstrip("/") + "/internal/v1/solve",
            json=body,
            headers={"Authorization": "Bearer " + settings.AI_INTERNAL_TOKEN},
            timeout=(3, 45),
            allow_redirects=False,
        )
        if response.status_code != 200:
            raise BadResponse(f"계산 서버가 요청을 처리하지 못했습니다 ({response.status_code}).")
        raw = response.json()
    except requests.Timeout as error:
        raise TimedOut() from error
    except ValueError as error:
        raise BadResponse() from error
    except requests.RequestException as error:
        raise Offline() from error
    result = from_engine_response(data, raw) if engine else raw
    if (
        not isinstance(result, dict)
        or any(
            type(result.get(k)) is not type(data[k]) or result[k] != data[k]
            for k in ECHO
        )
        or result.get("mock") is not settings.AI_MOCK
        or result.get("solver_run") is not (not settings.AI_MOCK)
        or result.get("status") not in (*SUCCESS, "UNKNOWN", "INFEASIBLE")
        or not isinstance(result.get("assignments"), list)
        or not isinstance(result.get("conflicts", []), list)
        or not isinstance(result.get("validation"), dict)
        or (result["status"] in SUCCESS and not valid_check(result["validation"]))
        or (result["status"] not in SUCCESS and result["assignments"])
    ):
        raise BadResponse()
    try:
        digest(result)
    except (TypeError, ValueError) as error:
        raise BadResponse() from error
    return result
