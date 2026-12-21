from decimal import Decimal, InvalidOperation
from django.shortcuts import get_object_or_404
from django.urls import path
from django.db.models import Count
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import serializers
from .common import page, Pages
from .models import Dataset, SourceScenario


class Criteria(serializers.Serializer):
    dataset_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    working_minutes = serializers.IntegerField(min_value=1, max_value=1440)
    job_code = serializers.RegexField(r"^[0-9]+$", required=False, max_length=8)
    limit = serializers.IntegerField(min_value=1, max_value=20, default=5)


def public(row):
    # 개인·기관을 이어 붙일 수 있는 키와 내부 행 번호는 노출하지 않는다.
    fields = {
        k: v
        for k, v in row.original_data.items()
        if not k.endswith("_key") and not k.startswith("source_")
    }
    return dict(
        id=row.pk,
        dataset_id=row.dataset_id,
        source_key=row.source_key,
        country=row.country,
        record_count=row.record_count,
        original_data=fields,
    )


@api_view(["GET"])
def datasets(request):
    return page(
        request,
        Dataset.objects.annotate(count=Count("sourcescenario"))
        .order_by("id")
        .values("id", "title", "license", "source_url", "version", "count"),
    )


@api_view(["GET"])
def scenarios(request, did):
    rows = get_object_or_404(Dataset, pk=did).sourcescenario_set.order_by("id")
    for key, field in [
        ("q", "source_key__icontains"),
        ("country", "country__iexact"),
        ("job_code", "original_data__job_codes"),
    ]:
        if value := request.query_params.get(key):
            rows = rows.filter(**{field: value})
    pager = Pages()
    items = pager.paginate_queryset(rows, request)
    return pager.get_paginated_response([public(r) for r in items])


@api_view(["GET"])
def scenario(request, pk):
    return Response(public(get_object_or_404(SourceScenario, pk=pk)))


@api_view(["GET"])
def recommendations(request):
    form = Criteria(data=request.query_params)
    form.is_valid(raise_exception=True)
    params = form.validated_data
    ds = get_object_or_404(
        Dataset, pk=params["dataset_id"], title__startswith="CMS PBJ"
    )
    target = params["working_minutes"]
    items = []
    for row in ds.sourcescenario_set.all():
        source = row.original_data
        job = source.get("job_codes")
        if (
            source.get("classification") != "actual_daily_work_hours"
            or source.get("over_24h_flag") is not False
            or not isinstance(job, str)
            or not job.isdecimal()
            or job != params.get("job_code", job)
        ):
            continue
        try:
            hours = Decimal(str(source.get("work_hours")))
        except InvalidOperation:
            continue
        if not hours.is_finite() or not 0 < hours <= 24:
            continue
        diff = abs(hours * 60 - target)
        items.append((diff, row.id, row))
    results = [
        dict(
            public(r),
            difference_minutes=float(d),
            reason=f"목표 {target}분과 {d.normalize():f}분 차이",
        )
        for d, _, r in sorted(items)[: params["limit"]]
    ]
    return Response(
        dict(
            results=results,
            count=len(items),
            source=ds.title,
            license=ds.license,
            source_url=ds.source_url,
            limitations="실제 일별 근로시간 사례입니다. 교대 시각이나 국내 법령 적합성은 판단할 수 없습니다.",
        )
    )


urlpatterns = [
    path("datasets/", datasets),
    path("datasets/<int:did>/scenarios/", scenarios),
    path("datasets/scenarios/<int:pk>/", scenario),
    path("datasets/recommendations/", recommendations),
]


class ReferenceInput(serializers.Serializer):
    scenario_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    working_minutes = serializers.IntegerField(min_value=1, max_value=1440)


@api_view(["GET", "POST", "DELETE", "PUT"])
def references(request):
    # 원문을 복제하지 않고 세션의 개인 비교 목록에 공개된 사례와 목표 분만 저장한다.
    key = f"references:{request.user.pk}"
    refs = request.session.get(key, {})
    if request.method == "PUT":
        # 백업은 원본 데이터가 아닌 참조 ID와 목표 분만 복원한다.
        items = request.data.get("items")
        if (
            set(request.data) != {"items"}
            or not isinstance(items, list)
            or len(items) > 20
            or any(
                not isinstance(i, dict)
                or set(i) != {"scenario_id", "working_minutes"}
                or any(type(value) is not int for value in i.values())
                for i in items
            )
        ):
            raise serializers.ValidationError(
                "비교 목록 백업 형식을 확인하세요. 최대 20건입니다."
            )
        form = ReferenceInput(data=items, many=True, max_length=20)
        form.is_valid(raise_exception=True)
        restored = {
            str(item["scenario_id"]): item["working_minutes"]
            for item in form.validated_data
        }
        if len(restored) != len(form.validated_data):
            raise serializers.ValidationError("중복 사례가 있습니다.")
        if SourceScenario.objects.filter(pk__in=restored).count() != len(restored):
            raise serializers.ValidationError("현재 데이터에 없는 사례가 있습니다.")
        refs = restored
        request.session[key] = refs
    elif request.method in ("POST", "DELETE"):
        pk = serializers.IntegerField(
            min_value=1, max_value=2**63 - 1
        ).run_validation(request.data.get("scenario_id"))
        row = get_object_or_404(SourceScenario, pk=pk)
        if request.method == "DELETE":
            refs.pop(str(pk), None)
        else:
            if len(refs) >= 20 and str(pk) not in refs:
                raise serializers.ValidationError("비교 목록은 최대 20건입니다.")
            refs[str(pk)] = serializers.IntegerField(
                min_value=1, max_value=1440
            ).run_validation(request.data.get("working_minutes"))
        request.session[key] = refs
    return Response(
        [
            dict(public(row), working_minutes=refs[str(row.pk)])
            for row in SourceScenario.objects.filter(pk__in=refs.keys()).order_by("id")
        ]
    )


urlpatterns.append(path("datasets/references/", references))
