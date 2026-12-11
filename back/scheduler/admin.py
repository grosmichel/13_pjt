from django.contrib import admin

from .models import AdjustmentProposal, AdjustmentRequest, LeaveReview, ScheduleVersion

admin.site.register([ScheduleVersion, AdjustmentRequest, AdjustmentProposal, LeaveReview])
