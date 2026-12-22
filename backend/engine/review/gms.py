"""GMS(OpenAI Responses API 프록시) 호출. 키는 엔진 서버 환경(프로젝트 최상단 .env)의 GMS_API_KEY 만 쓴다."""
import json
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

# 프로젝트 최상단 .env 를 먼저 읽는다. 이전 위치(backend/.env)도 읽되 최상단 값이 우선한다.
load_dotenv(Path(__file__).resolve().parents[3] / ".env")
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

DEFAULT_MODEL = "gpt-4.1"
PROMPT_VERSION = "review-v3"

INSTRUCTIONS = """당신은 한국 사업장의 교대 근무표를 검토하는 노무·운영 검토자입니다.
입력은 엔진이 이미 계산한 사실(JSON)입니다. 숫자를 다시 계산하거나 지어내지 말고, 주어진 사실만 근거로 판단하세요.
- checks 의 ok=false 항목은 반드시 level=violation 으로 보고하세요. ok=true 인 규칙을 위반이라고 하지 마세요.
- 그 밖에 공정성(근무시간 편차, 야간 편중, 특정인 연속 근무), 권장 인원 미달, 선호 위반 집중, 운영 위험을 살피세요.
- 직원은 입력의 id(예: EMP23) 그대로 부르세요. 근무 코드(D1, E1, N1 등)와 섞지 마세요. 분은 시간으로 바꿔 말해도 됩니다.
- 법률 자문이 아니라 검토 의견입니다. 확실하지 않으면 caution 이나 info 로 두세요.
- 입력에 failure 가 있으면 원래 조건으로는 근무표를 만들 수 없었던 경우입니다.
  - 해결안은 아직 적용되지 않은 제안입니다. 대상 직원이 동의해야만 실행되며, 지금 부족은 그대로 남아 있습니다.
    "해소했다", "해결되었다", "충족했다"처럼 이미 이루어진 일로 쓰지 말고, "동의하면 해소할 수 있다",
    "적용하면 충족된다"처럼 조건부로 쓰세요. employees·checks 도 '해결안을 적용한다면'의 결과입니다.
  - 원인을 한 문장으로 요약하고, 해결안(휴가 조정 요청·배정 해제)이 최소한인지, 특정인에게 부담이 몰리는지,
    휴가를 옮기게 되는 직원 입장의 부담, 동의를 받지 못할 때의 위험과 대안(충원, 수요 조정, 다른 날 휴가 분산)을 검토하세요.
  - 아직 적용 전이므로 verdict 는 pass 가 될 수 없습니다. 적용해도 규칙 위반이 없으면 caution,
    remaining_shortage_after_fix 가 0보다 크거나 checks 에 ok=false 가 있으면 fail 입니다.
- 모든 문장은 한국어로, 짧고 구체적으로 쓰세요. findings 는 중요한 것부터 최대 6개입니다."""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["verdict", "summary", "findings", "recommendations"],
    "properties": {
        "verdict": {"type": "string", "enum": ["pass", "caution", "fail"]},
        "summary": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["level", "topic", "detail", "employees"],
                "properties": {
                    "level": {"type": "string", "enum": ["violation", "caution", "info"]},
                    "topic": {"type": "string"},
                    "detail": {"type": "string"},
                    "employees": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "recommendations": {"type": "array", "items": {"type": "string"}},
    },
}


class ReviewUnavailable(Exception):
    """키가 없거나 GMS 호출·응답이 실패함 (계산 실패와 구분한다)."""


def output_text(body):
    for item in body.get("output", []):
        for part in item.get("content", []) or []:
            if part.get("type") == "output_text":
                return part["text"]
    raise ReviewUnavailable("GMS 응답에 본문이 없습니다.")


def ask_gms(facts, timeout=90):
    key, url = os.getenv("GMS_API_KEY"), os.getenv("GMS_BASE_URL")
    if not key or not url:
        raise ReviewUnavailable("GMS 키가 설정되지 않았습니다.")
    model = os.getenv("GMS_MODEL") or DEFAULT_MODEL
    try:
        response = httpx.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "instructions": INSTRUCTIONS,
                "input": json.dumps(facts, ensure_ascii=False),
                "text": {"format": {"type": "json_schema", "name": "schedule_review", "schema": SCHEMA, "strict": True}},
            },
            timeout=timeout,
        )
    except httpx.HTTPError as error:
        raise ReviewUnavailable("GMS 에 연결하지 못했습니다.") from error
    if response.status_code != 200:
        raise ReviewUnavailable(f"GMS 오류 {response.status_code}")
    try:
        return model, json.loads(output_text(response.json()))
    except ValueError as error:
        raise ReviewUnavailable("GMS 응답을 해석하지 못했습니다.") from error


def review(facts, ask=ask_gms):
    """사실 -> 검토 결과. 결정적 판정(checks)이 LLM 판정보다 우선한다."""
    model, opinion = ask(facts)
    failed = [c for c in facts["checks"] if not c["ok"]]
    failure = facts.get("failure")
    if failed or (failure or {}).get("remaining_shortage_after_fix", 0) > 0:
        opinion["verdict"] = "fail"
    elif failure and opinion["verdict"] == "pass":
        opinion["verdict"] = "caution"  # 해결안은 동의 전 제안이라 '문제 없음'으로 두지 않는다  # 규칙 위반이 있는데 LLM 이 통과라고 해도 통과로 두지 않는다
    return {"model": model, "prompt_version": PROMPT_VERSION, **opinion, "checks": facts["checks"]}
