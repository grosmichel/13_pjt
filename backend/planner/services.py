"""휴가 신청 시간과 장부 처리. 일반 승인과 조율 확정이 같은 검사를 사용한다."""

import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, time, timedelta
from urllib.parse import unquote, urlencode

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from engine.rules.catalog import HARD_RULES, editable, int_params
from .common import Conflict, bump, version_for_work_date
from .models import (
    CompanyPolicy,
    ConstraintRule,
    EmploymentContract,
    Holiday,
    LawRule,
    LeaveGrant,
    LeaveReview,
    LeaveRequest,
    LeaveTransaction,
    ScheduleVersion,
    ShiftAssignment,
    StaffingDemand,
    Workplace,
)
from .validators import work_intervals


def remaining(grant):
    return grant.granted_minutes + sum(
        row.amount_minutes for row in grant.leavetransaction_set.all()
    )


def overlapping(employee, start, end):
    return LeaveRequest.objects.filter(
        employee=employee,
        status__in=["pending", "approved"],
        start_at__lt=end,
        end_at__gt=start,
    )


class MissingSchedule(Conflict):
    pass


def planned_assignments(employee, start, end):
    # 승인 근거는 확정 배정만 사용한다. 실험 DB에서는 v4 합성 기준표를 별도 표시한다.
    dates = (timezone.localdate(start) - timedelta(days=1), timezone.localdate(end))
    versions = ScheduleVersion.objects.filter(
        schedule__workplace_id=employee.workplace_id,
        schedule__start_date__lte=dates[1],
        schedule__end_date__gte=dates[0],
    )
    confirmed = versions.filter(status="confirmed")
    # 확정표가 없는 기간은 가상 기준표(v4 원안)를 근무 예정으로 본다.
    selected = confirmed | versions.filter(
        status="draft",
        solver_status="NOT_RUN",
        input_snapshot__data_origin="synthetic",
    ).exclude(schedule_id__in=confirmed.values("schedule_id"))
    # 하루만 배정된 표를 근거로 미계획 기간 전체를 승인하는 경우를 막는다.
    cursor = timezone.localtime(start)
    for first_day, last_day in selected.order_by("schedule__start_date").values_list(
        "schedule__start_date", "schedule__end_date"
    ):
        if first_day > cursor.date():
            break
        until = datetime.combine(last_day + timedelta(days=1), time.min, cursor.tzinfo)
        if until > cursor:
            cursor = until
    rows = (
        ShiftAssignment.objects.filter(
            employee=employee,
            shift__workplace_id=employee.workplace_id,
            work_date__range=dates,
            version_id=version_for_work_date(selected),
        )
        .select_related("version", "shift")
        .order_by("work_date", "id")
    )
    if end > cursor:
        # 마지막 날에 시작한 야간 교대의 퇴근 시각까지는 표가 다음 날로 이어진다.
        for assignment in rows:
            if assignment.shift.cross_midnight:
                left = datetime.combine(
                    assignment.work_date, assignment.shift.start_time, cursor.tzinfo
                )
                right = datetime.combine(
                    assignment.work_date + timedelta(days=1),
                    assignment.shift.end_time,
                    cursor.tzinfo,
                )
                if left <= cursor < right:
                    cursor = right
        if end > cursor:
            raise MissingSchedule("신청 전체 기간의 예정 근무표를 먼저 확인하세요.")
    return rows


def paid_minutes(employee, start, end):
    return interval_minutes(planned_assignments(employee, start, end), start, end)


def interval_minutes(rows, start, end):
    # 자정에 연차가 만료될 수 있어 실제 사용일에 따라 분을 나눈다.
    minutes = Counter()
    affected = []
    last_end = None
    for row in rows:
        try:
            intervals = work_intervals(row.shift, row.work_date)
        except ValueError as exc:
            raise Conflict("교대 시간을 먼저 검토하세요.") from exc
        for left, right in intervals:
            cursor = timezone.localtime(max(left, start))
            stop = min(right, end)
            if cursor >= stop:
                continue
            if last_end and cursor < last_end:
                raise Conflict("예정 근무가 중복되어 연차를 계산할 수 없습니다.")
            last_end = stop
            if not affected or affected[-1] != row:
                affected.append(row)
            while cursor < stop:
                midnight = datetime.combine(
                    cursor.date() + timedelta(days=1), time.min, cursor.tzinfo
                )
                boundary = min(midnight, stop)
                minutes[cursor.date()] += int((boundary - cursor).total_seconds() // 60)
                cursor = boundary
    return minutes, affected


def verify_basis(employee, minutes):
    if not minutes:
        raise Conflict("근무시간 산정 근거가 없습니다. 예정 근무와 휴게를 검토하세요.")
    contracts = list(
        EmploymentContract.objects.filter(employee=employee, weekly_minutes__gt=0)
    )
    for day in minutes:
        if (
            sum(
                c.effective_from <= day and (c.effective_to or day) >= day
                for c in contracts
            )
            != 1
        ):
            raise Conflict("사용일의 유효한 근로계약을 확인하세요.")


def allocate(leave, minutes, grants):
    if LeaveTransaction.objects.filter(request=leave).exists():
        raise Conflict("이미 사용 내역이 있는 신청입니다.")
    available = {g.pk: remaining(g) for g in grants}
    spending = Counter()
    for day, need in sorted(minutes.items()):
        for grant in grants:
            if not grant.granted_date <= day <= grant.expiry_date:
                continue
            if not 0 <= available[grant.pk] <= grant.granted_minutes:
                raise Conflict("연차 장부에 오류가 있습니다.")
            take = min(need, available[grant.pk])
            if take:
                spending[grant.pk] += take
                available[grant.pk] -= take
                need -= take
            if not need:
                break
        if need:
            raise Conflict(f"{day} 기준 사용 가능한 연차가 {need}분 부족합니다.")
    for key, amount in spending.items():
        LeaveTransaction.objects.create(
            grant_id=key, request=leave, amount_minutes=-amount, transaction_type="use"
        )


def restore(leave, grants):
    entries = list(LeaveTransaction.objects.select_for_update().filter(request=leave))
    balances = {grant.pk: remaining(grant) for grant in grants}
    if sum(row.amount_minutes for row in entries) != -leave.requested_minutes:
        raise Conflict("사용 내역 합계가 신청 시간과 다릅니다.")
    for row in entries:
        if (
            row.transaction_type != "use"
            or row.amount_minutes >= 0
            or row.grant_id not in balances
        ):
            raise Conflict("사용 기록이 유효하지 않습니다.")
        balances[row.grant_id] -= row.amount_minutes
        LeaveTransaction.objects.create(
            request=leave,
            grant_id=row.grant_id,
            transaction_type="restore",
            amount_minutes=-row.amount_minutes,
        )
    if any(not 0 <= balances[g.pk] <= g.granted_minutes for g in grants):
        raise Conflict("복구 후 잔여량이 유효하지 않습니다.")


def verify_leave_ledger(leave):
    # 승인 단계에서 이미 차감했다. 확정 단계는 장부만 검증하며 재차감하지 않는다.
    entries = list(
        LeaveTransaction.objects.select_for_update()
        .filter(request=leave)
        .select_related("grant")
    )
    if any(
        not 0 <= remaining(grant) <= grant.granted_minutes
        for grant in locked_grants(leave.employee)
    ):
        raise Conflict("연차 잔여량이 유효하지 않습니다.")
    if (
        not entries
        or any(
            row.transaction_type != "use"
            or row.amount_minutes >= 0
            or row.grant.employee_id != leave.employee_id
            for row in entries
        )
        or sum(row.amount_minutes for row in entries) != -leave.requested_minutes
    ):
        raise Conflict("승인 휴가의 차감 기록이 일치하지 않습니다.")


def locked_grants(employee):
    return list(
        LeaveGrant.objects.select_for_update()
        .filter(employee=employee)
        .prefetch_related("leavetransaction_set")
        .order_by("expiry_date", "id")
    )


def estimate_minutes(employee, start, end, shifts):
    # 근무표가 전혀 없을 때만 등록된 수요에서 근로분을 추정한다. 배정 행은 만들지 않는다.
    first = timezone.localdate(start)
    last = timezone.localdate(end - timedelta(microseconds=1))
    dates = [r["work_date"] for r in shifts]
    if (
        len(set(dates)) != len(dates)
        or min(dates) < first - timedelta(days=1)
        or max(dates) > last
    ):
        raise ValidationError("신청 구간의 날짜별 교대는 한 개씩만 지정하세요.")
    versions = ScheduleVersion.objects.filter(
        schedule__workplace_id=employee.workplace_id,
        schedule__start_date__lte=last,
        schedule__end_date__gte=min(first, min(dates)),
    )
    if versions.filter(status="confirmed").exists() or versions.filter(
        status="draft",
        solver_status="NOT_RUN",
        input_snapshot__data_origin="synthetic",
    ).exists():
        raise Conflict("이미 예정표가 있는 기간입니다. 기간을 분리해 신청하세요.")
    eligible = StaffingDemand.objects.filter(
        workplace_id=employee.workplace_id,
        shift__workplace_id=employee.workplace_id,
        work_date__in=dates,
        target_staff__gt=0,
    ).select_related("shift")
    lookup = {(d.work_date, d.shift_id): d for d in eligible}
    rows = [lookup.get((r["work_date"], r["shift_id"])) for r in shifts]
    if any(r is None for r in rows):
        raise ValidationError("해당 날짜와 교대에 등록된 인력 수요가 없습니다.")
    minutes, affected = interval_minutes(
        sorted(rows, key=lambda r: r.work_date), start, end
    )
    if len(affected) != len(rows):
        raise ValidationError("신청과 근로 시간이 겹치는 교대만 지정하세요.")
    return minutes


def daily_minutes(minutes):
    return {day.isoformat(): amount for day, amount in minutes.items()}


def approve_and_charge(leave, minutes, affected, grants):
    verify_basis(leave.employee, minutes)
    if (
        leave.status != "pending"
        or not leave.employee.is_active
        or leave.leave_type != "annual"
    ):
        raise Conflict("대기 상태, 활성 직원과 연차 유형을 확인하세요.")
    estimate = leave.leavereview_set.filter(stage="estimate").first()
    if estimate:
        planned = [
            {"work_date": row.work_date.isoformat(), "shift_id": row.shift_id}
            for row in affected
        ]
        expected = sorted(
            estimate.analysis_result["shifts"], key=lambda row: row["work_date"]
        )
        if (
            any(row.version.status != "confirmed" for row in affected)
            or expected != planned
            or estimate.analysis_result.get("daily_minutes") != daily_minutes(minutes)
        ):
            raise Conflict(
                "확정표의 교대와 날짜별 근로분이 사전 신청 근거와 일치해야 합니다."
            )
    if sum(minutes.values()) != leave.requested_minutes:
        raise Conflict("예정 근무시간이 변경되었습니다. 반려 후 다시 신청하세요.")
    if (
        overlapping(leave.employee, leave.start_at, leave.end_at)
        .exclude(pk=leave.pk)
        .exists()
    ):
        raise Conflict("다른 휴가와 겹칩니다.")
    allocate(leave, minutes, grants)
    leave.status = "approved"
    leave.save(update_fields=["status"])


@transaction.atomic
def approve_with_adjustment(adjustment, reviewer, revision, ticket):
    # 외부 재계산 및 전원 동의 확인 후 상위 확정 트랜잭션 안에서만 호출한다.
    leave = (
        LeaveRequest.objects.select_for_update()
        .select_related("employee")
        .get(
            pk=adjustment.leave_request_id,
            employee__workplace_id=adjustment.base_version.schedule.workplace_id,
        )
    )
    minutes, affected = paid_minutes(leave.employee, leave.start_at, leave.end_at)
    if {r.version_id for r in affected} != {
        adjustment.base_version_id
    } or adjustment.base_version.status != "confirmed":
        raise Conflict("단일 확정표에 해당하는 휴가만 함께 승인할 수 있습니다.")
    approve_and_charge(leave, minutes, affected, locked_grants(leave.employee))
    LeaveReview.objects.create(
        request=leave,
        reviewer=reviewer,
        stage="approve",
        recommendation="MANUAL_REVIEW",
        reason="대안 확정과 함께 승인",
        input_revision=revision,
        analysis_result={
            "adjustment_id": adjustment.pk,
            "receipt": ticket,
            "daily_minutes": daily_minutes(minutes),
        },
    )


def cancel_for_adjustment(adjustment, proposal, reviewer, revision, ticket):
    """동의와 재계산을 확인한 확정 트랜잭션에서 승인 휴가의 차감을 복구한다."""
    ids = proposal.metrics["leave_request_ids"]
    leaves = list(
        LeaveRequest.objects.select_for_update().select_related("employee")
        .filter(pk__in=ids, employee__workplace_id=adjustment.base_version.schedule.workplace_id)
        .order_by("id")
    )
    if len(leaves) != len(ids) or any(leave.status != "approved" for leave in leaves):
        raise Conflict("조정할 휴가의 상태가 바뀌었습니다. 다시 계산하세요.")
    for leave in leaves:
        restore(leave, locked_grants(leave.employee))
        leave.status = "cancelled"
        leave.save(update_fields=["status"])
        LeaveReview.objects.create(
            request=leave,
            reviewer=reviewer,
            stage="cancel",
            recommendation="MANUAL_REVIEW",
            reason="직원이 동의한 근무표 조율로 휴가 취소 및 연차 복구",
            input_revision=revision,
            analysis_result={"adjustment_id": adjustment.pk, "proposal_id": proposal.pk, "receipt": ticket},
        )


# ---------------------------------------------------------------- 법령·사내 규정 규칙
# 규칙 종류와 매개변수 형식은 engine/rules/catalog.py 에서만 정의한다.
# 법령 규칙(LawRule)은 전 사업장 공통, 사내 규정 규칙(ConstraintRule)은 사업장별이다.
# 값을 바꾸면 현재 값을 덮어쓰고, 영향받는 사업장의 변경 번호(revision)를 올려 이전 입력으로 만든 초안을 무효로 한다.


def law_rule_rows(workplace_id):
    """해당 사업장의 계산 입력에 사용할 법령 규칙."""
    return [
        {
            "id": f"law-{rule.pk}",
            "scope": "law",
            "workplace_id": workplace_id,
            "rule_type": rule.rule_type,
            "parameters": rule.parameters,
            "priority": "hard",
            "relaxable": False,
            "status": "approved",
            "law_version_id": None,
            "company_policy_id": None,
            "approved_by_id": rule.updated_by_id,
        }
        for rule in LawRule.objects.filter(
            workplace_id=workplace_id
        ).order_by("rule_type")
    ]

def law_parameters(kind, parameters):
    spec = HARD_RULES.get(kind)
    if not spec or not spec.get("law_params"):
        raise ValidationError({"rule_type": "법령 규칙으로 둘 수 없는 종류입니다."})
    if not isinstance(parameters, dict) or set(parameters) != set(spec["law_params"]):
        raise ValidationError({"parameters": "법령 규칙의 입력 항목을 확인하세요."})
    for key, minimum, maximum in int_params(kind):
        if key not in parameters:
            continue
        value = parameters[key]
        if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
            raise ValidationError({"parameters": f"{key}의 정수 범위를 확인하세요."})
    return dict(parameters)


def touch_all_workplaces(request, wid):
    """법령은 모든 사업장에 적용되므로 요청 사업장은 변경 번호를 확인하고, 나머지는 함께 올린다."""
    workplace = bump(request, wid)
    Workplace.objects.exclude(pk=wid).update(revision=F("revision") + 1)
    return workplace


def save_law_rule(request, wid, kind, data):
    if not isinstance(data, dict) or set(data) - {"parameters", "reference", "note", "expected_revision"}:
        raise ValidationError("parameters, reference, note만 입력하세요.")
    parameters = law_parameters(kind, data.get("parameters"))
    reference, note = data.get("reference", ""), data.get("note", "")
    if not isinstance(reference, str) or len(reference) > 200 or not isinstance(note, str) or len(note) > 500:
        raise ValidationError("근거 법령은 200자, 메모는 500자 이내로 입력하세요.")
    with transaction.atomic():
        bump(request, wid)
        rule, _ = LawRule.objects.select_for_update().get_or_create(
            workplace_id=wid,
            rule_type=kind,
            defaults={"parameters": parameters}
        )
        rule.parameters, rule.reference, rule.note = parameters, reference.strip(), note.strip()
        rule.updated_by, rule.updated_at = request.user, timezone.now()
        rule.evaluation = {}
        rule.save()
    return rule


def delete_law_rule(request, wid, kind):
    with transaction.atomic():
        bump(request, wid)

        deleted, _ = LawRule.objects.filter(
            workplace_id=wid,
            rule_type=kind
        ).delete()

        if not deleted:
            raise Conflict("등록되지 않은 법령 규칙입니다.")


def active_policy(workplace_id):
    today = timezone.localdate()
    return (
        CompanyPolicy.objects.filter(workplace_id=workplace_id, effective_date__lte=today)
        .filter(Q(end_date__isnull=True) | Q(end_date__gte=today))
        .order_by("-effective_date", "-version")
        .first()
    )


def carry_policy_rules(policy):
    """같은 제목의 새 버전을 등록하면 이전 버전에 연결된 규칙을 새 버전으로 옮긴다.
    이전 버전 문서와 근무표에 기록된 입력은 그대로 남는다. 시행일 검사는 같은 제목의 규정 계열 기준이다."""
    return (
        ConstraintRule.objects.filter(workplace_id=policy.workplace_id, company_policy__title=policy.title)
        .exclude(company_policy=policy)
        .update(company_policy=policy)
    )


def save_company_rule(request, membership, kind, parameters):
    """사내 규정 규칙을 사업장마다 종류별 하나로 관리한다. 있으면 덮어쓰고 없으면 만든다."""
    from .serializers import RuleSerializer

    if kind not in HARD_RULES or not editable(kind):
        raise ValidationError({"rule_type": "사내 규정에서 값을 입력하는 규칙이 아닙니다."})
    wid = membership.workplace_id
    status = "approved"
    with transaction.atomic():
        workplace = bump(request, wid)
        context = {"member": membership, "workplace": workplace}
        rules = ConstraintRule.objects.select_for_update().filter(
            workplace_id=wid, rule_type=kind, law_version__isnull=True
        ).order_by("pk")
        rule = rules.first()
        if rule:
            # 같은 종류가 여럿 남아 있으면 하나로 정리한다 (값은 덮어쓰는 정책).
            rules.exclude(pk=rule.pk).delete()
            serializer = RuleSerializer(rule, data={"parameters": parameters}, partial=True, context=context)
        else:
            policy = active_policy(wid)
            serializer = RuleSerializer(data={
                "rule_type": kind, "parameters": parameters, "priority": "hard", "relaxable": False,
                "company_policy_id": policy.pk if policy else None,
            }, context=context)
        serializer.is_valid(raise_exception=True)
        return serializer.save(workplace=workplace, status=status, approved_by=request.user)


def delete_company_rule(request, membership, kind):
    with transaction.atomic():
        bump(request, membership.workplace_id)
        deleted, _ = ConstraintRule.objects.filter(
            workplace_id=membership.workplace_id, rule_type=kind, law_version__isnull=True
        ).delete()
    if not deleted:
        raise Conflict("등록되지 않은 사내 규정 규칙입니다.")


LAW_EVALUATION_PROMPT = (
    "당신은 한국 노동법 검토 보조자입니다. 근무표 엔진에 넣을 법령 규칙 값이 첨부한 조문과 맞는지 평가만 하세요. "
    "값을 새로 정하거나 바꾸지 마세요. JSON 하나만 반환하세요. 형식: "
    "{\"evaluations\":[{\"rule_type\":\"입력의 rule_type\",\"verdict\":\"consistent|inconsistent|unclear\","
    "\"reason\":\"한국어 2문장 이내\",\"quote\":\"근거 조문 문장 그대로, 없으면 빈 문자열\"}]}. "
    "consistent: 조문의 기준과 같다. inconsistent: 조문 기준보다 느슨하거나 다르다. unclear: 첨부 조문만으로 판단할 수 없다."
)
VERDICTS = ("consistent", "inconsistent", "unclear")


def evaluate_law_rules(wid):
    """현재 법령 규칙 값을 현행 조문과 비교해 GMS 평가를 저장한다. 외부 호출은 트랜잭션 밖에서 한다.
    평가는 참고용이며 계산이나 확정을 막지 않는다."""
    import json

    from lawreview.client import InvalidSource, gms_chat, preview_laws

    rules = list(
        LawRule.objects.filter(
            workplace_id=wid
        ).order_by("rule_type")
    )
    if not rules:
        raise Conflict("평가할 법령 규칙이 없습니다.")
    texts = {
        (law["law_id"], article["number"]): f"{law['name']} 제{article['number']}조\n{article['content']}"
        for law in preview_laws() for article in law["articles"]
    }
    items = []
    for rule in rules:
        spec = HARD_RULES[rule.rule_type]
        items.append({
            "rule_type": rule.rule_type,
            "label": spec["label"],
            "parameters": {
                name: [rule.parameters[name], spec["params"][name].get("label", name)]
                for name in rule.parameters
            },
            "articles": [texts[ref] for ref in spec.get("law_articles", ()) if ref in texts],
        })
    raw = gms_chat([
        {"role": "system", "content": LAW_EVALUATION_PROMPT},
        {"role": "user", "content": json.dumps({"rules": items}, ensure_ascii=False)},
    ])
    try:
        start, end = raw.index("{"), raw.rindex("}") + 1
        rows = json.loads(raw[start:end])["evaluations"]
        result = {}
        for row in rows:
            if row["rule_type"] in result or row["verdict"] not in VERDICTS:
                raise ValueError()
            result[row["rule_type"]] = {
                "verdict": row["verdict"],
                "reason": str(row.get("reason", ""))[:500],
                "quote": str(row.get("quote", ""))[:500],
            }
    except (ValueError, KeyError, TypeError):
        raise InvalidSource("GMS 평가 응답 형식을 확인할 수 없습니다.") from None
    now = timezone.now().isoformat()
    with transaction.atomic():
        for rule in LawRule.objects.select_for_update().filter(
            workplace_id=wid,
            pk__in=[r.pk for r in rules]
        ):
            before = next(r for r in rules if r.pk == rule.pk)
            if rule.parameters != before.parameters:
                continue  # 평가 중 값이 바뀌면 저장하지 않는다
            found = result.get(rule.rule_type)
            rule.evaluation = dict(
                found or {"verdict": "unclear", "reason": "GMS가 이 규칙을 평가하지 않았습니다.", "quote": ""},
                parameters=rule.parameters, model=settings.LAW_LLM_MODEL, evaluated_at=now,
            )
            rule.save(update_fields=["evaluation"])
    return LawRule.objects.filter(
        workplace_id=wid
    ).order_by("rule_type")


# ---- 공휴일 (표시용, 근무표 계산에는 쓰지 않는다) ----

HOLIDAY_HOST = "apis.data.go.kr"
HOLIDAY_PATH = "/B090041/openapi/service/SpcdeInfoService/getRestDeInfo"


def fetch_holidays(year):
    """한국천문연구원 특일 정보 API에서 한 해의 공휴일을 {날짜: 이름}으로 받는다.
    같은 날 공휴일이 둘이면 이름을 합친다. 트랜잭션 밖에서 호출한다."""
    from lawreview.client import InvalidSource, ServiceUnavailable, exchange

    if not settings.HOLIDAY_API_KEY:
        raise ServiceUnavailable("공휴일 API 인증키(HOLIDAY_API_KEY)가 미설정입니다.")
    # 인코딩 키와 디코딩 키 모두 받도록 한 번 풀어서 다시 인코딩한다.
    query = urlencode(dict(
        serviceKey=unquote(settings.HOLIDAY_API_KEY), solYear=year, numOfRows=100, pageNo=1,
    ))
    raw = exchange(HOLIDAY_HOST, "GET", f"{HOLIDAY_PATH}?{query}", attempts=2)
    try:
        text = raw.decode("utf-8-sig")
        if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
            raise ValueError()
        root = ET.fromstring(text)
    except (UnicodeError, ValueError, ET.ParseError):
        raise InvalidSource("공휴일 API 응답을 확인할 수 없습니다.") from None
    code = root.findtext(".//resultCode") or root.findtext(".//returnReasonCode")
    if code != "00":
        reason = root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg") or code
        raise ServiceUnavailable(f"공휴일 API가 요청을 거절했습니다 · {reason}")
    found = {}
    for item in root.iter("item"):
        if item.findtext("isHoliday") != "Y":
            continue
        try:
            day = datetime.strptime(item.findtext("locdate", ""), "%Y%m%d").date()
        except ValueError:
            raise InvalidSource("공휴일 API 날짜 형식을 확인할 수 없습니다.") from None
        if day.year != year:
            raise InvalidSource("요청한 연도와 다른 공휴일이 반환되었습니다.")
        name = (item.findtext("dateName") or "공휴일").strip()[:40]
        if day not in found:
            found[day] = name
        elif name not in found[day]:
            found[day] += " · " + name
    return found


def refresh_holidays(year):
    """법정 공휴일(전 사업장 공통)을 API 값으로 교체한다. 사업장이 직접 추가한 휴일은 건드리지 않는다."""
    if not 2000 <= year <= 2100:
        raise ValidationError({"year": "연도는 2000~2100 사이로 지정하세요."})
    found = fetch_holidays(year)
    with transaction.atomic():
        national = Holiday.objects.filter(workplace__isnull=True, date__year=year)
        national.exclude(date__in=found).delete()
        for day, name in found.items():
            Holiday.objects.update_or_create(workplace=None, date=day, defaults={"name": name})
    return found


def add_holiday(wid, day, name):
    name = str(name or "").strip()
    if not name or len(name) > 100:
        raise ValidationError({"name": "휴일 이름을 1~100자로 입력하세요."})
    try:
        if len(str(day)) != 10:
            raise ValueError()
        day = datetime.strptime(str(day), "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError({"date": "날짜를 YYYY-MM-DD 형식으로 입력하세요."}) from None
    holiday, created = Holiday.objects.get_or_create(workplace_id=wid, date=day, defaults={"name": name})
    if not created:
        raise ValidationError({"date": "이 날짜에는 이미 사업장 휴일이 있습니다."})
    return holiday


def ensure_holidays(year):
    """법정 공휴일이 아직 없는 해는 조회 시점에 API에서 한 번 받아온다.
    표시용이므로 실패해도 조회를 막지 않으며, 실패한 해는 6시간 동안 다시 시도하지 않는다."""
    from django.core.cache import cache
    from rest_framework.exceptions import APIException

    if not settings.HOLIDAY_API_KEY or not 2000 <= year <= 2100:
        return
    if Holiday.objects.filter(workplace__isnull=True, date__year=year).exists():
        return
    key = f"holiday-fetch-{year}"
    if not cache.add(key, True, 6 * 3600):
        return
    try:
        refresh_holidays(year)
    except APIException:
        pass
