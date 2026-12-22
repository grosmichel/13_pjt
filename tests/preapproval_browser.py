"""격리된 실험 DB에서 사전 신청과 공동 확정까지 검사한다. 고정 응답은 AI 성능 증거가 아니다."""

import sqlite3
from contextlib import closing

from bridge import Bridge, ResponseDouble, exercise
from browser import url


class LeaveResponses(ResponseDouble):
    def reply(self, request):
        # 두 직원과 하루짜리 D 교대만 있는 고정 사례의 응답을 재생한다.
        op = request["operation"]
        assert [e["id"] for e in request["employees"]] == [1, 2]
        assert all("name" not in e for e in request["employees"])
        assert request["start_date"] == request["end_date"] == "2027-01-04"
        base = {"employee_id": 1, "work_date": "2027-01-04", "shift_id": 1}
        changed = dict(base, employee_id=2)
        echo = {
            key: request[key]
            for key in (
                "schema_version",
                "input_hash",
                "request_id",
                "workplace_id",
                "revision",
            )
        }
        response = dict(
            echo,
            status="FEASIBLE",
            mock=False,
            solver_run=True,
            validation={"pass": True},
            assignments=[base],
            relax_preference_ids=[],
        )
        if request["mode"] == "LEAVE_CHECK":
            assert request["event"]["parameters"]["pending_ids"] == [1]
            assert [row["employee_id"] for row in request["approved_leave"]] == [1]
            response["assignments"] = [changed]
            if op == "calculate":
                response.update(assignments=[], proposals=[{"assignments": [changed]}])
        else:
            assert op == "generate" and not request["approved_leave"]
        self.server.history.append(op)
        return response


class LeaveBridge(Bridge):
    def __init__(self):
        super().__init__(LeaveResponses)
        self.history = []

    def prepare(self, manage, password):
        # 테스트 계정은 새 임시 DB에만 생성한다.
        script = f"""
from planner.test_solver import sample_office
from planner.models import LeaveGrant, StaffingDemand
from datetime import timedelta
workplace,owner,s,staff,rows,_=sample_office()
LeaveGrant.objects.create(employee_id=rows[0]['employee_id'], granted_minutes=480,granted_date=s.start_date,expiry_date=s.end_date)
LeaveGrant.objects.create(employee_id=rows[0]['employee_id'], granted_minutes=840,
                          granted_date=s.end_date+timedelta(days=1), expiry_date=s.end_date+timedelta(days=2))
for offset in (1, 2):
    StaffingDemand.objects.create(workplace=workplace, shift_id=rows[0]['shift_id'],
                                  work_date=s.end_date+timedelta(days=offset), minimum_staff=1,
                                  target_staff=1, skill_requirements={{}})
s.delete()
for user in [owner,*staff]:
    user.set_password({password!r})
    user.save()

"""
        manage("shell", script=script)

    def inspect(self, browser, password, db):
        page = browser.new_page(locale="ko-KR", timezone_id="Asia/Seoul")
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "response",
            lambda r: (
                errors.append((r.url, r.status))
                if r.status >= 400 and not r.url.endswith("/auth/me/")
                else None
            ),
        )
        page.on("dialog", lambda d: d.accept("브라우저 검증용 처리 사유") if d.type == "prompt" else d.accept())

        def button(name):
            page.get_by_role("button", name=name, exact=True).click()

        def login(name, target=page):
            if not target.url.endswith("/login") and target.url.startswith(url):
                target.get_by_role("button", name="로그아웃", exact=True).click()
                target.wait_for_url("**/login")
            staff = name != "owner"
            target.set_viewport_size(dict(width=360 if staff else 1366, height=850))
            target.goto(url + "/login")
            target.locator("input").first.fill(name)
            target.locator("input").last.fill(password)
            target.get_by_role("button", name="로그인", exact=True).click()
            target.get_by_role("button", name="직원으로 입장" if staff else "관리자로 입장", exact=True).click()
            target.wait_for_url("**/my-schedule" if staff else "**/dashboard", wait_until="networkidle")

        def go(path):
            page.goto(url + path, wait_until="networkidle")
            assert page.evaluate(
                "document.documentElement.scrollWidth<=innerWidth"
            ), path

        def link(name):
            page.get_by_role("link", name=name, exact=True).click()

        def query(sql):
            with closing(sqlite3.connect(db)) as conn:
                return conn.execute(sql).fetchall()

        try:
            login("staff0")
            go("/my-leaves")
            button("예정표 전 사전 신청")
            page.locator("input[type=datetime-local]").first.fill("2027-01-04T06:00")
            page.locator("input[type=datetime-local]").last.fill("2027-01-04T14:00")
            button("+ 예상 교대 추가")
            page.get_by_label("예상 교대", exact=True).select_option(index=1)
            button("사전 신청")
            page.get_by_text("승인을 요청했습니다.").wait_for()
            assert query("select status,requested_minutes from leave_request") == [
                ("pending", 420)
            ]
            login("owner")
            go("/leaves")
            button("신청 기간으로 초안 준비")
            button("분석용 초안 생성")
            page.get_by_text("이 초안으로 휴가 대안 비교").wait_for()
            button("영향 분석")
            link("승인 전 대안 비교")
            button("조율 요청 등록")
            button("대안 계산 요청")
            page.get_by_text("대안별 영향 비교").wait_for()
            assert not page.get_by_role("button", name="선택 및 동의 요청").count()
            assert not query("select * from leave_transaction")
            assert query("select status from schedule_version") == [("draft",)]
            link("근무표 보기")
            page.locator("a[href^='/schedules/']").filter(
                has_text="상세 보기"
            ).first.click()
            button("실험용 확정")
            page.get_by_text("근무표를 확정했습니다.").wait_for()
            go("/leaves")
            link("승인 전 조율")
            button("조율 요청 등록")
            button("대안 계산 요청")
            button("선택 및 동의 요청")
            page.get_by_text("대상자 전원의 동의가 필요합니다.").wait_for()
            detail = page.url[len(url) :]
            for name in ("staff0", "staff1"):
                login(name)
                go("/my-consents")
                button("동의")
                page.get_by_text("응답을 기록했습니다.").wait_for()
                assert not query("select * from leave_transaction")
            employee_page = browser.new_page(locale="ko-KR", timezone_id="Asia/Seoul")
            employee_page.set_default_timeout(6500)
            employee_page.clock.install(time="2027-01-04T02:00:00Z")
            login("staff1", employee_page)
            employee_page.goto(url + "/my-schedule", wait_until="networkidle")
            employee_page.get_by_role("button", name="2027-01-04 휴무", exact=True).wait_for()
            def calendar_reply(response):
                return "/my-calendar/" in response.url and response.status == 200

            with employee_page.expect_response(calendar_reply):
                employee_page.clock.fast_forward(31000)
            assert employee_page.get_by_role("button", name="2027-01-04 휴무", exact=True).get_attribute("aria-pressed") == "true"
            for width in (320, 360, 390, 430, 768, 1024, 1280, 1366, 1440, 1920):
                employee_page.set_viewport_size({"width": width, "height": 850})
                assert employee_page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
            login("owner")
            go(detail)
            button("재계산 후 휴가 승인·차감 및 확정")
            page.get_by_text("완료", exact=True).first.wait_for()
            assert query("select status from leave_request") == [("approved",)]
            assert query("select amount_minutes from leave_transaction") == [(-420,)]
            assert query(
                "select status from schedule_version order by version_number"
            ) == [("superseded",), ("confirmed",)]
            assert query(
                "select a.employee_id from shift_assignment a join schedule_version v on a.version_id=v.id where v.status='confirmed'"
            ) == [(2,)]
            employee_page.bring_to_front()
            employee_page.evaluate("window.dispatchEvent(new Event('focus'))")
            employee_page.get_by_role("button", name="2027-01-04 D", exact=True).click()
            employee_page.get_by_text("D · 06:00 ~ 14:00", exact=True).wait_for()
            employee_page.context.set_offline(True)
            employee_page.clock.fast_forward(31000)
            employee_page.get_by_text("최신 배정을 불러오지 못해 이전 조회 결과를 표시합니다.", exact=False).wait_for()
            assert employee_page.get_by_text("D · 06:00 ~ 14:00", exact=True).is_visible()
            with employee_page.expect_response(calendar_reply):
                employee_page.context.set_offline(False)
                employee_page.bring_to_front()
                employee_page.evaluate("window.dispatchEvent(new Event('focus'))")
            assert employee_page.get_by_role("button", name="2027-01-04 D", exact=True).get_attribute("aria-pressed") == "true"
            employee_page.close()
            assert self.history == ["generate"] * 3 + ["calculate"] * 2 + [
                "finalize"
            ], self.history
            go("/schedules")
            page.locator("a[href^='/schedules/']").filter(
                has_text="상세 보기"
            ).first.click()
            page.get_by_text("이전 배정과 비교", exact=True).click()
            page.get_by_label("비교 버전").select_option(index=1)
            page.get_by_text("기준 → 현재 · 변경 2건", exact=True).wait_for()
            login("staff0")
            for day in ("2027-01-05", "2027-01-06"):
                go("/my-leaves")
                button("예정표 전 사전 신청")
                page.locator("input[type=datetime-local]").first.fill(day + "T06:00")
                page.locator("input[type=datetime-local]").last.fill(day + "T14:00")
                button("+ 예상 교대 추가")
                page.get_by_label("예상 교대", exact=True).select_option(index=1)
                button("사전 신청")
                page.get_by_text("승인을 요청했습니다.").wait_for()
                if day.endswith("05"):
                    button("신청 철회")
                    page.get_by_text("처리 내역을 저장했습니다.").wait_for()
            login("owner")
            go("/leaves")
            button("반려")
            page.get_by_text("처리 내역을 저장했습니다.").wait_for()
            assert query("select status from leave_request order by id") == [
                ("approved",), ("cancelled",), ("rejected",),
            ]
            assert query("select amount_minutes from leave_transaction") == [(-420,)]
            assert not errors, errors
            print(
                "PASS staff leave -> draft -> preview only -> confirmed base -> both consents -> approved, one debit of 420 min and new confirmed version (HTTP double)"
            )
        except Exception:
            print(
                page.url,
                page.locator("body").inner_text()[-1100:],
                self.history,
                errors,
            )
            raise


class GenerateBridge(LeaveBridge):
    def inspect(self, browser, password, db):
        page = browser.new_page(locale="ko-KR")
        page.goto(url + "/login")
        page.get_by_label("아이디").fill("owner")
        page.get_by_label("비밀번호").fill(password)
        page.get_by_role("button", name="로그인", exact=True).click()
        page.get_by_role("button", name="관리자로 입장", exact=True).click()
        page.wait_for_url("**/dashboard")
        page.goto(url + "/schedules/create")
        page.get_by_label("시작일").fill("2027-01-04")
        page.get_by_label("종료일").fill("2027-01-04")
        page.get_by_text("직원별 가능 시간", exact=True).click()
        page.get_by_role("combobox", name="직원 선택", exact=True).select_option(index=1)
        page.get_by_text("D 06:00 ~ 14:00", exact=True).wait_for()
        page.get_by_role("button", name="근무표 생성", exact=True).click()
        page.wait_for_url("**/schedules/*?version=*")
        page.get_by_text("실험 결과", exact=True).wait_for()
        page.get_by_role("table").wait_for()
        assert self.history == ["generate"], self.history
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute("select status from schedule_version").fetchall() == [("draft",)]
            assert conn.execute("select count(*) from shift_assignment").fetchone() == (1,)
        page.on("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="버전 폐기", exact=True).click()
        page.get_by_text("선택한 버전을 폐기했습니다.", exact=True).wait_for()
        assert "?version=" not in page.url
        assert not page.get_by_role("combobox", name="근무표 버전", exact=True).count()
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute("select status from schedule_version").fetchall() == [("discarded",)]
            assert conn.execute("select count(*) from shift_assignment").fetchone() == (1,)
        print("PASS create schedule -> one generate request -> draft grid -> selected version discarded, data preserved (HTTP double)")


if __name__ == "__main__":
    exercise(LeaveBridge())
    exercise(GenerateBridge())
