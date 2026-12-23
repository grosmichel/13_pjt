"""법령 규칙(전 사업장 공통)과 사내 규정 규칙(사업장별) 수정 API. 업무 로직은 services.py 에 둔다."""

from django.core.cache import cache
from django.urls import path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from engine.rules.catalog import HARD_RULES, catalog_data

from .common import member
from .models import ConstraintRule, Employee, LawRule, ShiftType
from .services import (
    delete_company_rule,
    delete_law_rule,
    evaluate_law_rules,
    save_company_rule,
    save_law_rule,
)


def law_rule_data(rule):
    evaluation = rule.evaluation or {}
    return dict(
        rule_type=rule.rule_type,
        label=HARD_RULES.get(rule.rule_type, {}).get("label", rule.rule_type),
        parameters=rule.parameters,
        reference=rule.reference,
        note=rule.note,
        updated_by=rule.updated_by.username if rule.updated_by_id else None,
        updated_at=rule.updated_at,
        evaluation=evaluation,
        evaluation_current=bool(evaluation) and evaluation.get("parameters") == rule.parameters,
    )


def company_rule_data(rule):
    return dict(
        id=rule.id,
        rule_type=rule.rule_type,
        parameters=rule.parameters,
        status=rule.status,
        priority=rule.priority,
        company_policy_id=rule.company_policy_id,
        law_version_id=rule.law_version_id,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def rule_catalog(request, wid):
    member(request, wid, manager=True)
    return Response(catalog_data())


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def law_rules(request, wid):
    member(request, wid, manager=True)
    rules = LawRule.objects.filter(
        workplace_id=wid
    ).select_related("updated_by").order_by("rule_type")
    return Response([law_rule_data(r) for r in rules])


@api_view(["PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def law_rule(request, wid, kind):
    # 법령은 모든 사업장에 적용된다. 어느 사업장이든 관리자면 수정할 수 있다.
    member(request, wid, manager=True)
    if request.method == "DELETE":
        delete_law_rule(request, wid, kind)
        return Response(status=204)
    return Response(law_rule_data(save_law_rule(request, wid, kind, request.data)))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def law_sources(request, wid):
    """규칙별 관련 조문(현행). 법제처 조회 결과를 6시간 보관한다."""
    member(request, wid, manager=True)
    from lawreview.client import preview_laws

    laws = cache.get("rule-law-sources")
    if laws is None:
        laws = preview_laws()
        cache.set("rule-law-sources", laws, 6 * 3600)
    wanted = {ref for spec in HARD_RULES.values() for ref in spec.get("law_articles", ())}
    articles = [
        dict(law_id=law["law_id"], law_name=law["name"], number=a["number"], content=a["content"],
             effective_date=law["effective_date"], source_url=law["source_url"])
        for law in laws for a in law["articles"] if (law["law_id"], a["number"]) in wanted
    ]
    return Response(articles)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def law_evaluation(request, wid):
    """GMS가 현재 법령 규칙 값을 현행 조문과 비교해 평가한다. 결과는 참고용이며 계산을 막지 않는다."""
    member(request, wid, manager=True)
    return Response([law_rule_data(r) for r in evaluate_law_rules(wid)])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def company_rules(request, wid):
    member(request, wid, manager=True)
    rules = ConstraintRule.objects.filter(workplace_id=wid).order_by("rule_type", "pk")
    return Response(dict(
        rules=[company_rule_data(r) for r in rules],
        employees=list(
            Employee.objects.filter(workplace_id=wid, is_active=True).order_by("pk").values("id", "name")
        ),
        shifts=list(ShiftType.objects.filter(workplace_id=wid).order_by("pk").values("id", "code")),
    ))


@api_view(["PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def company_rule(request, wid, kind):
    membership = member(request, wid, manager=True)
    if request.method == "DELETE":
        delete_company_rule(request, membership, kind)
        return Response(status=204)
    data = request.data if isinstance(request.data, dict) else {}
    if set(data) - {"parameters", "expected_revision"}:
        return Response({"message": "parameters만 입력하세요."}, status=400)
    return Response(company_rule_data(save_company_rule(request, membership, kind, data.get("parameters"))))


urlpatterns = [
    path("rule-catalog/", rule_catalog),
    path("law-rules/", law_rules),
    path("law-rules/sources/", law_sources),
    path("law-rules/evaluation/", law_evaluation),
    path("law-rules/<str:kind>/", law_rule),
    path("policy-rules/", company_rules),
    path("policy-rules/<str:kind>/", company_rule),
]
