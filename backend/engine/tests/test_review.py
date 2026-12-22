from fastapi.testclient import TestClient

from engine.api.main import app
from engine.review import gms
from engine.review.facts import schedule_facts
from engine.tests.test_generate import FULL_DAY, normalized, tiny_request

OPINION = {"verdict": "pass", "summary": "문제 없음", "findings": [], "recommendations": []}


def two_day_request(**rules):
    return normalized(tiny_request(
        employees=[{"emp_id": "A", "role": "STAFF"}, {"emp_id": "B", "role": "STAFF"}],
        demands=[{"date": "2026-12-28", "shift_code": "D", "required_count": 1, "target_count": 2}],
        availability=[{"emp_id": e, "date": d, "windows": FULL_DAY}
                      for e in "AB" for d in ("2026-12-28", "2026-12-29")],
        rules=dict({"approved": True}, **rules),
    ))


def test_facts_compute_rest_and_slots():
    request = two_day_request()
    facts = schedule_facts(request, [
        {"date": "2026-12-28", "emp_id": "A", "shift_code": "E"},  # 22:00 종료
        {"date": "2026-12-29", "emp_id": "A", "shift_code": "D"},  # 07:00 시작 -> 휴식 9시간
    ])
    rest = next(c for c in facts["checks"] if c["rule"].startswith("근무 간"))
    assert (rest["actual"], rest["ok"]) == (540, False)
    minimum = next(c for c in facts["checks"] if c["rule"] == "최소 인원")
    assert minimum["ok"] is False  # 12/28 D 에 아무도 없음
    a = next(p for p in facts["employees"] if p["id"] == "EMPA")
    assert (a["days"], a["worked_minutes"]) == (2, 840)
    assert facts["fairness"]["idle_employees"] == 1


def test_rule_failure_overrides_llm_verdict():
    facts = schedule_facts(two_day_request(), [])
    result = gms.review(facts, ask=lambda f: ("test-model", dict(OPINION)))
    assert result["verdict"] == "fail" and result["model"] == "test-model"


def test_review_endpoint(monkeypatch):
    monkeypatch.setattr(gms, "ask_gms", lambda facts: ("test-model", dict(OPINION)))
    monkeypatch.setattr("engine.api.main.review", lambda facts: gms.review(facts, ask=gms.ask_gms))
    client = TestClient(app)
    body = {"request": two_day_request(), "assignments": [{"date": "2026-12-28", "emp_id": "A", "shift_code": "D"}]}
    response = client.post("/internal/v1/review", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["verdict"] == "pass"
    body["assignments"][0]["emp_id"] = "Z"
    assert client.post("/internal/v1/review", json=body).status_code == 422


def test_review_without_key_is_503(monkeypatch):
    monkeypatch.delenv("GMS_API_KEY", raising=False)
    client = TestClient(app)
    body = {"request": two_day_request(), "assignments": []}
    assert client.post("/internal/v1/review", json=body).status_code == 503


def test_failure_context_reports_leave_pool_and_forces_fail_on_remaining_shortage(monkeypatch):
    captured = {}

    def ask(facts):
        captured.update(facts)
        return "test-model", dict(OPINION)

    monkeypatch.setattr("engine.api.main.review", lambda facts: gms.review(facts, ask=ask))
    request = two_day_request()
    request["adjustable_leave"] = [{"emp_id": "B", "date": "2026-12-28", "windows": FULL_DAY}]
    body = {
        "request": request,
        "assignments": [{"date": "2026-12-28", "emp_id": "B", "shift_code": "D"}],
        "context": {
            "conflicts": ["2026-12-28 D 근무: 필요 1명 중 0명만 배정 가능(1명 부족)."],
            "leave_adjustments": [{"date": "2026-12-28", "emp_id": "B", "shift_code": "D"}],
            "remaining_shortage": 1,
        },
    }
    response = TestClient(app).post("/internal/v1/review", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["verdict"] == "fail"  # 해결안 후에도 부족이 남으면 통과로 두지 않는다
    request_row = captured["failure"]["leave_adjustment_requests"][0]
    assert request_row == {"date": "2026-12-28", "requests": [{"employee": "EMPB", "shift": "D"}], "adjustable_leave_on_day": 1}


def test_failure_review_is_never_pass():
    facts = schedule_facts(two_day_request(), [{"date": "2026-12-28", "emp_id": "A", "shift_code": "D"}])
    facts["failure"] = {"remaining_shortage_after_fix": 0}
    result = gms.review(facts, ask=lambda f: ("test-model", dict(OPINION)))
    assert result["verdict"] == "caution"  # 해결안은 동의 전 제안
