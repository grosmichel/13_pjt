"""v4 기반 초안. 서버 변환과 법령·이력 검증 완료 전에는 운영을 닫아 둔다."""

import hashlib
import json
from datetime import date, timedelta

import requests
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from .common import Conflict, leave_date_window, version_for_work_date
from .engine_adapter import (
    from_engine_response,
    from_review_response,
    loopback_engine,
    to_engine_request,
    to_review_request,
)
from .models import (
    AvailabilityPattern,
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


def confirmed_assignments(schedule, first_day, last_day):
    confirmed = ScheduleVersion.objects.filter(
        schedule__workplace_id=schedule.workplace_id, status="confirmed",
    )
    return ShiftAssignment.objects.filter(
        version_id=version_for_work_date(confirmed),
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
    candidates = ConstraintRule.objects.filter(workplace_id=w, status__in=["approved", "demo_only"])
    if candidates.filter(company_policy__end_date__gte=start, company_policy__end_date__lt=end).exists():
        raise Conflict("기간 중 회사 규정이 종료됩니다. 종료일 전후로 근무표 기간을 나누세요.")
    rules = rows(
        candidates.exclude(company_policy__end_date__lt=start),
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
    policies = CompanyPolicy.objects.filter(workplace_id=w, effective_date__lte=end).filter(
        Q(end_date__isnull=True) | Q(end_date__gte=start)
    )
    law_ids = [r["law_version_id"] for r in rules if r["law_version_id"]]
    if law_ids:
        from lawreview.services import verify_workplace_rule

        for rule in rules:
            if rule["law_version_id"]:
                verify_workplace_rule(rule["rule_type"], rule["parameters"], rule["law_version_id"], start, end)
    laws = LawVersion.objects.filter(pk__in=law_ids)
    if laws.filter(effective_date__gt=start).exists():
        raise Conflict("시행일이 기간 시작보다 늦은 법령은 구간별 검토가 필요합니다.")
    for article in laws:
        if LawVersion.objects.filter(
            external_law_id=article.external_law_id, article_number=article.article_number,
            effective_date__gt=article.effective_date, effective_date__lte=end,
        ).exists():
            raise Conflict("근무 기간의 법령 개정으로 기존 제약 규칙을 다시 검토해야 합니다.")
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
            availability_patterns=rows(
                AvailabilityPattern.objects.filter(employee__in=staff, effective_from__lte=end)
                .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=start - timedelta(days=1)))
                .order_by("id"),
                "employee_id", "weekday", "start_time", "end_time", "effective_from", "effective_to",
            ),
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
            **({"target_assignments": proposal.metrics["assignments"]} if proposal else {}),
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


def mock_response(data):
    """계산기는 없다. 최초 실패와 v4 가상 기준표 재생만 지원한다."""
    result = {k: data[k] for k in ECHO}
    result.update(
        mock=True,
        solver_run=False,
        status="INFEASIBLE",
        assignments=[],
        conflicts=["시연용 가상 충돌입니다. 실제 불가능 판정이 아닙니다."],
        validation={"pass": False},
        proposals=[],
    )
    if data["operation"] == "generate":
        return result
    seed = ScheduleVersion.objects.filter(
        schedule_id=data["schedule_id"],
        solver_status="NOT_RUN",
        input_snapshot__data_origin="synthetic",
    ).first()
    if not seed:
        raise Conflict("v4 가상 원안이 없어 모의 계산을 진행할 수 없습니다.")
    rows_seed = assignment_rows(seed.shiftassignment_set.all())
    event = data["event"]
    if event["type"] != "initial":
        # 입력 사례와 일치하는 기존 합성 교환만 재생한다. 새 배정을 탐색하지 않는다.
        if event["type"] == "leave":
            leave = next(
                l
                for l in data["approved_leave"]
                if l["id"] == event["leave_request_id"]
            )
            employee_id, day = leave["employee_id"], leave["start_at"][:10]
        elif event["type"] == "absence":
            employee_id, day = (
                event["parameters"]["employee_id"],
                event["parameters"]["work_date"],
            )
        else:
            raise Conflict("모의 재생은 최초 실패, 결근 또는 휴가만 지원합니다.")
        source = AssignmentChange.objects.filter(
            proposal__request__base_version=seed,
            proposal__solver_status="NOT_RUN",
            employee_id=employee_id,
            work_date=day,
            new_shift_id=None,
        ).first()
        if not source or data["baseline"] != rows_seed:
            raise Conflict(
                "동일한 v4 교환 예시가 없습니다. 실제 계산 서버가 필요합니다."
            )
        indexed = {(r["employee_id"], r["work_date"]): r for r in rows_seed}
        for change in source.proposal.assignmentchange_set.all():
            key = change.employee_id, change.work_date.isoformat()
            if indexed.get(key, {}).get("shift_id") != change.old_shift_id:
                raise Conflict("예시 교환 전 배정이 다릅니다.")
            if change.new_shift_id is None:
                del indexed[key]
            else:
                indexed[key] = dict(
                    employee_id=key[0], work_date=key[1], shift_id=change.new_shift_id
                )
        rows_seed = list(indexed.values())
    result.update(status="FEASIBLE", conflicts=[], validation={"pass": True})
    if data["operation"] == "finalize":
        result.update(
            assignments=rows_seed, relax_preference_ids=data["relax_preference_ids"]
        )
    elif event["type"] != "initial":
        result["proposals"] = [
            dict(
                assignments=rows_seed,
                relax_preference_ids=[],
                explanation="v4 가상 교환안 재생 · 실제 최적화 결과가 아닙니다.",
            )
        ]
    else:
        options = [p for p in data["preferences"] if p["relaxable"]][:2]
        result["proposals"] = [
            dict(
                assignments=rows_seed,
                relax_preference_ids=[p["id"]],
                explanation=f"모의 비교 · 선호 요청 #{p['id']} 제외, 합성 기준표 재생",
            )
            for p in options
        ]
    return result


def valid_check(check):
    # 최상위 성공 여부와 개별 위반 목록이 서로 모순되면 저장하지 않는다.
    return (
        isinstance(check, dict)
        and check.get("pass") is True
        and check.get("violations", []) == []
        and check.get("errors", []) == []
    )


def review_engine_schedule(data, assignments, failure=None):
    url = settings.AI_SERVER_URL
    if settings.AI_MOCK or settings.AI_CONTRACT != "engine" or not url or not loopback_engine(url):
        raise Offline("근무표 검토에는 로컬 팀장 엔진 연결이 필요합니다.")
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(
                url.rstrip("/") + "/internal/v1/review",
                json=to_review_request(data, assignments, failure),
                timeout=(3, 90),
                allow_redirects=False,
            )
        if response.status_code == 503:
            raise Offline("엔진의 GMS 근무표 검토를 사용할 수 없습니다.")
        if response.status_code != 200:
            raise BadResponse()
        return from_review_response(response.json())
    except requests.Timeout as error:
        raise TimedOut() from error
    except requests.RequestException as error:
        raise Offline() from error
    except (ValueError, KeyError, TypeError) as error:
        raise BadResponse() from error


def solve(data):
    if settings.AI_MOCK:
        result = mock_response(data)
    else:
        engine = settings.AI_CONTRACT == "engine"
        if not settings.AI_SERVER_URL or (not engine and not settings.AI_INTERNAL_TOKEN):
            raise Offline()
        if engine and not loopback_engine(settings.AI_SERVER_URL):
            raise Offline("팀장 엔진은 동일 장비의 루프백 주소에서 실행하세요.")
        body = to_engine_request(data) if engine else data
        url = settings.AI_SERVER_URL.rstrip("/") + "/internal/v1/solve"
        try:
            if engine:
                # 루프백 전용 엔진 요청이 시스템 HTTP 프록시를 거치지 않도록 한다.
                with requests.Session() as session:
                    session.trust_env = False
                    response = session.post(url, json=body, timeout=(3, 45), allow_redirects=False)
            else:
                response = requests.post(
                    url, json=body,
                    headers={"Authorization": "Bearer " + settings.AI_INTERNAL_TOKEN},
                    timeout=(3, 45), allow_redirects=False,
                )
            if response.status_code == 501:
                raise UnsupportedOperation()
            if response.status_code != 200:
                raise BadResponse()
            result = response.json()
            if engine:
                result = from_engine_response(data, result, ECHO)
            elif isinstance(result, dict):
                result.pop("solver_contract", None)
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
