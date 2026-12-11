from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("schedules", views.ScheduleVersionViewSet, basename="schedule")
router.register("proposals", views.AdjustmentProposalViewSet, basename="proposal")
router.register("leave-reviews", views.LeaveReviewViewSet, basename="leave-review")

urlpatterns = [
    path("sample/", views.SampleView.as_view(), name="sample"),
    path("scenarios/", views.ScenarioListView.as_view(), name="scenarios"),
    path("validate/", views.ValidateView.as_view(), name="validate"),
    path("diagnose/", views.DiagnoseView.as_view(), name="diagnose"),
    path("compare/", views.CompareView.as_view(), name="compare"),
    path("", include(router.urls)),
]
