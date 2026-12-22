import json
from datetime import date
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from lawreview import client, extraction, services
from lawreview.models import CurrentLawAnalysis, LawReview, LawRun
from .engine_adapter import engine_rules
from .models import LawVersion, User


pytestmark = pytest.mark.django_db
API = "/api/v1/law-review/"
DAY = date(2027, 1, 4)


@pytest.mark.parametrize("suffix", ["", "/chat/completions", "/responses"])
def test_gms_uses_endpoint_specific_request_and_extracts_text(settings, monkeypatch, suffix):
    base = "/gmsapi/api.openai.com/v1"
    settings.GMS_BASE_URL = "https://gms.ssafy.io" + base + suffix
    settings.GMS_API_KEY = "test-credential"
    settings.LAW_LLM_MODEL = "test-model"
    messages = [{"role": "user", "content": "조문 분석"}]
    result = {"choices": [{"message": {"content": "제안"}}]}
    expected = {"model": "test-model", "messages": messages}
    if suffix == "/responses":
        result = {"status": "completed", "output": [
            {"type": "reasoning"},
            {"type": "message", "content": [
                {"type": "output_text", "text": "제"},
                {"type": "output_text", "text": "안"},
            ]},
        ]}
        expected = {"model": "test-model", "input": messages, "store": False}
    exchange = Mock(return_value=json.dumps(result))
    monkeypatch.setattr(client, "exchange", exchange)
    assert client.gms_chat(messages) == "제안"
    assert exchange.call_args.args == ("gms.ssafy.io", "POST", base + (suffix or "/chat/completions"))
    assert json.loads(exchange.call_args.kwargs["payload"]) == expected
    if suffix == "/responses":
        result["status"] = "incomplete"
        exchange.return_value = json.dumps(result)
        with pytest.raises(client.InvalidSource):
            client.gms_chat(messages)


def sample_articles(value="8"):
    return {
        "articles": [{
            "external_law_id": law_id, "law_name": name, "article_number": number,
            "content": f"기본 근로시간은 {value}시간", "effective_date": "2027-01-01",
            "edition": "101", "source_url": "https://www.law.go.kr/법령/시험",
        } for law_id, name, number in (
            ("001872", "근로기준법", "50"), ("003058", "근로기준법 시행령", "30"),
        )],
        "editions": [],
    }


def answer(value=480, quote="기본 근로시간은 8시간"):
    return {
        "change": "initial", "summary": "초기 제안", "questions": [], "unsupported": [],
        "variables": [{
            "name": "daily_work_limit", "unit": "minutes", "value": value,
            "evidence": [{"source": "001872/50/2027-01-01/101", "quote": quote}],
            "applies_to": "검토 대상", "conditions": ["부칙 확인"], "exceptions": [],
        }],
    }


def test_analyze_preview_saves_and_reuses_current_analysis_without_approving(monkeypatch):
    laws = [{"law_id": "001872", "effective_date": DAY, "edition": "123",
             "articles": [{"number": "50", "content": "기본 근로시간은 8시간"}]}]
    monkeypatch.setattr("lawreview.views.preview_laws", lambda: laws)
    gms = Mock(return_value=json.dumps({"excerpts": [{"topic": "daily_work_limit",
        "source": "001872/50/2027-01-04/123", "first": 1, "last": 1}]}))
    monkeypatch.setattr(extraction, "gms_chat", gms)
    api = APIClient()
    api.force_authenticate(User.objects.create_user(username="employee-preview"))
    assert api.post(API + "preview/analyze/", {}, format="json").status_code == 403
    api.force_authenticate(User.objects.create_user(username="review-preview", is_staff=True))
    response = api.post(API + "preview/analyze/", {}, format="json")
    assert response.status_code == 200
    assert response.json()["proposal"]["variables"][0]["evidence"][0]["quote"] == "기본 근로시간은 8시간"
    assert response.json()["proposal"]["variables"][0]["value"] == "8시간"
    assert response.json()["saved_at"]
    assert api.get(API).json()["saved_analysis"]["proposal"] == response.json()["proposal"]
    assert api.post(API + "preview/analyze/", {}, format="json").json()["reused"]
    gms.assert_called_once()
    assert CurrentLawAnalysis.objects.count() == 1
    assert not LawRun.objects.exists() and not LawReview.objects.exists()
    decision_url = API + f"preview/{response.json()['id']}/decision/"
    assert api.post(decision_url, {"decision": "approved", "note": " "}, format="json").status_code == 400
    approved = api.post(decision_url, {"decision": "approved", "note": "원문 근거와 적용 조건을 확인함"}, format="json")
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    assert api.post(decision_url, {"decision": "rejected", "note": "재검토"}, format="json").status_code == 409
    overview = api.get(API).json()
    assert overview["saved_analysis"]["status"] == "approved"
    repeated = api.post(API + "preview/analyze/", {}, format="json").json()
    assert repeated["reused"] and repeated["status"] == "approved"
    assert CurrentLawAnalysis.objects.count() == 1
    gms.assert_called_once()
    assert all(value is None for value in overview["approved"].values())


def test_law_html_error_explains_registration_without_showing_body(settings, monkeypatch):
    settings.LAW_API_OC = "test-credential"
    monkeypatch.setattr(client, "exchange", Mock(return_value=(
        b"<!DOCTYPE html><html><p>private upstream error</p></html>"
    )))
    with pytest.raises(client.InvalidSource, match="OC와 공동활용 신청") as failure:
        client.law_xml("lawSearch", {"LID": "001872"})
    assert "private upstream error" not in str(failure.value)


def test_due_job_retries_only_analysis_after_failure(settings, monkeypatch):
    from django.core.management import call_command
    from io import StringIO

    settings.GMS_API_KEY = "test-credential"
    settings.GMS_BASE_URL = "https://gms.ssafy.io/gmsapi/api.openai.com/v1/responses"
    settings.LAW_LLM_MODEL = "test-model"
    fetch = Mock(return_value=sample_articles())
    monkeypatch.setattr(services, "fetch_laws", fetch)
    services.sync_sources(DAY, DAY)
    llm = Mock(side_effect=[client.ServiceUnavailable(), json.dumps(answer(), ensure_ascii=False)])
    monkeypatch.setattr(extraction, "gms_chat", llm)

    def run():
        call_command("refresh_laws", "--if-due", stdout=StringIO(), stderr=StringIO())

    run()
    assert llm.call_count == 1
    run()
    assert llm.call_count == 1
    failure = LawRun.objects.get(kind="analysis", status="failed")
    failure.finished_at = timezone.now() - services.ANALYSIS_RETRY_DELAY
    failure.save(update_fields=["finished_at"])
    LawRun.objects.filter(kind="sync").update(
        finished_at=failure.finished_at - services.ANALYSIS_RETRY_DELAY
    )
    run()
    assert llm.call_count == 2
    run()
    assert llm.call_count == 2 and LawReview.objects.get().status == "pending"
    fetch.assert_called_once()


def test_sync_and_review_permissions_idempotency_and_staleness(settings, monkeypatch):
    settings.LAW_LLM_MODEL = "test-model"
    fixture = sample_articles()
    monkeypatch.setattr(services, "fetch_laws", lambda *_: fixture)
    llm = Mock(return_value=json.dumps(answer(), ensure_ascii=False))
    monkeypatch.setattr(extraction, "gms_chat", llm)
    assert services.sync_sources(DAY, DAY).result["added"] == 2
    assert services.sync_sources(DAY, DAY).result["added"] == 0
    review = services.analyze_latest()
    assert services.analyze_latest().pk == review.pk
    llm.assert_called_once()
    assert LawVersion.objects.count() == 2 and review.status == "pending"
    api = APIClient()
    api.force_authenticate(User.objects.create_user(username="employee"))
    assert api.get(API + "preview/").status_code == 403
    assert api.get(API).status_code == 403
    assert api.post(API + f"{review.pk}/decision/", {"decision": "approved", "note": "검토"},
                    format="json").status_code == 403
    api.force_authenticate(User.objects.create_user(username="law_reviewer", is_staff=True))
    previews = [{"name": "근로기준법", "articles": [{"number": "50", "content": "조회용 원문"}]}]
    monkeypatch.setattr("lawreview.views.preview_laws", lambda: previews)
    run_count = LawRun.objects.count()
    assert api.get(API + "preview/").json() == {"laws": previews}
    assert LawRun.objects.count() == run_count
    data = api.get(API).data
    assert all(row is None for row in data["approved"].values())
    path = API + f"{review.pk}/decision/"
    decision = {"decision": "approved", "note": "원문 및 조건 확인"}
    assert api.post(path, decision, format="json").status_code == 200
    assert api.post(path, decision, format="json").status_code == 409
    assert api.get(API).data["approved"]["daily_work_limit"]["value"] == 480
    assert api.get(API).data["review"]["engine_supported"] is False

    fixture["articles"][0] = dict(fixture["articles"][0], effective_date="2027-01-03", edition="202")
    assert services.sync_sources(DAY, DAY).result["changes"][0]["type"] == "effective_date"
    assert LawVersion.objects.count() == 3
    assert LawReview.objects.get(pk=review.pk).status == "approved"
    assert api.get(API).data["can_decide"] is False


def test_partial_data_and_validation_failure_preserve_sources(settings, monkeypatch):
    settings.LAW_LLM_MODEL = "test-model"
    fixture = sample_articles()
    monkeypatch.setattr(services, "fetch_laws", lambda *_: fixture)
    first = services.sync_sources(DAY, DAY)
    for invalid in (answer("480"), answer(999), answer(480, "자료에 없는 구절")):
        monkeypatch.setattr(extraction, "gms_chat", lambda *_: json.dumps(invalid, ensure_ascii=False))
        assert pytest.raises(client.InvalidSource, services.analyze_latest)
    assert LawReview.objects.count() == 0
    monkeypatch.setattr(services, "fetch_laws", lambda *_: {"articles": fixture["articles"][:1]})
    assert pytest.raises(client.InvalidSource, services.sync_sources, DAY, DAY)
    assert services.latest_snapshot().pk == first.pk and LawVersion.objects.count() == 2
    assert LawRun.objects.filter(kind="analysis", status="failed").count() == 3


def test_detects_stale_review_and_allows_reanalysis(settings, monkeypatch):
    settings.LAW_LLM_MODEL = "test-model"
    source = sample_articles()
    monkeypatch.setattr(services, "fetch_laws", lambda *_: source)
    monkeypatch.setattr(extraction, "gms_chat", lambda *_: json.dumps(answer(), ensure_ascii=False))
    services.sync_sources(DAY, DAY)
    review = services.analyze_latest()
    reviewer = User.objects.create_user(username="law", is_staff=True)
    newer = services.analyze_latest(force=True)
    assert newer.pk != review.pk
    assert pytest.raises(services.Conflict, services.decide, review.pk, reviewer, "approved", "검토")
    assert services.decide(newer.pk, reviewer, "rejected", "예외 확인").status == "rejected"
    running = LawRun.objects.create(kind="sync", active_key="law")
    assert pytest.raises(services.Conflict, services.sync_sources, DAY, DAY)
    LawRun.objects.filter(pk=running.pk).update(started_at=timezone.now() - services.LEASE * 2)
    assert services.sync_sources(DAY, DAY).status == "complete"
    running.refresh_from_db()
    assert running.status == "failed"


@pytest.mark.parametrize("body_effective", [None, "20270101", "20270601"])
def test_official_catalogue_and_nested_article_retained(settings, monkeypatch, body_effective):
    settings.LAW_API_OC = "mock-credential"
    law_id, (name, numbers) = next(iter(client.TARGETS.items()))
    listing = f"""<LawSearch><totalCnt>1</totalCnt><law><법령ID>{law_id}</법령ID>
    <법령일련번호>123</법령일련번호><공포일자>20261201</공포일자><시행일자>20270101</시행일자>
    </law></LawSearch>"""
    articles = "".join(
        f"""<조문단위><조문번호>{number}</조문번호><조문내용>본문</조문내용>
        <항><항번호>1</항번호><항내용>중첩 근거</항내용></항></조문단위>""" for number in numbers
    )
    detail = f"""<법령><기본정보><법령ID>{law_id}</법령ID><공포번호>123</공포번호>
    <공포일자>20261201</공포일자><시행일자>{body_effective or '20270101'}</시행일자></기본정보>
    <조문>{articles}</조문></법령>"""
    notice = "<html><p>미신청된 목록/본문에 대한 접근입니다.</p></html>"
    responses = [listing.encode()]
    if body_effective is not None:
        responses.append(notice.encode())
    request = Mock(side_effect=responses + [detail.encode()])
    monkeypatch.setattr(client, "exchange", request)
    entries = client.law_catalogue(law_id, DAY)
    if body_effective == "20270601":
        with pytest.raises(client.InvalidSource, match="공포일 기준 본문의 날짜가 목록과 달라"):
            client.law_body(law_id, entries[0])
        return
    rows, _ = client.law_body(law_id, entries[0])
    assert {row["article_number"] for row in rows} == numbers
    assert rows[0]["structure"][-1] == {"항": [{"항번호": "1"}, {"항내용": "중첩 근거"}]}
    assert "mock-credential" not in repr(rows)
    assert "MST=123&efYd=20270101" in request.call_args_list[1].args[2]
    if body_effective is not None:
        assert "target=law&type=XML" in request.call_args.args[2]


def test_only_approved_equivalent_break_tiers_enter_engine_contract(monkeypatch, settings):
    fixture = sample_articles()
    fixture["articles"][0]["content"] = "4시간 근로 시 30분, 8시간 근로 시 60분"
    monkeypatch.setattr(services, "fetch_laws", lambda *_: fixture)
    settings.LAW_LLM_MODEL = "test-model"
    result = answer(quote=fixture["articles"][0]["content"])
    result["variables"][0].update(
        name="break_rules", value=[
            {"work_minutes": 240, "break_minutes": 30}, {"work_minutes": 480, "break_minutes": 60},
        ],
    )
    monkeypatch.setattr(extraction, "gms_chat", lambda *_: json.dumps(result, ensure_ascii=False))
    services.sync_sources(DAY, DAY)
    review = services.analyze_latest()
    row = LawVersion.objects.get(external_law_id="001872")
    parameters = {"at_240_minutes": 30, "at_480_minutes": 60}
    assert pytest.raises(services.Conflict, services.verify_workplace_rule, "BREAK_MIN", parameters, row.pk)
    reviewer = User.objects.create_user(username="reviewer", is_staff=True)
    services.decide(review.pk, reviewer, "approved", "실험용 입력 형식 확인")
    snapshot = services.verify_workplace_rule("BREAK_MIN", parameters, row.pk, DAY, DAY)
    assert snapshot["id"] == review.pk
    assert pytest.raises(
        services.Conflict, services.verify_workplace_rule,
        "BREAK_MIN", parameters, row.pk, DAY, DAY.replace(day=5),
    )
    assert engine_rules([{
        "rule_type": "BREAK_MIN", "parameters": parameters, "law_version_id": row.pk, "priority": "hard",
    }])["break_tiers"] == result["variables"][0]["value"]
    assert pytest.raises(services.Conflict, services.verify_workplace_rule, "DAILY_MAX", parameters, row.pk)
