"""국가법령정보 공동활용 API(law.go.kr DRF) 조회 전용. DB 저장·숫자 추출 없음 (원문 그대로 반환).

인증키(OC)는 settings.LAW_API_OC (최상단 .env) 에서만 읽는다.
OC 가 포함된 URL·예외 문자열은 로그·응답·예외 메시지에 싣지 않는다 (오류는 코드 문자열로만 올린다).
재시도: 네트워크 오류·429·5xx 만 최대 MAX_RETRIES 회.
"""
import time

import httpx
from django.conf import settings

MAX_RETRIES = 2
RETRY_BACKOFF_SECONDS = 0.5
RETRY_STATUS_CODES = {429, 500, 502, 503, 504}
SEARCH_PAGE_SIZE = 20
# 테스트에서 httpx.MockTransport 로 바꿔 끼운다. 운영에서는 None (실제 네트워크)
DEFAULT_TRANSPORT = None

# 검색 응답 필드 -> 우리 키
SEARCH_FIELDS = {
    "law_name": "법령명한글",
    "law_id": "법령ID",
    "mst": "법령일련번호",
    "law_type": "법령구분명",
    "ministry": "소관부처명",
    "effective_date": "시행일자",
    "promulgation_date": "공포일자",
    "promulgation_number": "공포번호",
    "history_code": "현행연혁코드",
}
DATE_KEYS = {"effective_date", "promulgation_date"}
# 본문 조회 시 돌려줄 조문 (근로기준법 기준). 엔진 rules 와 직접 연결되는 조문만
#   제50조 근로시간 -> max_weekly_minutes / max_daily_minutes,  제54조 휴게 -> break_tiers
RELEVANT_ARTICLES = ("50", "54")
LABOR_STANDARDS_ACT = "근로기준법"


class LawApiError(RuntimeError):
    """code: LAW_API_CONFIG_MISSING / LAW_API_AUTH_FAILED / LAW_API_NOT_SUBSCRIBED
          / LAW_API_REQUEST_FAILED / LAW_API_INVALID_RESPONSE / LAW_NOT_FOUND"""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


# ---------------------------------------------------------------- HTTP

def load_config():
    oc = (settings.LAW_API_OC or "").strip()
    if not oc:
        raise LawApiError("LAW_API_CONFIG_MISSING")
    return {"oc": oc, "base_url": settings.LAW_API_BASE_URL.rstrip("/"), "timeout": settings.LAW_API_TIMEOUT_SECONDS}


def send_request(config, path, params, transport):
    """한 번 호출. 네트워크 오류는 None 으로 돌려 재시도 판단을 호출자에게 맡긴다."""
    query = {"OC": config["oc"], "target": "law", "type": "JSON"}
    query.update(params)
    try:
        with httpx.Client(timeout=config["timeout"], transport=transport or DEFAULT_TRANSPORT) as client:
            return client.get(f"{config['base_url']}/{path}", params=query)
    except httpx.HTTPError:
        return None


def parse_payload(response):
    if response.status_code in (401, 403):
        raise LawApiError("LAW_API_AUTH_FAILED")
    if response.status_code >= 400:
        raise LawApiError("LAW_API_REQUEST_FAILED")
    try:
        payload = response.json()
    except ValueError:
        # 잘못된 OC·미신청 API 는 200 + HTML 안내 페이지로 온다
        if "미신청" in response.text:
            raise LawApiError("LAW_API_NOT_SUBSCRIBED") from None
        raise LawApiError("LAW_API_INVALID_RESPONSE") from None
    if not isinstance(payload, dict):
        raise LawApiError("LAW_API_INVALID_RESPONSE")
    return payload


def fetch_law_json(path, params, transport=None):
    """transport: 테스트용 httpx.MockTransport. 운영에서는 None."""
    config = load_config()
    for attempt in range(MAX_RETRIES + 1):
        response = send_request(config, path, params, transport)
        retryable = response is None or response.status_code in RETRY_STATUS_CODES
        if retryable and attempt < MAX_RETRIES:
            time.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))
            continue
        if response is None:
            raise LawApiError("LAW_API_REQUEST_FAILED")
        return parse_payload(response)
    raise LawApiError("LAW_API_REQUEST_FAILED")


# ---------------------------------------------------------------- 응답 정리

def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def flatten_text(value):
    """문자열 / 문자열 배열 / 중첩 배열을 줄바꿈으로 이은 문자열로."""
    if value is None:
        return ""
    if isinstance(value, list):
        parts = [flatten_text(v) for v in value]
        return "\n".join(p for p in parts if p)
    return str(value).strip()


def to_iso_date(value):
    """'20261210' -> '2026-12-10'. 형식이 다르면 원문 그대로."""
    text = flatten_text(value)
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text


def normalize_search_entry(raw):
    entry = {key: flatten_text(raw.get(src)) for key, src in SEARCH_FIELDS.items()}
    for key in DATE_KEYS:
        entry[key] = to_iso_date(entry[key])
    return entry


def normalize_subitem(raw):
    return {"number": flatten_text(raw.get("목번호")), "content": flatten_text(raw.get("목내용"))}


def normalize_item(raw):
    return {
        "number": flatten_text(raw.get("호번호")),
        "content": flatten_text(raw.get("호내용")),
        "subitems": [normalize_subitem(m) for m in as_list(raw.get("목"))],
    }


def normalize_paragraph(raw):
    return {
        "number": flatten_text(raw.get("항번호")),
        "content": flatten_text(raw.get("항내용")),
        "items": [normalize_item(h) for h in as_list(raw.get("호"))],
    }


def article_number_of(raw):
    """제43조의2 처럼 가지번호가 있으면 '43의2'."""
    number = flatten_text(raw.get("조문번호"))
    branch = flatten_text(raw.get("조문가지번호"))
    return f"{number}의{branch}" if branch and branch != "0" else number


def normalize_article(raw):
    return {
        "article_number": article_number_of(raw),
        "title": flatten_text(raw.get("조문제목")),
        "content": flatten_text(raw.get("조문내용")),
        "effective_date": to_iso_date(raw.get("조문시행일자")),
        "paragraphs": [normalize_paragraph(p) for p in as_list(raw.get("항"))],
    }


def normalize_basic(raw):
    if not isinstance(raw, dict):
        raise LawApiError("LAW_API_INVALID_RESPONSE")
    return {
        "law_name": flatten_text(raw.get("법령명_한글")),
        "law_id": flatten_text(raw.get("법령ID")),
        "effective_date": to_iso_date(raw.get("시행일자")),
        "promulgation_date": to_iso_date(raw.get("공포일자")),
        "promulgation_number": flatten_text(raw.get("공포번호")),
    }


# ---------------------------------------------------------------- 진입점

def search_laws(query, page=1, transport=None):
    """법령명 검색 (현행 법령). -> {total, page, results[]}"""
    payload = fetch_law_json(
        "lawSearch.do", {"query": query, "display": SEARCH_PAGE_SIZE, "page": page}, transport
    )
    root = payload.get("LawSearch")
    if not isinstance(root, dict):
        raise LawApiError("LAW_API_INVALID_RESPONSE")
    try:
        total = int(root.get("totalCnt") or 0)
    except (TypeError, ValueError):
        total = 0
    return {"total": total, "page": page, "results": [normalize_search_entry(r) for r in as_list(root.get("law"))]}


def get_law_detail(mst, article=None, transport=None):
    """MST(법령일련번호)로 본문 조회. RELEVANT_ARTICLES(제50조·제54조)만 돌려준다. article='50' 이면 그 조문만.
    -> {mst, basic, articles[]}"""
    payload = fetch_law_json("lawService.do", {"MST": mst}, transport)
    detail = payload.get("법령")
    if not isinstance(detail, dict):
        raise LawApiError("LAW_API_INVALID_RESPONSE")
    articles = [
        normalize_article(unit)
        for unit in as_list((detail.get("조문") or {}).get("조문단위"))
        if flatten_text(unit.get("조문여부")) == "조문" and article_number_of(unit) in RELEVANT_ARTICLES
    ]
    if article:
        articles = [a for a in articles if a["article_number"] == article]
    return {"mst": mst, "basic": normalize_basic(detail.get("기본정보")), "articles": articles}


def find_current_mst(law_name, transport=None):
    """법령명이 정확히 같은 현행 법령의 MST. 부분 일치는 쓰지 않는다 (시행령·시행규칙 혼동 방지)."""
    results = search_laws(law_name, transport=transport)["results"]
    exact = [r for r in results if r["law_name"] == law_name]
    current = [r for r in exact if r["history_code"] == "현행"] or exact
    if not current:
        raise LawApiError("LAW_NOT_FOUND")
    return current[0]["mst"]


def get_labor_standards(article=None, mst=None, transport=None):
    """근로기준법 제50조·제54조. mst 를 주지 않으면 현행본을 검색해 쓴다."""
    return get_law_detail(mst or find_current_mst(LABOR_STANDARDS_ACT, transport), article, transport)
