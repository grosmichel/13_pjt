from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils import timezone


class LawRun(models.Model):
    kind = models.CharField(max_length=12)
    status = models.CharField(max_length=16, default="running")
    active_key = models.CharField(max_length=20, unique=True, null=True)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True)
    result = models.JSONField(default=dict)
    error = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ("-id",)


class LawReview(models.Model):
    snapshot = models.ForeignKey(LawRun, on_delete=models.PROTECT, related_name="reviews")
    previous = models.ForeignKey("self", on_delete=models.PROTECT, null=True)
    fingerprint = models.CharField(max_length=64, db_index=True)
    model = models.CharField(max_length=120)
    prompt_version = models.CharField(max_length=20)
    proposal = models.JSONField()
    status = models.CharField(max_length=16, default="pending")
    created_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    decision_note = models.CharField(max_length=1000, blank=True)

    class Meta:
        ordering = ("-id",)


class CurrentLawAnalysis(models.Model):
    fingerprint = models.CharField(max_length=64, unique=True)
    laws = models.JSONField(encoder=DjangoJSONEncoder)
    proposal = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=16, default="pending")
    decided_at = models.DateTimeField(null=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    decision_note = models.CharField(max_length=1000, blank=True)
