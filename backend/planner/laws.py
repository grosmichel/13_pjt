"""법령 원문 보관. 팀장 서버의 응답은 법적 승인으로 간주하지 않는다."""

from urllib.parse import urlsplit
import requests
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .common import page, Conflict
from .models import LawVersion
from .solver_payload import Offline, BadResponse, TimedOut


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
    if settings.AI_MOCK or not settings.AI_INTERNAL_TOKEN:
        raise Offline("실제 내부 서버 연결 설정이 필요합니다.")
    query = dict(
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        versions=list(
            LawVersion.objects.values("id", "external_law_id", "article_number")
        ),
    )
    try:
        r = requests.post(
            settings.AI_SERVER_URL + "/internal/v1/laws/refresh",
            json=query,
            headers={"Authorization": "Bearer " + settings.AI_INTERNAL_TOKEN},
            timeout=(3, 45),
            allow_redirects=False,
        )
        if r.status_code != 200:
            raise BadResponse()
        data = r.json()
    except requests.Timeout as e:
        raise TimedOut() from e
    except ValueError as e:
        raise BadResponse() from e
    except requests.RequestException as e:
        raise Offline() from e
    if (
        not isinstance(data, dict)
        or data.get("status") not in ("REVIEW_REQUIRED", "VERIFIED")
        or not data.get("articles")
    ):
        raise BadResponse()
    form = Article(data=data["articles"], many=True)
    if not form.is_valid():
        raise BadResponse()
    added = 0
    with transaction.atomic():
        for item in form.validated_data:
            key = {
                k: item[k]
                for k in ("external_law_id", "article_number", "effective_date")
            }
            if key["external_law_id"] not in ("001872", "003058"):
                raise BadResponse()
            row, new = LawVersion.objects.get_or_create(**key, defaults=item)
            if any(getattr(row, k) != v for k, v in item.items()):
                raise Conflict(
                    "동일 조문과 시행일의 원문이 달라 별도 검토가 필요합니다."
                )
            added += new
    return added


urlpatterns = [path("law-versions/", laws), path("law-versions/<int:pk>/", laws)]
