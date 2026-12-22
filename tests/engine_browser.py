"""Run the normal Vue generation flow against an isolated, live FastAPI engine."""

import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen

from browser import backend, run, url


class EngineFlow:
    def __init__(self, engine_url):
        self.engine_url = engine_url

    def prepare(self, manage, password):
        manage("shell", script=f"""
from planner.models import ConstraintRule, StaffingDemand, WorkPreference
from planner.test_solver import sample_office
workplace, owner, schedule, _, _, _ = sample_office()
schedule.delete()
WorkPreference.objects.filter(employee__workplace=workplace).delete()
StaffingDemand.objects.filter(workplace=workplace).update(target_staff=1)
for kind, parameters in (("MIN_REST", {{"minutes": 660}}), ("MAX_CONSECUTIVE_DAYS", {{"days": 6}})):
    ConstraintRule.objects.create(workplace=workplace, rule_type=kind, parameters=parameters,
                                  priority="hard", relaxable=False, status="demo_only")
owner.set_password({password!r})
owner.save(update_fields=["password"])
""")

    def inspect(self, browser, password, db):
        page = browser.new_page(locale="ko-KR", viewport={"width": 1366, "height": 900})
        page.goto(url + "/login")
        page.get_by_label("아이디").fill("owner")
        page.get_by_label("비밀번호").fill(password)
        page.get_by_role("button", name="로그인", exact=True).click()
        page.get_by_role("button", name="관리자로 입장").click()
        page.wait_for_url("**/dashboard")
        page.locator('.dashboard a[href="/schedules/create"]').click(timeout=8000)
        page.get_by_label("시작일").fill("2027-01-04")
        page.get_by_label("종료일").fill("2027-01-04")
        with page.expect_response(lambda response: response.url.endswith("/generate/")) as response:
            page.get_by_role("button", name="근무표 생성", exact=True).click()
        result = response.value.json()
        assert response.value.status == 201 and result["metrics"]["solver_contract"] == "engine", result
        assert result["status"] == "draft" and result["finalizable"] and result["assignments"], result
        page.get_by_role("table").wait_for()
        if folder := os.getenv("UI_EVIDENCE"):
            path = Path(folder)
            path.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(path / "actual-engine-draft.png"))
        print("PASS Vue → Django → actual FastAPI", result["solver_status"], len(result["assignments"]), "draft assignments")
        if os.getenv("LIVE_ENGINE_REVIEW") == "1":
            with page.expect_response(lambda response: response.url.endswith("/review/"), timeout=65000) as review:
                page.get_by_role("button", name="AI 근무표 검토", exact=True).click()
            assert review.value.status == 200, f"Schedule review HTTP {review.value.status}"
            assert review.value.json()["summary"]
            page.get_by_role("heading", name="AI 근무표 검토").wait_for()
            page.reload()
            page.get_by_role("heading", name="AI 근무표 검토").wait_for()
            checks = page.get_by_role("table", name="근무표 규칙 판정")
            checks.get_by_role("rowheader", name="근무 간 최소 휴식").wait_for()
            assert checks.get_by_role("columnheader", name="이 근무표").is_visible()
            assert checks.get_by_role("cell", name="통과", exact=True).count() > 0
            print("PASS Vue → Django → actual FastAPI → GMS schedule review")
        page.on("dialog", lambda dialog: dialog.accept())
        with page.expect_response(lambda response: response.url.endswith("/confirm/")) as confirmed:
            page.get_by_role("button", name="실험용 확정", exact=True).click()
        assert confirmed.value.status == 200 and confirmed.value.json()["status"] == "confirmed"
        print("PASS actual engine demo schedule confirmed")


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    endpoint = f"http://127.0.0.1:{port}"
    engine_python = os.environ["ENGINE_PYTHON"]
    with subprocess.Popen([
        engine_python, "-m", "uvicorn", "engine.api.main:app", "--host", "127.0.0.1", "--port", str(port),
    ], cwd=backend, stdout=subprocess.DEVNULL) as engine:
        try:
            for _ in range(50):
                try:
                    with urlopen(endpoint + "/openapi.json", timeout=1) as response:
                        assert response.status == 200
                    break
                except OSError:
                    time.sleep(0.15)
            else:
                raise RuntimeError("FastAPI did not start")
            sample = json.loads((backend / "engine/tests/sample_generate_request.json").read_text(encoding="utf-8"))
            def solve(mode, baseline):
                payload = json.dumps(dict(sample, mode=mode, baseline=baseline)).encode()
                with urlopen(Request(endpoint + "/internal/v1/solve", data=payload,
                                     headers={"Content-Type": "application/json"}), timeout=20) as response:
                    result = json.load(response)
                assert result["mode"] == mode and result["status"] in ("OPTIMAL", "FEASIBLE"), result["status"]
                return result["assignments"]

            initial = solve("GENERATE", [])
            baseline = [{key: row[key] for key in ("emp_id", "date", "shift_code")} for row in initial]
            for mode in ("REPAIR", "LEAVE_CHECK"):
                rows = solve(mode, baseline)
                actual = {(row["emp_id"], row["date"], row["shift_code"]) for row in rows}
                expected = {(row["emp_id"], row["date"], row["shift_code"]) for row in baseline}
                assert actual == expected
                print(mode, "PASS", len(rows), "assignments")
            with tempfile.TemporaryDirectory() as tmp:
                run(tmp, EngineFlow(endpoint))
        finally:
            engine.terminate()


if __name__ == "__main__":
    main()
