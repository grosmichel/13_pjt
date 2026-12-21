"""별도 실험 DB와 임시 암호를 사용하는 브라우저 통합 검사."""

from pathlib import Path
import os, subprocess, secrets, sys, tempfile, time, urllib.request
from playwright.sync_api import sync_playwright

base = Path(__file__).resolve().parents[1]
backend = base / "backend"
frontend = base / "frontend"
python = os.getenv("BACKEND_PYTHON", sys.executable)
frontend_port = os.getenv("BROWSER_FRONTEND_PORT", "5173")
backend_port = os.getenv("BROWSER_BACKEND_PORT", "8000")
url = f"http://127.0.0.1:{frontend_port}"
backend_url = f"http://127.0.0.1:{backend_port}"


def inspect_ui(browser, password):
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
        page.wait_for_url("**/dashboard", wait_until="networkidle")

    try:
        login("demo_a_manager", "관리자")
        page.get_by_text("교대별 목표 인원 합계").wait_for()
        page.locator("canvas").wait_for()
        capture("00-dashboard")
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
        go("/schedules/1")
        page.locator("table").first.wait_for()
        button("월간")
        assert page.locator("thead th").count() == 33
        assert page.get_by_role("button", name="월간").get_attribute("aria-pressed") == "true"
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
        page.locator(".tiles").wait_for()
        page.get_by_text("집계할 근무 배정이 없습니다.").wait_for()
        assert not page.locator("canvas").count()
        capture("08-staff")
        button("메뉴")
        page.get_by_role("navigation").get_by_role("link", name="내 휴가").click()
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
        WORKSPACE_DIR=str(Path(tmp) / "copies"),
        DJANGO_SECRET_KEY=secrets.token_urlsafe(55),
        DJANGO_DEV_URL=backend_url,
        DJANGO_DEV_ORIGIN=url,
    )

    if bridge:
        env.update(
            AI_MOCK="0",
            AI_SERVER_URL=bridge.address,
            AI_INTERNAL_TOKEN=bridge.token,
            NO_PROXY="127.0.0.1",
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
                inspect_ui(browser, password)
            browser.close()
    finally:
        for p in services:
            p.terminate()
            p.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(tmp)
