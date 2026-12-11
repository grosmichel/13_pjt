"""저장 계약: 모든 결과 필드는 엔진 공통 결과 JSON(objective_version="v2")을 그대로 보관한다."""
from django.db import models


class ScheduleVersion(models.Model):
    title = models.CharField(max_length=100)
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL,
                               related_name='children')       # 기준 버전 (재배정/채택 시)
    mode = models.CharField(max_length=20)
    solver = models.CharField(max_length=20, default='cpsat')
    status = models.CharField(max_length=30)
    input_snapshot = models.JSONField()        # B·가중치·기준·가용성·실제 근로분·seed·time_limit 포함
    input_revision = models.CharField(max_length=32)
    metrics = models.JSONField()               # 공통 결과 JSON
    confirmed = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class AdjustmentRequest(models.Model):
    """결근 등 이벤트에 따른 조율 요청."""
    schedule_version = models.ForeignKey(ScheduleVersion, on_delete=models.CASCADE,
                                         related_name='adjustment_requests')
    reason = models.CharField(max_length=200, blank=True)
    event_parameters = models.JSONField()      # 이벤트 + 모드·가중치·seed·시간예산
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class AdjustmentProposal(models.Model):
    """조율 후보: 후보 배정·기준 revision을 불변 스냅샷으로 보존."""
    request = models.ForeignKey(AdjustmentRequest, on_delete=models.CASCADE, related_name='proposals')
    rank = models.PositiveSmallIntegerField()  # 0 = 기본 해, 1.. = 대안
    input_snapshot = models.JSONField()
    base_revision = models.CharField(max_length=32)
    metrics = models.JSONField()               # 공통 결과 JSON
    adopted_version = models.OneToOneField(ScheduleVersion, null=True, blank=True,
                                           on_delete=models.SET_NULL, related_name='adopted_from')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['request', 'rank']


class LeaveReview(models.Model):
    """연차 분석: 반영/미반영 독립 시나리오 비교. 거절 여부를 최적화하지 않는다."""
    schedule_version = models.ForeignKey(ScheduleVersion, null=True, blank=True,
                                         on_delete=models.CASCADE, related_name='leave_reviews')
    class Decision(models.TextChoices):
        # 담당자 판단 기록용. 자동 반려 선택지는 두지 않는다.
        UNDECIDED = '', '미정'
        APPROVED = 'APPROVED', '승인'
        DISCUSS = 'DISCUSS', '협의 필요'
        PENDING = 'PENDING', '보류'

    requests = models.JSONField()
    analysis_result = models.JSONField()
    decision = models.CharField(max_length=20, blank=True, choices=Decision.choices,
                                default=Decision.UNDECIDED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
