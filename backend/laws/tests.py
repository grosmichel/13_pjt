"""laws 앱 테스트. 실제 API 대신 httpx.MockTransport 로 응답을 흉내 낸다 (네트워크·인증키 불필요)."""
import json
from unittest import mock

import httpx
from django.test import TestCase, override_settings

from laws import services

SEARCH_PAYLOAD = {
    "LawSearch": {
        "totalCnt": "1",
        "law": [{
            "법령명한글": "근로기준법", "법령ID": "001872", "법령일련번호": "286771", "법령구분명": "법률",
            "소관부처명": "고용노동부", "시행일자": "20270610", "공포일자": "20261209", "공포번호": "21000",
            "현행연혁코드": "현행",
        }],
    }
}

DETAIL_PAYLOAD = {
    "법령": {
        "기본정보": {"법령명_한글": "근로기준법", "법령ID": "001872", "시행일자": "20270610", "공포일자": "20261209", "공포번호": "21000"},
        "조문": {"조문단위": [
            {"조문여부": "전문", "조문내용": "제4장 근로시간과 휴식"},
            {"조문여부": "조문", "조문번호": "50", "조문제목": "근로시간", "조문내용": "제50조(근로시간)", "조문시행일자": "20270610",
             "항": [{"항번호": "①", "항내용": "① 1주 간의 근로시간은 휴게시간을 제외하고 40시간을 초과할 수 없다."},
                   {"항번호": "②", "항내용": "② 1일의 근로시간은 휴게시간을 제외하고 8시간을 초과할 수 없다."}]},
            {"조문여부": "조문", "조문번호": "54", "조문제목": "휴게", "조문내용": "제54조(휴게)", "조문시행일자": "20261210",
             "항": {"항번호": "①", "항내용": "① 사용자는 근로시간이 4시간인 경우에는 30분 이상, 8시간인 경우에는 1시간 이상의 휴게시간을 근로시간 도중에 주어야 한다."}},
            {"조문여부": "조문", "조문번호": "43", "조문가지번호": "2", "조문제목": "체불사업주 명단 공개", "조문내용": "제43조의2(체불사업주 명단 공개)"},
        ]},
    }
}


class FakeLawApi:
    """경로별로 정해진 응답을 돌려주고, 받은 요청을 기록한다."""

    def __init__(self, status_code=200, body=None, text=None):
        self.status_code = status_code
        self.body = body
        self.text = text
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        if self.text is not None:
            return httpx.Response(self.status_code, text=self.text)
        body = self.body
        if body is None:
            body = SEARCH_PAYLOAD if request.url.path.endswith("lawSearch.do") else DETAIL_PAYLOAD
        return httpx.Response(self.status_code, content=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                              headers={"Content-Type": "application/json"})


@override_settings(LAW_API_OC="test-oc-secret")
class LawApiTests(TestCase):
    def call(self, url, fake=None):
        fake = fake or FakeLawApi()
        with mock.patch.object(services, "DEFAULT_TRANSPORT", httpx.MockTransport(fake)), \
                mock.patch.object(services, "RETRY_BACKOFF_SECONDS", 0):
            return self.client.get(url), fake

    def test_search_returns_normalized_results(self):
        res, fake = self.call("/api/v1/laws/?query=근로기준법")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["results"][0]["mst"], "286771")
        self.assertEqual(body["results"][0]["effective_date"], "2027-06-10")
        self.assertEqual(fake.requests[0].url.params["query"], "근로기준법")

    def test_search_requires_query(self):
        res, fake = self.call("/api/v1/laws/")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(fake.requests, [])

    def test_detail_returns_only_articles_50_and_54(self):
        res, fake = self.call("/api/v1/laws/labor-standards/")
        self.assertEqual([r.url.path.rsplit("/", 1)[-1] for r in fake.requests], ["lawSearch.do", "lawService.do"])
        self.assertEqual(fake.requests[1].url.params["MST"], "286771")  # 검색으로 찾은 현행 MST
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["basic"]["law_name"], "근로기준법")
        self.assertEqual([a["article_number"] for a in body["articles"]], ["50", "54"])  # 장 제목·제43조의2 제외
        self.assertEqual(len(body["articles"][1]["paragraphs"]), 1)  # 항이 단일 객체여도 리스트로

    def test_detail_article_filter(self):
        res, _ = self.call("/api/v1/laws/labor-standards/?article=50")
        articles = res.json()["articles"]
        self.assertEqual(len(articles), 1)
        self.assertIn("40시간", articles[0]["paragraphs"][0]["content"])

    def test_detail_other_article_is_404(self):
        res, _ = self.call("/api/v1/laws/labor-standards/?article=43의2")
        self.assertEqual(res.status_code, 404)

    def test_detail_unknown_article_is_404(self):
        res, _ = self.call("/api/v1/laws/labor-standards/?article=999")
        self.assertEqual(res.status_code, 404)

    def test_detail_non_numeric_mst_is_400(self):
        res, fake = self.call("/api/v1/laws/labor-standards/?mst=abc")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(fake.requests, [])

    @override_settings(LAW_API_OC="")
    def test_missing_key_is_503(self):
        res, _ = self.call("/api/v1/laws/?query=근로기준법")
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.json(), {"error_code": "LAW_API_CONFIG_MISSING"})

    def test_auth_failure_is_502_without_key_leak(self):
        res, _ = self.call("/api/v1/laws/?query=근로기준법", FakeLawApi(status_code=401, text="denied"))
        self.assertEqual(res.status_code, 502)
        self.assertEqual(res.json()["error_code"], "LAW_API_AUTH_FAILED")
        self.assertNotIn("test-oc-secret", res.content.decode("utf-8"))

    def test_not_subscribed_html(self):
        res, _ = self.call("/api/v1/laws/labor-standards/", FakeLawApi(text="<html>미신청 API 입니다</html>"))
        self.assertEqual(res.json()["error_code"], "LAW_API_NOT_SUBSCRIBED")

    def test_server_error_is_retried(self):
        fake = FakeLawApi(status_code=503, text="busy")
        res, _ = self.call("/api/v1/laws/?query=근로기준법", fake)
        self.assertEqual(res.status_code, 502)
        self.assertEqual(len(fake.requests), services.MAX_RETRIES + 1)

    def test_detail_with_mst_skips_search(self):
        res, fake = self.call("/api/v1/laws/labor-standards/?mst=285279")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(fake.requests), 1)
        self.assertEqual(fake.requests[0].url.params["MST"], "285279")

    def test_detail_law_not_found(self):
        res, _ = self.call("/api/v1/laws/labor-standards/", FakeLawApi(body={"LawSearch": {"totalCnt": "0"}}))
        self.assertEqual(res.status_code, 502)
        self.assertEqual(res.json()["error_code"], "LAW_NOT_FOUND")
