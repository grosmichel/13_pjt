"""로컬 HTTP 대역으로 직렬화, 인증 헤더와 계약을 함께 점검한다."""

import json
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest

from .solver_payload import UnsupportedOperation, digest, solve


def test_internal_contract_over_http(settings, monkeypatch):
    folder = Path(__file__).resolve().parents[2] / "contracts"
    data = json.loads((folder / "solve_request.json").read_text(encoding="utf-8"))
    example = json.loads((folder / "solve_response.json").read_text(encoding="utf-8"))
    body = {k: v for k, v in data.items() if k not in ("request_id", "input_hash")}
    assert digest(body) == data["input_hash"] == example["input_hash"]
    assert example["mock"] and not example["solver_run"]
    settings.AI_INTERNAL_TOKEN = secrets.token_urlsafe(32)
    settings.AI_MOCK = False
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    class Handler(BaseHTTPRequestHandler):
        response_status = 200

        def log_message(self, *args):
            pass

        def do_POST(self):
            assert self.path == "/internal/v1/solve"
            assert (
                self.headers["Authorization"] == "Bearer " + settings.AI_INTERNAL_TOKEN
            )
            assert (
                json.loads(self.rfile.read(int(self.headers["Content-Length"]))) == data
            )
            # HTTP 분기 검사용 응답이다. 계산기를 호출하거나 업무 DB에 저장하지 않는다.
            response = dict(
                example, mock=False, solver_run=True, status="UNKNOWN", conflicts=[]
            )
            self.send_response(self.response_status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(response).encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        settings.AI_SERVER_URL = f"http://127.0.0.1:{server.server_port}"
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            assert solve(data)["status"] == "UNKNOWN"
            Handler.response_status = 501
            with pytest.raises(UnsupportedOperation):
                solve(data)
        finally:
            server.shutdown()
            worker.join()
