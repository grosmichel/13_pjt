from datetime import timedelta

from django.conf import settings
from django.urls import path
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .extraction import UNITS
from .models import LawReview, LawRun
from .services import analyze_latest, compatible_breaks, decide, latest_snapshot, sync_due, sync_sources


def require_reviewer(request):
    if not request.user.is_staff:
        raise PermissionDenied("법령 검토 담당자 권한이 필요합니다.")


class SyncInput(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()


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
    return Response({
        "today": today,
        "units": UNITS,
        "approved": {name: active.get(name) for name in UNITS},
        "engine_ready_types": [row["name"] for row in active.values() if compatible_breaks(row)],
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


@api_view(["POST"])
def analyze(request):
    require_reviewer(request)
    if set(request.data) - {"force"} or type(request.data.get("force", False)) is not bool:
        raise ValidationError("force는 불리언 값이어야 합니다.")
    result = analyze_latest(force=request.data.get("force", False))
    return Response(review_data(result))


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
    path("law-review/analyze/", analyze),
    path("law-review/<int:pk>/decision/", review),
]
