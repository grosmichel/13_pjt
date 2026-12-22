"""별도 실험 DB와 임시 암호를 사용하는 브라우저 통합 검사."""

from pathlib import Path
import os, subprocess, secrets, sys, tempfile, time, urllib.request
from email import policy
from email.parser import BytesParser
import re
from playwright.sync_api import sync_playwright

base = Path(__file__).resolve().parents[1]
backend = base / "backend"
frontend = base / "frontend"
python = os.getenv("BACKEND_PYTHON", sys.executable)
frontend_port = os.getenv("BROWSER_FRONTEND_PORT", "5173")
backend_port = os.getenv("BROWSER_BACKEND_PORT", "8000")
url = f"http://127.0.0.1:{frontend_port}"
backend_url = f"http://127.0.0.1:{backend_port}"


def inspect_ui(browser, password, mailbox):
    page = browser.new_page(
        locale="ko-KR", timezone_id="Asia/Seoul", viewport=dict(width=1366, height=900)
    )
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "response",
        lambda r: (
            errors.append((r.status, r.url))
            if r.status >= 400 and not r.url.endswith("/auth/me/")
            else None
        ),
    )
    page.on("dialog", lambda d: d.accept())

    def capture(name):
        # 임시 합성 A사 화면만 저장한다. 로그인·외부 실제 자료는 캡처하지 않는다.
        page.locator(".message").filter(has_text="처리 중입니다").first.wait_for(
            state="hidden"
        )
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
        if os.getenv("UI_EVIDENCE"):
            folder = Path(os.environ["UI_EVIDENCE"])
            folder.mkdir(parents=True, exist_ok=True)
            page.screenshot(
                path=str(folder / (name + ".png")),
                full_page=True,
                animations="disabled",
            )

    def button(name):
        page.get_by_role("button", name=name, exact=True).first.click()

    def go(path):
        page.goto(url + path, wait_until="networkidle")
        assert page.url.startswith(url + path), page.url
        assert not page.locator(".error").count(), page.locator("body").inner_text()[
            -350:
        ]
        print("GET", path, flush=True)

    def login(user, role):
        go("/login")
        page.locator("input").first.fill(user)
        page.locator("input").last.fill(password)
        button("로그인")
        button("직원으로 입장" if role == "직원" else "관리자로 입장")
        page.wait_for_url("**/my-schedule" if role == "직원" else "**/dashboard", wait_until="networkidle")

    try:
        login("demo_a_manager", "관리자")
        assert not page.locator("canvas").count()
        page.get_by_text("근무 통계", exact=True).click()
        page.get_by_text("교대별 목표 인원 합계").wait_for()
        page.locator("canvas").wait_for()
        capture("00-dashboard")
        page.get_by_role("link", name="Shift Planner · 처음 화면").click()
        page.wait_for_url("**/workplaces")
        button("관리자로 입장")
        page.wait_for_url("**/dashboard")
        go("/adjustments/1")
        page.get_by_text("이 조율은 휴가 승인이 필요합니다.", exact=False).wait_for()
        assert not page.get_by_role("button", name="대안 계산 요청").count()
        capture("09-awaiting-leave")
        page.get_by_role("link", name="신청 내역 확인").click()
        page.wait_for_url("**/leaves?request=1", wait_until="networkidle")
        page.locator("article.entry").first.wait_for()
        assert page.locator("article.entry").count() == 1
        assert "#1 ·" in page.locator("article.entry").inner_text()
        go("/dashboard")
        page.locator(".overview a[href*='request=']").first.click()
        page.locator("article.entry").first.wait_for()
        assert page.locator("article.entry").count() == 1
        assert not page.locator(".error").count()
        for path in [
            "/employees",
            "/settings/shifts",
            "/settings/demands",
            "/policies",
            "/leaves",
            "/datasets",
        ]:
            go(path)
            if path == "/policies":
                page.get_by_text("공식 원문 갱신은 법령 검토 담당자에게 요청하세요.", exact=False).wait_for()
                assert not page.get_by_role("button", name="공식 원문 갱신").count()
                page.get_by_role("button", name="회사 규정", exact=True).click()
                button("+ 회사 규정 등록")
                page.get_by_label("제목").fill("검증용 운영 규정")
                page.get_by_label("시행일").fill("2026-01-01")
                page.get_by_label("규정 전문").fill("격리 브라우저에서만 사용하는 규정")
                page.get_by_role("button", name="저장", exact=True).click()
                policy_row = page.get_by_role("row").filter(has_text="검증용 운영 규정")
                policy_row.wait_for()
                policy_row.get_by_role("button", name="수정").click()
                page.get_by_label("규정 전문").fill("수정한 검증용 내용")
                page.get_by_role("button", name="저장", exact=True).click()
                policy_row.get_by_role("button", name="사용 종료").click()
                page.get_by_label("마지막 적용일").fill("2099-01-01")
                button("종료일 저장")
                policy_row.get_by_text("2099-01-01까지", exact=False).wait_for()
                print("PASS company policy create, edit and scheduled end")
        button("가까운 사례 5건 추천")
        page.get_by_text("추천 이유", exact=True).wait_for()
        assert page.locator("tbody tr").count() == 5
        button("목록에 담기")
        page.get_by_text("제외", exact=True).wait_for()
        with page.expect_download() as download:
            button("비교 목록 백업")
        button("제외")
        page.get_by_text("제외", exact=True).wait_for(state="hidden")
        page.locator('input[type="file"]').set_input_files(
            {
                "name": "backup.json",
                "mimeType": "application/json",
                "buffer": download.value.path().read_bytes(),
            }
        )
        page.get_by_text("제외", exact=True).wait_for()
        button("비교 조건 복사")
        page.locator("details").filter(has_text="목표·메모 수정").locator(
            "summary"
        ).first.click()
        button("목표·메모 수정")
        page.locator("textarea").fill("다시 확인할 사례")
        button("사본 저장")
        page.get_by_text("다시 확인할 사례", exact=True).wait_for()
        scenario_url = page.locator('a[href^="/datasets/scenarios/"]').first.get_attribute("href")
        go(scenario_url)
        page.get_by_text("원본 항목 보기", exact=True).wait_for()
        assert not page.get_by_role("table").is_visible()
        capture("12-scenario-detail")
        page.get_by_text("원본 항목 보기", exact=True).click()
        assert page.get_by_role("table").is_visible()

        go("/community/create")
        page.locator("input").fill("교대 경험")
        page.locator("textarea").fill("근무 일정")
        button("게시글 저장")
        page.get_by_text("글 수정", exact=True).wait_for()
        page.locator("textarea").fill("공유 감사합니다")
        button("댓글 등록")
        page.get_by_text("댓글 수정", exact=True).wait_for()
        capture("06-community")
        button("댓글 삭제")
        page.get_by_text("댓글 수정", exact=True).wait_for(state="hidden")
        button("글 삭제")
        page.wait_for_url("**/community")
        go("/workplace-board/create")
        page.get_by_label("게시글 유형").select_option("notice")
        page.get_by_label("제목").fill("1월 근무표 확인 안내")
        page.get_by_label("내용").fill("내 근무표에서 확정된 교대와 시간을 확인하세요.")
        button("게시글 저장")
        page.wait_for_url(re.compile(re.escape(url) + r"/workplace-board/\d+$"))
        go("/schedules/1")
        page.locator("table").first.wait_for()
        button("월간")
        assert page.locator("thead th").count() == 33
        assert page.get_by_role("button", name="월간").get_attribute("aria-pressed") == "true"
        page.set_viewport_size(dict(width=390, height=844))
        page.wait_for_function("""() => {
            const region = document.querySelector('.schedule-grid .scroll')
            const first = region.querySelector('thead th').getBoundingClientRect()
            const date = region.querySelector('[data-day="2027-01-04"]').getBoundingClientRect()
            return date.left >= first.right - 1 && date.right <= region.getBoundingClientRect().right
        }""")
        capture("10-month-mobile")
        page.set_viewport_size(dict(width=1366, height=900))
        button("주간")
        assert page.locator("thead th").count() == 9
        focus = page.get_by_label("기준일")
        start = focus.get_attribute("min")
        end = focus.get_attribute("max")
        focus.fill("1900-01-01")
        assert focus.input_value() == start
        assert page.get_by_role("button", name="이전", exact=True).is_disabled()
        focus.fill("2099-01-01")
        assert focus.input_value() == end
        assert page.get_by_role("button", name="다음", exact=True).is_disabled()
        button("이전")
        assert start <= focus.input_value() < end
        button("다음")
        assert start <= focus.input_value() <= end
        assert focus.evaluate("(input) => input.validity.valid")
        focus.fill(start)
        capture("01-week")
        button("모의 계산 요청")
        page.get_by_text("모의 결과 · 확정 불가", exact=True).wait_for()
        page.get_by_role("link", name="조건 조율 요청").click()
        button("조율 요청 등록")
        button("대안 계산 요청")
        page.get_by_text("대안 2", exact=True).wait_for()
        page.get_by_text("대안별 영향 비교").wait_for()
        assert page.locator("tbody tr").count() == 2
        capture("02-options")
        detail = page.url
        button("선택 및 동의 요청")
        page.get_by_text("대상자 전원의 동의가 필요합니다.").wait_for()
        button("로그아웃")
        page.wait_for_url("**/login")
        page.set_viewport_size(dict(width=390, height=844))
        login("demo_a_d1", "직원")
        page.get_by_role("heading", name="오늘의 근무", exact=True).wait_for()
        page.get_by_text("1월 근무표 확인 안내", exact=True).wait_for()
        assert not page.locator("canvas").count()
        assert not page.locator("#navigation a[href='/schedules']").count()
        page.goto(url + "/schedules/1")
        page.wait_for_url("**/my-schedule", wait_until="networkidle")
        capture("08-staff")
        button("메뉴")
        page.get_by_role("navigation", name="주 메뉴").get_by_role("link", name="휴가 신청 및 내역").click()
        page.wait_for_url("**/my-leaves")
        go("/datasets")
        assert not page.get_by_text("목표·메모 수정").count()
        go("/my-leaves")
        button("예정표 전 사전 신청")
        page.locator("input[type=datetime-local]").first.fill("2027-02-01T08:00")
        button("+ 예상 교대 추가")
        page.get_by_label("예상 교대", exact=True).wait_for()
        page.locator("input[type=datetime-local]").last.fill("2027-02-01T14:00")
        page.get_by_label("예상 교대", exact=True).select_option(index=1)
        capture("07-apply")
        page.set_viewport_size(dict(width=320, height=700))
        assert page.evaluate(
            "document.documentElement.scrollWidth <= innerWidth"
        ), "사전 신청"
        page.set_viewport_size(dict(width=390, height=844))
        for path in ["/my-schedule", "/my-leaves", "/my-preferences", "/my-consents"]:
            go(path)
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), path
        page.get_by_text("동의하면 관리자가", exact=False).wait_for()
        capture("03-consent")
        button("동의")
        page.get_by_text("응답을 기록했습니다.").wait_for()
        button("로그아웃")
        page.wait_for_url("**/login")
        page.set_viewport_size(dict(width=1366, height=900))
        login("demo_a_manager", "관리자")
        go("/datasets")
        page.locator("details").filter(has_text="다시 확인할 사례").locator(
            "summary"
        ).first.click()
        page.get_by_text("다시 확인할 사례", exact=True).wait_for()
        button("사본 삭제")
        page.get_by_text("사본 삭제").wait_for(state="hidden")
        go(detail[len(url) :])
        button("모의 재계산")
        page.get_by_text(
            "모의 재계산 검증 완료 · 확정 불가", exact=False
        ).first.wait_for()
        capture("04-rechecked")
        go("/leaves")
        page.get_by_text("사업장 전체 잔여 합계", exact=False).wait_for()
        button("영향 분석")
        page.get_by_text("영향 분석 결과를 확인하세요.").wait_for()
        capture("05-impact")
        button("승인")
        page.get_by_text("처리 내역을 저장했습니다.").wait_for()
        page.locator("article.entry").filter(has_text="#1 ·").get_by_role(
            "link"
        ).click()
        page.wait_for_url(
            "**/adjustments?event=leave&leave=1", wait_until="networkidle"
        )
        page.locator("form button:enabled").wait_for()
        selections = page.locator("form select").evaluate_all(
            "els=>els.map(e=>e.selectedOptions[0]?.textContent.trim())"
        )
        assert (
            selections[0] == "승인 휴가"
            and selections[1].startswith("#1 ·")
            and selections[2].startswith("#1 ·")
        ), selections
        print("PASS comparison, consent, leave approval and linked adjustment")

        go("/data-management")
        page.get_by_role("heading", name="직원 일괄 등록").wait_for()
        page.locator('input[type="file"]').set_input_files({
            "name": "employees.csv",
            "mimeType": "text/csv",
            "buffer": "employee_code,name,skill_codes\nBROWSER01,신규 직원,A|B\n".encode(),
        })
        page.get_by_role("cell", name="신규 직원").wait_for()
        button("1명 등록 확정")
        page.get_by_text("1명을 등록했습니다.").wait_for()
        with page.expect_download() as downloaded:
            button("직원")
        exported = Path(downloaded.value.path()).read_text(encoding="utf-8-sig")
        assert "BROWSER01,신규 직원,True" in exported
        for width in (320, 360, 390, 430, 768, 1024, 1280, 1366, 1440, 1920):
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth + 1"
            ), width
        go("/account")
        page.get_by_label("이메일").fill("browser-check@example.invalid")
        button("이메일 저장")
        page.get_by_text("이메일을 저장했습니다.").wait_for()
        page.reload()
        page.get_by_label("이메일").wait_for()
        assert page.get_by_label("이메일").input_value() == "browser-check@example.invalid"
        print("PASS account update, CSV preview/commit/export, and 10 viewport widths")
        go("/employees")
        page.get_by_label("이름 또는 사번").fill("BROWSER01")
        button("직원 검색")
        page.get_by_role("cell", name="신규 직원").wait_for()
        button("로그아웃")
        page.wait_for_url("**/login")
        go("/signup")
        page.get_by_label("사업장을 운영할 관리자").check()
        page.get_by_label("아이디").fill("browser_new_manager")
        page.get_by_label("이메일").fill("manager-new@example.invalid")
        page.get_by_label("비밀번호", exact=True).fill(password)
        page.get_by_label("비밀번호 확인", exact=True).fill(password)
        button("회원가입")
        page.wait_for_url("**/workplaces?start=manager")
        page.get_by_label("사업장명").fill("신규 사업장")
        page.get_by_label("업종").fill("제조업")
        page.get_by_label("근무 체계").fill("3교대")
        button("사업장 생성")
        page.get_by_role("heading", name="초기 설정").wait_for()
        page.get_by_role("link", name="활성 직원 등록", exact=True).wait_for()
        assert not page.get_by_role("link", name="근무표 생성", exact=True).count()
        capture("11-first-workplace")
        go("/data-management")
        page.locator('input[type="file"]').set_input_files({
            "name": "new-site.csv",
            "mimeType": "text/csv",
            "buffer": "employee_code,name,skill_codes\nEMP1,초대 직원,\n".encode(),
        })
        page.get_by_role("cell", name="초대 직원").wait_for()
        button("1명 등록 확정")
        page.get_by_text("1명을 등록했습니다.").wait_for()
        go("/employees")
        button("근로계약")
        button("+ 근로계약 등록")
        page.get_by_label("시작일", exact=True).fill("2027-01-01")
        button("저장")
        page.get_by_text("저장했습니다.", exact=False).wait_for()
        go("/settings/shifts")
        button("+ 교대 등록")
        page.get_by_label("교대 코드", exact=True).fill("DAY")
        page.get_by_label("시작", exact=True).fill("09:00")
        page.get_by_label("종료", exact=True).fill("17:00")
        button("저장")
        page.get_by_text("저장했습니다.", exact=False).wait_for()
        go("/settings/demands")
        button("+ 수요 등록")
        page.get_by_label("근무일", exact=True).fill("2027-01-04")
        page.get_by_role("combobox", name="교대", exact=True).select_option(label="DAY · 09:00")
        button("저장")
        page.get_by_text("저장했습니다.", exact=False).wait_for()
        go("/employees")
        button("이메일 초대")
        page.get_by_label("초대받을 이메일").fill("staff-new@example.invalid")
        button("초대 이메일 보내기")
        page.get_by_text("직원 초대 이메일을 보냈습니다.").wait_for()
        message = BytesParser(policy=policy.default).parsebytes(next(mailbox.glob("*.log")).read_bytes())
        link = re.search(re.escape(url) + r"/join#\S+", message.get_body().get_content()).group()
        button("로그아웃")
        page.wait_for_url("**/login")
        go("/signup")
        page.get_by_label("사업장에 합류할 직원").check()
        page.get_by_label("아이디").fill("browser_new_staff")
        page.get_by_label("이메일").fill("staff-new@example.invalid")
        page.get_by_label("비밀번호", exact=True).fill(password)
        page.get_by_label("비밀번호 확인", exact=True).fill(password)
        button("회원가입")
        page.wait_for_url("**/workplaces?start=employee")
        assert not page.get_by_role("button", name="사업장 생성").count()
        page.goto(link, wait_until="networkidle")
        page.get_by_label("초대 코드").wait_for()
        button("초대 수락")
        page.wait_for_url("**/my-schedule")
        page.get_by_role("heading", name="오늘의 근무").wait_for()
        go("/workplace-board/create")
        page.get_by_label("제목").fill("신규 직원 교대 문의")
        page.get_by_label("내용").fill("근무 인수인계 시간을 확인하고 싶습니다.")
        button("게시글 저장")
        page.wait_for_url(re.compile(re.escape(url) + r"/workplace-board/\d+$"))
        page.get_by_label("댓글", exact=True).fill("근무표를 다시 확인했습니다.")
        button("댓글 등록")
        page.get_by_text("근무표를 다시 확인했습니다.", exact=True).wait_for()
        go("/account")
        page.get_by_label("이메일", exact=True).fill("staff-updated@example.invalid")
        button("이메일 저장")
        page.get_by_text("이메일을 저장했습니다.", exact=True).wait_for()
        new_password = password + "Updated1!"
        page.get_by_label("현재 비밀번호", exact=True).fill(password)
        page.get_by_label("새 비밀번호", exact=True).fill(new_password)
        page.get_by_label("새 비밀번호 확인", exact=True).fill(new_password)
        button("비밀번호 변경")
        page.get_by_text("비밀번호를 변경했습니다.", exact=False).wait_for()
        button("로그아웃")
        page.wait_for_url("**/login")
        print("PASS signup, invitation, employee posting, profile, password and logout")
        assert not errors, errors
        print("Browser checks passed")
    except Exception:
        print(page.url, errors)
        raise


def run(tmp, bridge=None):
    password = secrets.token_urlsafe(24)
    env = dict(
        os.environ,
        SQLITE_PATH=str(Path(tmp) / "test.sqlite3"),
        DB_ENGINE="sqlite",
        APP_MODE="demo",
        AI_MOCK="1",
        AI_CONTRACT="draft",
        LAW_API_OC="",
        GMS_API_KEY="",
        GMS_BASE_URL="",
        LAW_LLM_MODEL="",
        WORKSPACE_DIR=str(Path(tmp) / "copies"),
        DJANGO_SECRET_KEY=secrets.token_urlsafe(55),
        DJANGO_DEV_URL=backend_url,
        DJANGO_DEV_ORIGIN=url,
    )

    if bridge:
        engine_url = getattr(bridge, "engine_url", None)
        env.update(
            AI_MOCK="0",
            AI_CONTRACT="engine" if engine_url else "draft",
            AI_SERVER_URL=engine_url or bridge.address,
            AI_INTERNAL_TOKEN="" if engine_url else bridge.token,
            NO_PROXY="127.0.0.1",
        )
    else:
        settings_module = Path(tmp) / "browser_mail_settings.py"
        mailbox = Path(tmp) / "mail"
        settings_module.write_text(
            "from config.settings import *\n"
            "EMAIL_BACKEND = 'django.core.mail.backends.filebased.EmailBackend'\n"
            "EMAIL_HOST = 'localhost'\nDEFAULT_FROM_EMAIL = 'test@example.invalid'\n"
            f"EMAIL_FILE_PATH = {str(mailbox)!r}\nPUBLIC_APP_URL = {url!r}\n",
            encoding="utf-8",
        )
        env.update(
            DJANGO_SETTINGS_MODULE="browser_mail_settings",
            PYTHONPATH=os.pathsep.join(filter(None, [tmp, os.getenv("PYTHONPATH")])),
        )

    def manage(*args, script=None):
        if script is not None:
            # Django shell의 stdin 처리가 OS마다 다르므로 임시 파일을 명시적으로 실행한다.
            setup = Path(tmp) / "setup.py"
            setup.write_text(script, encoding="utf-8")
            args = (*args, "-c", f"exec(open({str(setup)!r}, encoding='utf-8').read())")
        subprocess.run(
            [python, "manage.py", *args],
            cwd=backend,
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
        )

    manage("migrate", "--noinput")
    if bridge and hasattr(bridge, "prepare"):
        bridge.prepare(manage, password)
    else:
        manage("import_v4_data", str(Path(os.environ["V4_ZIP"]).resolve()))
        manage(
            "shell",
            script=(
                'from planner.models import User\nfor u in User.objects.filter(username__in=["demo_a_manager","demo_a_d1"]):\n    u.set_password('
                + repr(password)
                + ");u.save()\n"
            ),
        )
    services = []
    try:
        for cmd, cwd in [
            (
                [python, "manage.py", "runserver", f"127.0.0.1:{backend_port}", "--noreload"],
                backend,
            ),
            (
                [
                    "node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1",
                    "--port", frontend_port, "--bypass-lock",
                ],
                frontend,
            ),
        ]:
            services.append(
                subprocess.Popen(
                    cmd,
                    cwd=cwd,
                    env=env,
                    stdout=subprocess.DEVNULL,
                )
            )
        for i in range(60):
            if any(p.poll() is not None for p in services):
                raise RuntimeError("개발 서버 시작 실패")
            try:
                urllib.request.urlopen(url + "/api/v1/auth/csrf/", timeout=2).close()
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("브라우저 검사 서버가 제한 시간 안에 준비되지 않았습니다.")
        with sync_playwright() as pw:
            binary = os.getenv("CHROMIUM")
            browser = pw.chromium.launch(
                executable_path=binary,
                args=(
                    ["--disable-gpu", "--single-process", "--no-zygote"]
                    if binary and os.name != "nt"
                    else []
                ),
            )
            if bridge:
                bridge.inspect(browser, password, env["SQLITE_PATH"])
            else:
                inspect_ui(browser, password, mailbox)
            browser.close()
    finally:
        for p in services:
            p.terminate()
            p.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(tmp)
