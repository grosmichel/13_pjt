"""역할별 화면을 격리 Chrome에서 확인하고 합성 데이터 화면을 저장한다."""
from pathlib import Path
import os

from bridge import Bridge, exercise
from browser import url


class RoleScreens(Bridge):
    def prepare(self, manage, password):
        manage("shell", script=f"""
from datetime import date, datetime, time, timedelta
from django.utils import timezone
from planner.test_solver import sample_office
from planner.models import Employee, LeaveRequest, Post, ScheduleVersion, ShiftAssignment, ShiftType

site, owner, schedule, staff, _, _ = sample_office()
site.name = '푸른정원 서비스팀'
site.save(update_fields=['name'])
owner.is_staff = True
for user in [owner, *staff]:
    user.set_password({password!r})
    user.save()
for employee, name in zip(Employee.objects.filter(workplace=site).order_by('id'), ['시연 직원 01', '시연 직원 02']):
    employee.name = name
    employee.save(update_fields=['name'])
schedule.end_date = date(2027, 1, 31)
schedule.status = 'confirmed'
schedule.save()
version = ScheduleVersion.objects.create(
    schedule=schedule, version_number=1, status='confirmed', solver_status='FEASIBLE',
    input_snapshot={{'data_origin': 'synthetic'}}, metrics={{'demo_only': True}},
    applied_rule_snapshot={{}},
)
day = ShiftType.objects.get(workplace=site)
day.code = '주간'
day.save(update_fields=['code'])
evening = ShiftType.objects.create(
    workplace=site, code='오후', start_time=time(14), end_time=time(22),
    break_minutes=60, break_start=time(18), cross_midnight=False,
)
employees = list(Employee.objects.filter(workplace=site).order_by('id'))
ShiftAssignment.objects.bulk_create([
    ShiftAssignment(version=version, employee=employee, shift=day if i % 2 == 0 else evening, is_locked=False,
                    work_date=schedule.start_date + timedelta(days=i))
    for employee in employees for i in (0, 1, 2, 3, 7, 8, 9, 10, 14, 15, 16, 17, 21, 22, 23, 24)
    if not (employee == employees[0] and i == 7)
])
leave_day = schedule.start_date + timedelta(days=7)
LeaveRequest.objects.create(
    employee=employees[0], start_at=timezone.make_aware(datetime.combine(leave_day, time(6))),
    end_at=timezone.make_aware(datetime.combine(leave_day, time(14))),
    requested_minutes=420, leave_type='annual', status='approved',
)
Post.objects.create(workplace=site, author=owner, category='notice', title='1월 근무표 확인 안내',
                    content='개인 달력에서 이번 달 근무시간과 휴가를 확인하세요.')
Post.objects.create(workplace=site, author=employees[0].membership.user,
                    title='교대 인수인계 시간 안내', content='교대 시작 전에 인수인계 기록을 확인해 주세요.')
""")

    def inspect(self, browser, password, db):
        folder = Path(os.environ["UI_EVIDENCE"])
        folder.mkdir(parents=True, exist_ok=True)
        widths = (320, 360, 390, 430, 768, 1024, 1280, 1366, 1440, 1920)
        for manager in (True, False):
            page = browser.new_page(locale="ko-KR", timezone_id="Asia/Seoul")
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("response", lambda response: errors.append(f"{response.status} {response.url}")
                    if response.status >= 400 and not response.url.endswith("/auth/me/") else None)
            page.clock.set_fixed_time("2027-01-06T02:00:00Z")
            page.goto(url + "/login")
            page.get_by_label("아이디").wait_for()
            color = """() => ['form.card', 'form input'].map(selector =>
                getComputedStyle(document.querySelector(selector)).backgroundColor)"""
            assert page.locator("html").get_attribute("data-theme") == "dark"
            dark_colors = page.evaluate(color)
            assert dark_colors[0] != dark_colors[1]
            if manager:
                page.set_viewport_size({"width": 390, "height": 870})
                page.screenshot(path=str(folder / "login-dark-390.png"), animations="disabled")
            page.get_by_role("button", name="라이트 모드로 전환").click()
            assert page.evaluate(color) != dark_colors
            page.reload(wait_until="networkidle")
            assert page.locator("html").get_attribute("data-theme") == "light"
            page.get_by_role("button", name="다크 모드로 전환").click()
            assert page.evaluate(color) == dark_colors
            page.get_by_label("아이디").fill("owner" if manager else "staff0")
            page.get_by_label("비밀번호").fill(password)
            page.get_by_role("button", name="로그인", exact=True).click()
            page.get_by_role("button", name="관리자로 입장" if manager else "직원으로 입장").click()
            home = "/dashboard" if manager else "/my-schedule"
            page.wait_for_url("**" + home, wait_until="networkidle")
            page.get_by_role("button", name="라이트 모드로 전환").wait_for()
            assert page.locator("html").get_attribute("data-theme") == "dark"
            routes = (
                [("/dashboard", "manager-dashboard"), ("/schedules/1", "manager-schedule"),
                 ("/schedules", "manager-periods"), ("/schedules/create", "manager-create"),
                 ("/employees", "manager-employees"), ("/settings/shifts", "manager-shifts"),
                 ("/settings/demands", "manager-demand"), ("/my-preferences", "manager-preferences"),
                 ("/leaves", "manager-leaves"), ("/adjustments", "manager-adjustments"),
                 ("/policies", "manager-policies"), ("/datasets", "manager-datasets"),
                 ("/data-management", "manager-data"), ("/workplaces", "manager-workplaces"),
                 ("/workplace-board/create", "manager-notice-editor")]
                if manager else
                [("/my-schedule", "employee-calendar"), ("/workplace-board", "employee-board"),
                 ("/workplace-board/1", "employee-notice"), ("/workplace-board/create", "employee-post-editor"),
                 ("/my-leaves", "employee-leaves"), ("/my-preferences", "employee-preferences"),
                 ("/my-consents", "employee-consents"), ("/account", "employee-account"),
                 ("/workplaces", "employee-workplaces"), ("/community", "employee-community"),
                 ("/community/create", "employee-public-editor")]
            )
            for path, label in routes:
                page.goto(url + path, wait_until="networkidle")
                assert page.url.endswith(path), page.url
                if path == "/my-schedule":
                    page.get_by_role("heading", name="오늘의 근무").wait_for()
                    page.get_by_text("1월 근무표 확인 안내", exact=True).wait_for()
                    page.get_by_role("button", name="이전 달").click()
                    page.get_by_text("2026년 12월", exact=True).wait_for()
                    page.get_by_role("button", name="다음 달").click()
                    page.get_by_text("2027년 1월", exact=True).wait_for()
                    page.get_by_role("button", name="2027-01-06 주간", exact=True).click()
                if path == "/schedules/1":
                    page.get_by_role("table").wait_for()
                for width in widths:
                    page.set_viewport_size({"width": width, "height": 870})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (path, width)
                    if label and width in (390, 1366):
                        page.screenshot(path=str(folder / f"{label}-{width}.png"), animations="disabled")
            if not manager:
                page.goto(url + "/employees")
                page.wait_for_url("**/my-schedule")
            assert not errors, errors
            page.close()
        print("PASS both themes, persisted setting, role UI, scoped notice, calendar detail and 10 viewport widths")


if __name__ == "__main__":
    exercise(RoleScreens())
