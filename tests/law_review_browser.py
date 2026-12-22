"""격리 DB에서 검토 보드와 실제 승인 버튼을 시험한다."""

from datetime import date, timedelta

from bridge import Bridge, exercise
from browser import url


class LawReviewBridge(Bridge):
    def prepare(self, manage, password):
        manage("shell", script=f"""
from datetime import date
from unittest.mock import patch
from django.conf import settings
from lawreview import services
from planner.models import Membership, User, Workplace
from planner.test_lawreview import answer, sample_articles
import json
reviewer = User.objects.create_user(username="law_browser", password={password!r}, is_staff=True)
site = Workplace.objects.create(name="Legal review test", industry="Test", headcount=0, work_system="Day", revision=0)
Membership.objects.create(user=reviewer, workplace=site, role="manager", is_active=True)
settings.LAW_LLM_MODEL = "browser-test-double"
with patch("lawreview.services.fetch_laws", return_value=sample_articles()):
    services.sync_sources(date(2027, 1, 4), date(2027, 1, 4))
with patch("lawreview.extraction.gms_chat", return_value=json.dumps(answer(), ensure_ascii=False)):
    services.analyze_latest()
""")

    def inspect(self, browser, password, db):
        page = browser.new_page(locale="ko-KR", viewport={"width": 1280, "height": 900})
        page.goto(url + "/login")
        page.get_by_label("아이디").fill("law_browser")
        page.get_by_label("비밀번호").fill(password)
        page.get_by_role("button", name="로그인", exact=True).click()
        page.get_by_role("button", name="관리자로 입장").click()
        page.goto(url + "/policies")
        page.get_by_role("heading", name="법령 검토", exact=True).wait_for()
        page.get_by_text("변경 검토", exact=True).click()
        page.get_by_text("초기 제안", exact=True).wait_for()
        page.get_by_label("검토 의견").fill("원문과 적용 대상을 확인했습니다.")
        page.get_by_role("button", name="승인", exact=True).click()
        page.get_by_text("승인 기록을 저장했습니다.", exact=True).wait_for()
        refresh = page.get_by_role("button", name="현행 법령 불러오기", exact=True)
        sync = page.get_by_role("button", name="선택한 기간 갱신", exact=True)
        start = page.get_by_label("조회 시작일")
        assert refresh.is_visible() and not refresh.is_enabled()
        assert not start.is_visible()
        assert page.get_by_role("button", name="LLM 분석", exact=True).count() == 0
        assert page.locator("summary").all_text_contents().index("변경 검토") < page.locator("summary").all_text_contents().index("현재 규칙")

        def with_law_configured(route):
            response = route.fetch()
            data = response.json()
            data["configured"]["law"] = True
            data["configured"]["llm"] = True
            route.fulfill(response=response, json=data)

        page.route("**/law-review/", with_law_configured)
        page.route("**/law-review/sync/", lambda route: route.fulfill(json={}))
        page.route("**/law-review/analyze/", lambda route: route.fulfill(json={}))
        page.reload()
        page.get_by_text("기간별 검증본 갱신", exact=True).click()
        today = date.fromisoformat(start.input_value())
        end = page.get_by_label("조회 종료일")
        with page.expect_request("**/law-review/sync/") as request, page.expect_request("**/law-review/analyze/") as analysis:
            sync.click()
        assert request.value.post_data_json == {
            "start_date": today.isoformat(), "end_date": (today + timedelta(days=31)).isoformat(),
        }
        assert analysis.value.post_data_json == {}
        page.get_by_text("검증본과 규칙 검토 제안을 준비했습니다.", exact=True).wait_for()
        start.fill("2027-02-01")
        end.fill("2027-02-28")
        with page.expect_request("**/law-review/sync/") as request:
            page.get_by_role("button", name="선택한 기간 갱신", exact=True).click()
        assert request.value.post_data_json == {"start_date": "2027-02-01", "end_date": "2027-02-28"}
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_text("검증본과 규칙 검토 제안을 준비했습니다.", exact=True).wait_for()
        page.unroute("**/law-review/sync/")
        page.route("**/law-review/sync/", lambda route: route.fulfill(
            status=502, json={"detail": "본문 시행일 불일치"},
        ))
        page.route("**/law-review/preview/period/", lambda route: route.fulfill(json={"laws": [{
            "law_id": "001872", "name": "근로기준법", "announced_at": "2026-06-09",
            "effective_date": "2027-06-10", "source_url": "https://www.law.go.kr/법령/근로기준법",
            "articles": [{"number": "50", "effective_date": None, "content": "조회용 원문"}],
        }]}))
        sync.click()
        page.get_by_role("heading", name="선택 기간의 공식 시행본").wait_for()
        page.get_by_role("link", name="근로기준법 · 2027-06-10 시행 원문").wait_for()
        page.get_by_text("기간별 검증본을 저장하지 못했습니다.", exact=False).wait_for()
        analysis = {
            "id": 42, "status": "pending", "saved_at": "2026-12-22T00:00:00Z",
            "laws": [{"law_id": "001872", "name": "근로기준법", "articles": []}],
            "proposal": {"variables": [{"name": "daily_work_limit", "value": "8시간",
                "evidence": [{"source": "001872/50/2026-12-10/286771", "quote": "조회용 근거"}]}],
                "questions": [], "unsupported": []}, "reused": False,
        }
        page.route("**/law-review/preview/analyze/", lambda route: route.fulfill(json=analysis))
        page.route("**/law-review/preview/42/decision/", lambda route: route.fulfill(json={
            **analysis, "status": "approved", "decided_at": "2026-12-22T00:01:00Z",
            "decided_by": 1, "decision_note": "원문과 조건을 확인했습니다.",
        }))
        refresh.click()
        page.get_by_text("8시간", exact=True).wait_for()
        page.get_by_role("button", name="일일 기본 근로시간 근거 보기").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_text("조회용 근거").wait_for()
        dialog.get_by_role("button", name="닫기").click()
        assert page.get_by_role("button", name="공식 원문 조회 접기").count() == 0
        page.get_by_text("공식 원문 조회", exact=True).click()
        assert not page.get_by_role("heading", name="근무표에 필요한 법령 근거").is_visible()
        page.get_by_text("공식 원문 조회", exact=True).click()
        assert page.get_by_role("heading", name="근무표에 필요한 법령 근거").is_visible()
        page.get_by_role("button", name="변경 검토로 이동").click()
        page.get_by_label("근거 검토 의견").fill("원문과 조건을 확인했습니다.")
        with page.expect_request("**/law-review/preview/42/decision/") as request:
            page.get_by_role("button", name="근거 검토 승인").click()
        assert request.value.post_data_json["decision"] == "approved"
        page.get_by_text("근거 검토 승인 기록을 저장했습니다.").wait_for()
        page.get_by_text("근거 검토 승인 완료", exact=True).wait_for()
        page.get_by_role("heading", name="승인된 법령 근거").wait_for()
        assert page.locator("dd").get_by_text("8시간", exact=True).is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        print("PASS law review browser: approval, sync ranges, preview after sync failure, 390px")


if __name__ == "__main__":
    exercise(LawReviewBridge())
