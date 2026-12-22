"""임시 DB와 로컬 HTTP 대역을 통한 오류·보존 검사. 실제 AI 성능 평가에 사용하지 않는다."""

import json
import secrets
import sqlite3
import tempfile
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from browser import run, url


class ResponseDouble(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        assert self.path == "/internal/v1/solve"
        assert self.headers["Authorization"] == "Bearer " + self.server.token
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert request["demo_only"]
        body = self.reply(request)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def reply(self, request):
        assert request["operation"] == "generate"
        assert all(
            not {"name", "email", "username", "membership_id"}.intersection(e)
            for e in request["employees"]
        )
        body = {
            k: request[k]
            for k in (
                "schema_version",
                "input_hash",
                "request_id",
                "workplace_id",
                "revision",
            )
        }
        body.update(
            status="UNKNOWN",
            assignments=[],
            validation={"pass": False},
            mock=False,
            solver_run=True,
        )
        self.server.calls += 1
        if self.server.calls == 1:
            body["input_hash"] = "invalid-test-value"
        return body


class Bridge(HTTPServer):
    def __init__(self, handler=ResponseDouble):
        super().__init__(("127.0.0.1", 0), handler)
        self.address = f"http://127.0.0.1:{self.server_port}"
        self.token = secrets.token_urlsafe(32)
        self.calls = 0

    def inspect(self, browser, password, db):
        page = browser.new_page()
        page.set_default_timeout(12000)
        page.goto(url + "/login")
        page.locator("input").first.fill("demo_a_manager")
        page.locator("input").last.fill(password)
        page.get_by_role("button", name="로그인").click()
        page.get_by_text("관리자로 입장").click()
        page.wait_for_url("**/dashboard")
        page.goto(url + "/schedules/1", wait_until="networkidle")
        with closing(sqlite3.connect(db)) as conn:

            def state():
                return conn.execute(
                    "SELECT status,solver_status FROM schedule_version WHERE schedule_id=1 ORDER BY version_number"
                ).fetchall()

            original = state()
            for code in [502, 201]:
                with page.expect_response(
                    lambda r: r.url.endswith("/generate/")
                ) as reply:
                    page.get_by_text("새 버전 계산", exact=True).click()
                assert reply.value.status == code
                if code == 502:
                    page.locator(".error").wait_for()
                    assert state() == original
                else:
                    page.get_by_text("제한 시간 내 판정하지", exact=False).wait_for()
                    assert state() == original + [("failed", "UNKNOWN")]
                    assert page.get_by_text("조건 조율 요청", exact=True).count() == 0
                    assert (
                        conn.execute(
                            "SELECT COUNT(*) FROM shift_assignment"
                        ).fetchone()[0]
                        == 1680
                    )
        assert self.calls == 2
        print(
            "PASS Vue → Django → HTTP double → SQLite: incorrect hash 502, unchanged DB; UNKNOWN 201, failed version, 1680 assignments preserved"
        )


def exercise(server):
    with server, tempfile.TemporaryDirectory() as tmp:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            run(tmp, server)
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    exercise(Bridge())
