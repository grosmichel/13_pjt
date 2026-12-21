from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .services import LawApiError, get_labor_standards, search_laws

# 오류 코드 -> HTTP 상태. 설정 누락은 503, 외부 API 문제는 502
ERROR_STATUS = {
    "LAW_API_CONFIG_MISSING": status.HTTP_503_SERVICE_UNAVAILABLE,
    "LAW_API_AUTH_FAILED": status.HTTP_502_BAD_GATEWAY,
    "LAW_API_NOT_SUBSCRIBED": status.HTTP_502_BAD_GATEWAY,
    "LAW_API_REQUEST_FAILED": status.HTTP_502_BAD_GATEWAY,
    "LAW_API_INVALID_RESPONSE": status.HTTP_502_BAD_GATEWAY,
    "LAW_NOT_FOUND": status.HTTP_502_BAD_GATEWAY,
}


def error_response(exc):
    return Response({"error_code": exc.code}, status=ERROR_STATUS.get(exc.code, status.HTTP_502_BAD_GATEWAY))


@api_view(["GET"])
def law_search(request):
    query = request.query_params.get("query", "").strip()
    if not query:
        return Response({"query": ["검색할 법령명을 입력하세요."]}, status=status.HTTP_400_BAD_REQUEST)
    page = request.query_params.get("page", "1")
    if not page.isdigit() or int(page) < 1:
        return Response({"page": ["1 이상의 정수여야 합니다."]}, status=status.HTTP_400_BAD_REQUEST)
    try:
        return Response(search_laws(query, int(page)))
    except LawApiError as exc:
        return error_response(exc)


@api_view(["GET"])
def labor_standards(request):
    """근로기준법 제50조·제54조. ?article=50 으로 한 조문만, ?mst= 로 특정 버전 지정(생략 시 현행본)."""
    mst = request.query_params.get("mst", "").strip() or None
    if mst and not mst.isdigit():
        return Response({"mst": ["법령일련번호(MST)는 숫자여야 합니다."]}, status=status.HTTP_400_BAD_REQUEST)
    article = request.query_params.get("article", "").strip() or None
    try:
        result = get_labor_standards(article, mst)
    except LawApiError as exc:
        return error_response(exc)
    if article and not result["articles"]:
        return Response({"article": [f"제{article}조를 찾을 수 없습니다 (조회 가능: 제50조, 제54조)."]},
                        status=status.HTTP_404_NOT_FOUND)
    return Response(result)
