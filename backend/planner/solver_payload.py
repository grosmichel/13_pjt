"""계산 입력(payload) 구성과 엔진 호출. 법령·이력 검증 연동 전에는 운영(production) 계산을 닫아 둔다."""

import hashlib
import json
from datetime import date, timedelta

import requests
from django.db.models import Q
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from .common import Conflict, leave_date_window
from .engine_adapter import (
    from_engine_response,
    from_review_response,
    loopback_engine,
    to_engine_request,
    to_review_request,
)
from .models import (
    AvailabilityPattern,
    CompanyPolicy,
    ConstraintRule,
    Employee,
    EmploymentContract,
    LawVersion,
    LeaveRequest,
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


class UnsupportedOperation(BadResponse):
    default_code = "ai_unsupported"
    default_detail = "연결된 계산 서버가 이 계산 기능을 아직 지원하지 않습니다."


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


def families(rules):
    """BREAK_COVERAGE 규칙의 shift_families(교대 ID -> 근무군)를 모은다. 코드 접두사로 추정하지 않는다."""
    mapping = {}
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


def confirmed_assignments(schedule, first_day, last_day):
    return ShiftAssignment.objects.filter(
        version__schedule__workplace_id=schedule.workplace_id,
        version__status="confirmed",
        work_date__range=(first_day, last_day),
    ).exclude(version__schedule=schedule)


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
    # 전날 시작해 자정을 넘는 패턴도 첫날 가능 시간에 들어가므로 하루 앞부터 읽는다.
    patterns = AvailabilityPattern.objects.filter(
        employee__in=staff, effective_from__lte=end
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=start - timedelta(days=1)))
    leave = LeaveRequest.objects.filter(
        employee__in=staff,
        status="approved",
        **leave_date_window(*window),
    )
    base = adj.base_version if adj else None
    if base:
        manual = base.metrics.get("manual_history", [])
    baseline = ShiftAssignment.objects.filter(version=base)
    history = confirmed_assignments(schedule, *window)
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
                    **leave_date_window(start, end + timedelta(days=1)),
                )
                if not pending.exists():
                    raise Conflict("대기 중인 휴가를 다시 확인하세요.")
                leave = leave | pending
                event["parameters"] = {"pending_ids": [adj.leave_request_id]}
            if not leave.filter(
                pk=adj.leave_request_id,
                **leave_date_window(start, end + timedelta(days=1)),
            ).exists():
                raise Conflict("이 기간에 해당하는 휴가가 필요합니다.")
            event["leave_request_id"] = adj.leave_request_id
    relaxed = proposal.metrics["relax_preference_ids"] if proposal else []
    accepted = []
    if proposal:
        # 동의받은 휴가 조정은 확정 재계산에서 취소된 것으로 본다. 실제 취소는 확정과 함께 한다.
        leave = leave.exclude(pk__in=proposal.metrics.get("leave_request_ids", []))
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
            availability_patterns=rows(patterns.order_by("id")),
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
            shift_families=families(rules),
            event=event,
            accepted_changes=accepted,
            relax_preference_ids=relaxed,
            time_limit_seconds=30 if len(staff) >= 100 else 10,
            operation="finalize" if proposal else ("calculate" if adj else "generate"),
            # 확정 재계산은 동의받은 대안 전체를 잠가 같은 결과인지 다시 검증한다.
            **({"target_assignments": proposal.metrics["assignments"]} if proposal else {}),
        )
    )
    return dict(data, input_hash=digest(data), request_id=key)


ECHO = ("schema_version", "request_id", "workplace_id", "revision", "input_hash")
SUCCESS = ("FEASIBLE", "OPTIMAL")


def valid_check(check):
    # 최상위 성공 여부와 개별 위반 목록이 서로 모순되면 저장하지 않는다.
    return (
        isinstance(check, dict)
        and check.get("pass") is True
        and check.get("violations", []) == []
        and check.get("errors", []) == []
    )


def solve(data):
    """팀장 엔진(동일 장비 루프백)으로 계산한다. 트랜잭션 밖에서만 호출한다."""
    if not settings.AI_SERVER_URL:
        raise Offline()
    if not loopback_engine(settings.AI_SERVER_URL):
        raise Offline("팀장 엔진은 동일 장비의 루프백 주소에서 실행하세요.")
    body = to_engine_request(data)
    url = settings.AI_SERVER_URL.rstrip("/") + "/internal/v1/solve"
    try:
        # 루프백 전용 엔진 요청이 시스템 HTTP 프록시를 거치지 않도록 한다.
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(url, json=body, timeout=(3, 45), allow_redirects=False)
        if response.status_code == 501:
            raise UnsupportedOperation()
        if response.status_code != 200:
            raise BadResponse()
        result = from_engine_response(data, response.json(), ECHO)
    except requests.Timeout as error:
        raise TimedOut() from error
    except (ValueError, KeyError, TypeError) as error:
        raise BadResponse() from error
    except requests.RequestException as error:
        raise Offline() from error
    if (
        not isinstance(result, dict)
        or any(
            type(result.get(k)) is not type(data[k]) or result[k] != data[k]
            for k in ECHO
        )
        or result.get("solver_run") is not True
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


class ReviewOffline(APIException):
    status_code = 503
    default_detail = "AI 검토를 사용할 수 없습니다. 엔진 서버와 GMS 키 설정을 확인하세요."


def review(data, rows, failure=None):
    """저장된 근무표를 엔진의 LLM 검토(GMS)로 보낸다. 트랜잭션 밖에서만 호출한다."""
    if not loopback_engine(settings.AI_SERVER_URL):
        raise ReviewOffline("AI 검토는 동일 장비의 루프백 주소에서 실행하는 팀장 엔진이 필요합니다.")
    body = to_review_request(data, rows, failure)
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(
                settings.AI_SERVER_URL.rstrip("/") + "/internal/v1/review",
                json=body, timeout=(3, 120), allow_redirects=False,
            )
        if response.status_code == 503:
            raise ReviewOffline(response.json().get("detail") or None)
        if response.status_code != 200:
            raise BadResponse()
        return from_review_response(response.json())
    except requests.Timeout as error:
        raise TimedOut() from error
    except (ValueError, KeyError, TypeError) as error:
        raise BadResponse() from error
    except requests.RequestException as error:
        raise ReviewOffline() from error
