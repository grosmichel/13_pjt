from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from engine.rules.catalog import HARD_RULES, fixed_mismatch
from planner.common import Conflict
from planner.laws import Article
from planner.models import LawVersion
from planner.solver_payload import digest

from .client import InvalidSource, TARGETS, fetch_laws
from .extraction import PROMPT_VERSION, propose
from .models import LawReview, LawRun


LEASE = timedelta(hours=3)
ANALYSIS_RETRY_DELAY = timedelta(hours=1)


def _begin(kind):
    now = timezone.now()
    LawRun.objects.filter(active_key="law", started_at__lt=now - LEASE).update(
        active_key=None, status="failed", error="이전 작업 시간 초과", finished_at=now
    )
    try:
        with transaction.atomic():
            return LawRun.objects.create(kind=kind, active_key="law")
    except IntegrityError:
        raise Conflict("법령 수집 또는 분석 작업이 진행 중입니다.") from None


def _lock(run):
    if not LawRun.objects.select_for_update().filter(pk=run.pk, active_key="law").exists():
        raise Conflict("법령 작업의 실행 권한이 만료되었습니다.")


def _finish(run, status, result=None, error=""):
    values = dict(active_key=None, status=status, error=error, finished_at=timezone.now())
    if result is not None:
        values["result"] = result
    LawRun.objects.filter(pk=run.pk, active_key="law").update(**values)
    run.refresh_from_db()


def _record_error(run, exc, source=None):
    reason = str(exc.detail) if isinstance(exc, APIException) else "내부 저장 또는 처리 실패"
    _finish(run, "failed", source, reason[:200])


def latest_snapshot():
    return LawRun.objects.filter(kind="sync", status="complete").first()


def sync_due():
    latest = latest_snapshot()
    return not latest or latest.finished_at <= timezone.now() - timedelta(hours=settings.LAW_SYNC_INTERVAL_HOURS)


def analysis_due():
    snapshot = latest_snapshot()
    if not snapshot or LawReview.objects.filter(
        fingerprint=snapshot.result["fingerprint"],
        model=settings.LAW_LLM_MODEL,
        prompt_version=PROMPT_VERSION,
    ).exists():
        return False
    failure = LawRun.objects.filter(kind="analysis", status="failed").first()
    return (
        not failure
        or failure.finished_at < snapshot.finished_at
        or failure.finished_at <= timezone.now() - ANALYSIS_RETRY_DELAY
    )


def sync_sources(start, end):
    if start > end or start.year < 1001 or end.year > 9998 or (end - start).days > 366:
        raise ValidationError("법령 조회 기간은 시작일부터 최대 367일로 지정하세요.")
    run = _begin("sync")
    snapshot = None
    try:
        snapshot = fetch_laws(start, end)
        articles = snapshot["articles"]
        if not articles or {item["external_law_id"] for item in articles} != TARGETS.keys():
            raise InvalidSource("수집 대상 법령이 누락되었습니다.")
        validator = Article(data=articles, many=True)
        if not validator.is_valid():
            raise InvalidSource("공식 원문 저장 형식을 확인할 수 없습니다.")
        with transaction.atomic():
            _lock(run)
            previous = latest_snapshot()
            added, changes = 0, []
            for item in validator.validated_data:
                key = {k: item[k] for k in ("external_law_id", "article_number", "effective_date")}
                earlier = LawVersion.objects.filter(
                    external_law_id=key["external_law_id"], article_number=key["article_number"],
                    effective_date__lt=key["effective_date"],
                ).order_by("-effective_date").first()
                row, new = LawVersion.objects.get_or_create(**key, defaults=item)
                if row.content != item["content"]:
                    raise Conflict("같은 시행일의 원문이 달라 원본을 보존하고 별도 검토합니다.")
                if new:
                    added += 1
                    changes.append({
                        "id": row.pk, "article": row.article_number, "law": row.law_name,
                        "date": row.effective_date.isoformat(),
                        "type": "initial" if not earlier else (
                            "effective_date" if earlier.content == row.content else "amended"
                        ),
                        "previous_id": earlier.pk if earlier else None,
                        "content_hash": digest(row.content),
                    })
            fingerprint = digest(snapshot)
            if previous and previous.result["fingerprint"] != fingerprint and not added:
                changes.append({"type": "related_change"})
            result = dict(
                snapshot, fingerprint=fingerprint, added=added, changes=changes,
                start_date=start.isoformat(), end_date=end.isoformat(),
            )
            _finish(run, "complete", result)
    except Exception as exc:
        # 같은 시행일의 충돌 자료는 원문 테이블과 분리해 보존한다.
        _record_error(run, exc, snapshot if isinstance(exc, Conflict) else None)
        raise
    return run


def analyze_latest(force=False):
    run = _begin("analysis")
    try:
        snapshot = latest_snapshot()
        if not snapshot:
            raise Conflict("먼저 법령 원문을 수집하세요.")
        fingerprint = snapshot.result["fingerprint"]
        found = LawReview.objects.filter(
            fingerprint=fingerprint, model=settings.LAW_LLM_MODEL, prompt_version=PROMPT_VERSION,
        ).first()
        if found and not force:
            _finish(run, "complete", {"review_id": found.pk, "reused": True})
            return found
        previous = LawReview.objects.filter(status="approved").first()
        earlier = next(
            (row for row in LawRun.objects.filter(kind="sync", status="complete", pk__lt=snapshot.pk)
             if row.result["fingerprint"] != fingerprint), None,
        )
        approved = {
            item["name"]: item["value"] for item in previous.proposal["variables"]
        } if previous else {}
        result = propose(snapshot.result, earlier.result if earlier else None, approved)
        with transaction.atomic():
            _lock(run)
            review = LawReview.objects.create(
                snapshot=snapshot, previous=previous, fingerprint=fingerprint,
                model=settings.LAW_LLM_MODEL, prompt_version=PROMPT_VERSION, proposal=result,
            )
            _finish(run, "complete", {"review_id": review.pk, "reused": False})
        return review
    except Exception as exc:
        _record_error(run, exc)
        raise


def decide(review_id, user, decision, reason):
    run = _begin("decision")
    try:
        with transaction.atomic():
            _lock(run)
            review = LawReview.objects.select_for_update().filter(pk=review_id).first()
            if not review or review.status != "pending" or LawReview.objects.filter(pk__gt=review_id).exists():
                raise Conflict("최신 검토 대기 제안만 처리할 수 있습니다.")
            latest = LawRun.objects.filter(kind="sync").first()
            if not latest or latest.status != "complete" or latest.result["fingerprint"] != review.fingerprint:
                raise Conflict("최신 수집 자료와 일치하는 제안을 다시 분석하세요.")
            if decision == "approved" and sync_due():
                raise Conflict("마지막 수집이 오래되었습니다. 공식 원문을 다시 확인하세요.")
            if decision == "approved" and (
                review.proposal["questions"] or review.proposal["unsupported"] or not review.proposal["variables"]
            ):
                raise Conflict("미확인 또는 미지원 항목이 있는 제안은 승인할 수 없습니다.")
            review.status = decision
            review.decided_at = timezone.now()
            review.decided_by = user
            review.decision_note = reason
            review.save(update_fields=["status", "decided_at", "decided_by", "decision_note"])
            _finish(run, "complete", {"review_id": review.pk, "decision": decision})
    except Exception as exc:
        _record_error(run, exc)
        raise
    return review


def compatible_breaks(proposal):
    if proposal["name"] != "break_rules" or proposal["exceptions"]:
        return None
    tiers = {row["work_minutes"]: row["break_minutes"] for row in proposal["value"]}
    if set(tiers) != {240, 480}:
        return None
    return {f"at_{start}_minutes": minutes for start, minutes in tiers.items()}


def verify_workplace_rule(kind, parameters, article_id, start=None, end=None):
    """사업장 관리자가 적용 범위를 확인한 기존 제약만 계산기에 전달한다."""
    if not HARD_RULES.get(kind, {}).get("law_linkable") or fixed_mismatch(kind, parameters):
        raise Conflict("이 법령 변수는 현재 근무표 엔진 계약과 연결되지 않았습니다.")
    latest = LawRun.objects.filter(kind="sync").first()
    approved = LawReview.objects.filter(status="approved").first()
    if not latest or latest.status != "complete" or not approved or sync_due():
        raise Conflict("최신 법령 수집과 규칙 승인이 필요합니다.")
    if latest.result["fingerprint"] != approved.fingerprint:
        raise Conflict("법령 버전이 달라져 규칙을 다시 검토해야 합니다.")
    if start and (start.isoformat() < latest.result["start_date"] or end.isoformat() > latest.result["end_date"]):
        raise Conflict("근무 기간 전체의 법령 원문을 다시 수집하세요.")
    article = LawVersion.objects.get(pk=article_id)
    reference = f"{article.external_law_id}/{article.article_number}/{article.effective_date.isoformat()}/"
    for proposal in approved.proposal["variables"]:
        expected = compatible_breaks(proposal)
        if expected and expected == {key: parameters.get(key) for key in expected} and any(
            evidence["source"].startswith(reference) for evidence in proposal["evidence"]
        ):
            return {"id": approved.pk, "fingerprint": approved.fingerprint, "prompt_version": approved.prompt_version}
    raise Conflict("법령 승인 기록과 사업장 휴게 제약이 일치하지 않습니다.")
