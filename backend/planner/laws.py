"""법령 원문 보관. 팀장 서버의 응답은 법적 승인으로 간주하지 않는다."""

from urllib.parse import urlsplit
from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .common import page
from .models import LawVersion


class Article(serializers.ModelSerializer):
    class Meta:
        model = LawVersion
        fields = (
            "id",
            "external_law_id",
            "law_name",
            "article_number",
            "content",
            "effective_date",
            "source_url",
            "fetched_at",
        )
        read_only_fields = ("fetched_at",)
        validators = []

    def validate_source_url(self, value):
        u = urlsplit(value)
        if (
            u.scheme != "https"
            or u.netloc not in ("www.law.go.kr", "law.go.kr")
            or u.query
            or u.fragment
        ):
            raise serializers.ValidationError(
                "국가법령정보센터의 공개 원문 주소가 필요합니다."
            )
        return value


@api_view(["GET"])
def laws(request, pk=None):
    if pk is not None:
        return Response(Article(get_object_or_404(LawVersion, pk=pk)).data)
    qs = LawVersion.objects.order_by("-effective_date", "id")
    if name := request.query_params.get("law_name"):
        qs = qs.filter(law_name__icontains=name)
    if date := request.query_params.get("effective_date"):
        qs = qs.filter(effective_date__lte=serializers.DateField().run_validation(date))
    return page(request, qs, Article)


def refresh(start, end):
    from lawreview.services import sync_sources

    return sync_sources(start, end).result["added"]


urlpatterns = [path("law-versions/", laws), path("law-versions/<int:pk>/", laws)]
