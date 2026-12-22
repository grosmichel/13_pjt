from datetime import timedelta
from hashlib import sha256
import json

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.urls import path
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.response import Response

from .client import InvalidSource, TARGETS, preview_law_period, preview_laws
from .extraction import UNITS, excerpt_preview
from .models import CurrentLawAnalysis, LawReview, LawRun
from .services import Conflict, analyze_latest, compatible_breaks, decide, latest_snapshot, sync_due, sync_sources


def require_reviewer(request):
    if not request.user.is_staff:
        raise PermissionDenied("법령 검토 담당자 권한이 필요합니다.")


class SyncInput(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()

    def validate(self, attrs):
        start, end = attrs["start_date"], attrs["end_date"]
        if start > end or start.year < 1001 or end.year > 9998 or (end - start).days > 366:
            raise ValidationError("법령 조회 기간은 시작일부터 최대 367일로 지정하세요.")
        return attrs


class DecisionInput(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("approved", "rejected"))
    note = serializers.CharField(max_length=1000)


def review_data(review):
    return {
        "id": review.pk, "status": review.status, "model": review.model,
        "prompt_version": review.prompt_version, "created_at": review.created_at,
        "decided_at": review.decided_at, "decided_by": review.decided_by_id,
        "decision_note": review.decision_note, "proposal": review.proposal,
        "snapshot_id": review.snapshot_id,
        "engine_supported": any(compatible_breaks(row) for row in review.proposal["variables"]),
    }


@api_view(["GET"])
def overview(request):
    require_reviewer(request)
    latest = latest_snapshot()
    runs = list(LawRun.objects.all()[:20])
    review = LawReview.objects.select_related("snapshot").first()
    approved = LawReview.objects.filter(status="approved").first()
    latest_sync = next((run for run in runs if run.kind == "sync"), None)
    conflict_articles = (
        latest_sync.result.get("articles", [])
        if latest_sync and latest_sync.status == "failed" else []
    )
    current_articles = (latest.result["articles"] if latest else [])
    comparison = conflict_articles or current_articles
    earlier = next((
        row for row in LawRun.objects.filter(kind="sync", status="complete", pk__lt=latest.pk)
        if row.result["fingerprint"] != latest.result["fingerprint"]
    ), None) if latest else None
    fresh = bool(latest_sync and latest_sync.status == "complete" and not sync_due())
    today = timezone.localdate().isoformat()
    active = {v["name"]: v for v in approved.proposal["variables"]} if approved else {}
    stored_analysis = CurrentLawAnalysis.objects.order_by("-pk").first()
    return Response({
        "today": today,
        "units": UNITS,
        "approved": {name: active.get(name) for name in UNITS},
        "engine_ready_types": [row["name"] for row in active.values() if compatible_breaks(row)],
        "saved_analysis": current_analysis_data(stored_analysis) if stored_analysis else None,
        "approved_review": review_data(approved) if approved else None,
        "approved_sources": approved.snapshot.result["articles"] if approved else [],
        "review": review_data(review) if review else None,
        "previous_approved": {
            item["name"]: item for item in review.previous.proposal["variables"]
        } if review and review.previous_id else {},
        "articles": comparison,
        "previous_articles": current_articles if conflict_articles else (earlier.result["articles"] if earlier else []),
        "source_conflict": bool(conflict_articles),
        "review_outdated": bool(review and (not latest or latest.result["fingerprint"] != review.fingerprint)),
        "last_success": latest.finished_at if latest else None,
        "next_due": latest.finished_at + timedelta(hours=settings.LAW_SYNC_INTERVAL_HOURS) if latest else None,
        "fresh": fresh,
        "can_decide": bool(review and fresh and review.status == "pending"
                           and latest.result["fingerprint"] == review.fingerprint),
        "configured": {
            "law": bool(settings.LAW_API_OC),
            "llm": all((settings.GMS_API_KEY, settings.GMS_BASE_URL, settings.LAW_LLM_MODEL)),
        },
        "runs": [{
            "id": run.pk, "kind": run.kind, "status": run.status, "started_at": run.started_at,
            "finished_at": run.finished_at, "error": run.error,
            "changes": run.result.get("changes", []) if run.kind == "sync" else [],
        } for run in runs],
    })


@api_view(["POST"])
def sync(request):
    require_reviewer(request)
    form = SyncInput(data=request.data)
    form.is_valid(raise_exception=True)
    result = sync_sources(form.validated_data["start_date"], form.validated_data["end_date"])
    return Response({"id": result.pk, "added": result.result["added"], "changes": result.result["changes"]})


@api_view(["GET"])
def preview(request):
    require_reviewer(request)
    return Response({"laws": preview_laws()})


@api_view(["POST"])
def period_preview(request):
    require_reviewer(request)
    form = SyncInput(data=request.data)
    form.is_valid(raise_exception=True)
    return Response({"laws": preview_law_period(
        form.validated_data["start_date"], form.validated_data["end_date"],
    )})


def current_analysis_data(analysis):
    return {
        "id": analysis.pk, "laws": analysis.laws, "proposal": analysis.proposal,
        "saved_at": analysis.created_at, "status": analysis.status,
        "decided_at": analysis.decided_at, "decided_by": analysis.decided_by_id,
        "decision_note": analysis.decision_note,
    }


@api_view(["POST"])
def analyze_preview(request):
    require_reviewer(request)
    if request.data:
        raise ValidationError("조회 원문 분석에는 별도 입력값을 받지 않습니다.")
    laws = preview_laws()
    if any(not law.get("edition") for law in laws):
        raise InvalidSource("시행본을 확인할 수 없어 원문 분석을 시작하지 않았습니다.")
    articles = [
        {"external_law_id": law["law_id"], "article_number": article["number"],
         "effective_date": law["effective_date"], "edition": law["edition"], "content": article["content"]}
        for law in laws for article in law["articles"] if article["number"] in TARGETS[law["law_id"]][1]
    ]
    identity = ["law-preview-v2", settings.GMS_BASE_URL, settings.LAW_LLM_MODEL, laws]
    fingerprint = sha256(json.dumps(identity, default=str, sort_keys=True).encode()).hexdigest()
    saved = CurrentLawAnalysis.objects.filter(fingerprint=fingerprint).first()
    if saved is not None:
        return Response({**current_analysis_data(saved), "reused": True})
    lock = f"law-preview:{fingerprint}:running"
    if not cache.add(lock, True, timeout=120):
        raise ValidationError("같은 원문을 이미 분석 중입니다. 잠시 뒤 다시 확인하세요.")
    try:
        saved = CurrentLawAnalysis.objects.filter(fingerprint=fingerprint).first()
        if saved is not None:
            return Response({**current_analysis_data(saved), "reused": True})
        try:
            proposal = excerpt_preview({"articles": articles, "editions": []})
        except APIException as exc:
            return Response({"proposal": None, "laws": laws, "analysis_error": str(exc.detail)})
        if not proposal["variables"]:
            return Response({"proposal": proposal, "laws": laws})
        saved, created = CurrentLawAnalysis.objects.get_or_create(
            fingerprint=fingerprint, defaults={"laws": laws, "proposal": proposal},
        )
        return Response({**current_analysis_data(saved), "reused": not created})
    finally:
        cache.delete(lock)


@api_view(["POST"])
def analyze(request):
    require_reviewer(request)
    if set(request.data) - {"force"} or type(request.data.get("force", False)) is not bool:
        raise ValidationError("force는 불리언 값이어야 합니다.")
    result = analyze_latest(force=request.data.get("force", False))
    return Response(review_data(result))


@api_view(["POST"])
def decide_current_analysis(request, pk):
    require_reviewer(request)
    form = DecisionInput(data=request.data)
    form.is_valid(raise_exception=True)
    with transaction.atomic():
        analysis = CurrentLawAnalysis.objects.order_by("-pk").first()
        if not analysis or analysis.pk != pk or analysis.status != "pending":
            raise Conflict("최신 검토 대기 분석만 처리할 수 있습니다.")
        changed = CurrentLawAnalysis.objects.filter(pk=pk, status="pending").update(
            status=form.validated_data["decision"], decided_by=request.user,
            decided_at=timezone.now(), decision_note=form.validated_data["note"],
        )
        if not changed:
            raise Conflict("이미 검토된 분석입니다.")
        analysis.refresh_from_db()
    return Response(current_analysis_data(analysis))


@api_view(["POST"])
def review(request, pk):
    require_reviewer(request)
    form = DecisionInput(data=request.data)
    form.is_valid(raise_exception=True)
    result = decide(pk, request.user, form.validated_data["decision"], form.validated_data["note"])
    return Response(review_data(result))


urlpatterns = [
    path("law-review/", overview),
    path("law-review/sync/", sync),
    path("law-review/preview/", preview),
    path("law-review/preview/period/", period_preview),
    path("law-review/preview/analyze/", analyze_preview),
    path("law-review/preview/<int:pk>/decision/", decide_current_analysis),
    path("law-review/analyze/", analyze),
    path("law-review/<int:pk>/decision/", review),
]
