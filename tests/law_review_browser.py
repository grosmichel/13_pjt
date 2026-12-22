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
        refresh = page.get_by_role("button", name="현행 법령 갱신", exact=True)
        start = page.get_by_label("조회 시작일")
        assert refresh.is_visible() and not refresh.is_enabled()
        assert not start.is_visible()

        def with_law_configured(route):
            response = route.fetch()
            data = response.json()
            data["configured"]["law"] = True
            route.fulfill(response=response, json=data)

        page.route("**/law-review/", with_law_configured)
        page.route("**/law-review/sync/", lambda route: route.fulfill(json={}))
        page.reload()
        page.get_by_text("조회 기간 변경", exact=True).click()
        today = date.fromisoformat(start.input_value())
        end = page.get_by_label("조회 종료일")
        start.fill("2027-02-01")
        end.fill("2027-02-28")
        with page.expect_request("**/law-review/sync/") as request:
            refresh.click()
        assert request.value.post_data_json == {
            "start_date": today.isoformat(), "end_date": (today + timedelta(days=31)).isoformat(),
        }
        page.get_by_text("공식 원문 동기화를 완료했습니다.", exact=True).wait_for()
        with page.expect_request("**/law-review/sync/") as request:
            page.get_by_role("button", name="선택한 기간 갱신", exact=True).click()
        assert request.value.post_data_json == {"start_date": "2027-02-01", "end_date": "2027-02-28"}
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_text("공식 원문 동기화를 완료했습니다.", exact=True).wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        print("PASS law review browser: proposal, approval, credentials, default and custom ranges, 390px")


if __name__ == "__main__":
    exercise(LawReviewBridge())
