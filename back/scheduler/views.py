"""API 뷰: 요청 검증(Serializer) → 서비스 호출 → 응답 직렬화."""
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from engine import scenarios, solve_exhaustive, solve_greedy
from engine.cpsat_engine import diagnose, pre_diagnosis, solve
from engine.generator import random_instance
from engine.model import confirmation_blockers, validate_instance

from . import serializers as s
from . import services
from .models import AdjustmentProposal, LeaveReview, ScheduleVersion


def _validated(serializer_class, data):
    ser = serializer_class(data=data)
    ser.is_valid(raise_exception=True)
    return ser.validated_data


# =====================================================================
# 근무표 버전
# =====================================================================
class ScheduleVersionViewSet(mixins.ListModelMixin,
                             mixins.RetrieveModelMixin,
                             mixins.CreateModelMixin,
                             mixins.DestroyModelMixin,
                             viewsets.GenericViewSet):
    """
    list     GET    /schedules/
    create   POST   /schedules/                 {instance, mode, solver, alternatives, title}
    retrieve GET    /schedules/{id}/
    destroy  DELETE /schedules/{id}/            (확정본 불가)
    + confirm, repair, leave-review, robustness
    """
    queryset = ScheduleVersion.objects.all()

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action != "list":
            qs = qs.prefetch_related("adjustment_requests__proposals", "leave_reviews")
        return qs

    def get_serializer_class(self):
        return s.ScheduleVersionListSerializer if self.action == "list" else s.ScheduleVersionDetailSerializer

    def _detail(self, version, code=status.HTTP_200_OK):
        version = self.get_queryset().get(pk=version.pk)     # prefetch 갱신
        return Response(s.ScheduleVersionDetailSerializer(version).data, status=code)

    def create(self, request, *args, **kwargs):
        data = _validated(s.GenerateRequestSerializer, request.data)
        version = services.generate_version(**data)
        return self._detail(version, status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        services.delete_version(instance)

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        data = _validated(s.ConfirmRequestSerializer, request.data)
        try:
            version = services.confirm_version(self.get_object(), **data)
        except services.ConfirmationBlocked as exc:
            return Response({"confirmed": False, "violations": exc.violations,
                             "confirmation_blockers": exc.blockers}, status=status.HTTP_409_CONFLICT)
        return self._detail(version)

    @action(detail=True, methods=["post"])
    def repair(self, request, pk=None):
        version = self.get_object()
        data = _validated(s.RepairRequestSerializer, request.data)
        req = services.repair_version(version, **data)
        return Response(s.AdjustmentRequestSerializer(req).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="leave-review")
    def leave_review(self, request, pk=None):
        version = self.get_object()
        data = _validated(s.LeaveReviewRequestSerializer, request.data)
        review = services.review_leave(version, **data)
        return Response(s.LeaveReviewSerializer(review).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def robustness(self, request, pk=None):
        data = _validated(s.RobustnessRequestSerializer, request.data)
        return Response(services.robustness(self.get_object(), **data))


# =====================================================================
# 조율안 · 연차 검토
# =====================================================================
class AdjustmentProposalViewSet(mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """retrieve GET /proposals/{id}/ · adopt POST /proposals/{id}/adopt/"""
    queryset = AdjustmentProposal.objects.select_related("request__schedule_version")
    serializer_class = s.AdjustmentProposalSerializer

    @action(detail=True, methods=["post"])
    def adopt(self, request, pk=None):
        data = _validated(s.AdoptRequestSerializer, request.data)
        version = services.adopt_proposal(self.get_object(), **data)
        return Response(s.ScheduleVersionDetailSerializer(version).data, status=status.HTTP_201_CREATED)


class LeaveReviewViewSet(mixins.RetrieveModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """retrieve GET /leave-reviews/{id}/ · partial_update PATCH {decision}"""
    queryset = LeaveReview.objects.all()
    serializer_class = s.LeaveReviewSerializer
    http_method_names = ["get", "patch", "head", "options"]


# =====================================================================
# 엔진 도구 (DB 저장 없음)
# =====================================================================
class SampleView(APIView):
    """GET /sample/ — 합성 인스턴스 (data_source=synthetic)."""

    def get(self, request):
        q = _validated(s.SampleQuerySerializer, request.query_params)
        q["start"] = q["start"].isoformat()
        return Response({"data_source": "synthetic", "instance": random_instance(**q).to_dict()})


class ScenarioListView(APIView):
    """GET /scenarios/ — 기획서 인수 테스트 재현 시나리오 (합성)."""

    def get(self, request):
        return Response([
            {"key": k, "title": title, "mode": mode, "expected": expected,
             "data_source": "synthetic", "instance": scenarios.get(k).to_dict()}
            for k, (title, mode, _, expected) in scenarios.CATALOG.items()
        ])


class ValidateView(APIView):
    """POST /validate/ — 입력 검증·확정 차단 사유·사전진단 (오류도 200으로 보고)."""

    def post(self, request):
        inst = _validated(s.ValidateRequestSerializer, request.data)["instance"]
        errs = validate_instance(inst)
        return Response({
            "input_errors": errs,
            "confirmation_blockers": confirmation_blockers(inst),
            "pre_diagnosis": [] if errs else pre_diagnosis(inst),
            "input_revision": inst.revision(),
        })


class DiagnoseView(APIView):
    """POST /diagnose/ — 사전진단 + 충돌 집합 + 부족량 진단 (확정 불가)."""

    def post(self, request):
        data = _validated(s.DiagnoseRequestSerializer, request.data)
        return Response(diagnose(data["instance"], data["time_limit_ms"]))


class CompareView(APIView):
    """POST /compare/ — 동일 입력·동일 검사기로 CP-SAT / Greedy / 완전탐색(소규모)."""

    def post(self, request):
        data = _validated(s.CompareRequestSerializer, request.data)
        inst, mode = data["instance"], data["mode"]
        out = {"cpsat": solve(inst, mode, with_diagnosis=False), "greedy": solve_greedy(inst, mode)}
        try:
            out["exhaustive"] = solve_exhaustive(inst, mode, max_combinations=200_000)
        except ValueError as exc:
            out["exhaustive"] = {"skipped": str(exc)}
        return Response(out)
