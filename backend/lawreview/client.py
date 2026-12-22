"""공식 자료와 GMS 응답을 가져온다. 인증 URL과 외부 오류 본문은 반환하지 않는다."""

import http.client
import json
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from html.parser import HTMLParser
from time import sleep
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import APIException


class ServiceUnavailable(APIException):
    status_code = 503
    default_detail = "외부 서비스 연결 또는 설정을 확인하세요."


class InvalidSource(APIException):
    status_code = 502
    default_detail = "외부 서비스 응답이 계약과 일치하지 않습니다."


class LawServiceNotRequested(InvalidSource):
    default_detail = "법제처가 이 법령 조회 서비스를 미신청 상태로 반환했습니다."


TARGETS = {
    "001872": ("근로기준법", {"2", "11", "18", "50", "53", "54", "55", "56"}),
    "003058": ("근로기준법 시행령", {"7", "30"}),
}
LAW_HOST = "www.law.go.kr"
MAX_BYTES = 5 * 1024 * 1024


def exchange(host, method, path, *, payload=None, headers=None, attempts=1, timeout=12):
    # http.client는 기본 설정에서 요청 URL과 헤더를 로그에 쓰지 않는다.
    for attempt in range(attempts):
        if attempt:
            sleep(0.5)
        connection = http.client.HTTPSConnection(host, timeout=timeout)
        try:
            connection.request(method, path, body=payload, headers=headers or {})
            with connection.getresponse() as response:
                if response.status == 200:
                    data = response.read(MAX_BYTES + 1)
                    if len(data) <= MAX_BYTES:
                        return data
                    raise InvalidSource("외부 응답 허용 크기를 초과했습니다.")
                if response.status in (401, 403):
                    raise ServiceUnavailable("외부 서비스 인증이 거부되었습니다.")
                if response.status not in (429, 500, 502, 503, 504):
                    raise InvalidSource()
        except (OSError, http.client.HTTPException):
            pass
        finally:
            connection.close()
    raise ServiceUnavailable() from None


def law_xml(resource, params, *, target="eflaw"):
    if not settings.LAW_API_OC:
        raise ServiceUnavailable("법령 API 인증이 미설정입니다.")
    query = urlencode(dict(params, OC=settings.LAW_API_OC, target=target, type="XML"))
    raw = exchange(LAW_HOST, "GET", f"/DRF/{resource}.do?{query}", attempts=2)
    # 정책상 공식 XML은 DTD 및 사용자 정의 엔티티를 허용하지 않는다.
    try:
        text = raw.decode("utf-8-sig")
        start = text.lstrip().lower()
        if start.startswith(("<!doctype html", "<html")):
            if re.search(r"미신청된\s*목록\s*/\s*본문에\s*대한\s*접근", text):
                raise LawServiceNotRequested()
            raise InvalidSource(
                "법제처가 XML 대신 안내 페이지를 반환했습니다. OC와 공동활용 신청의 접근 설정을 확인하세요."
            )
        if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper() or "\x00" in text:
            raise ValueError()
        return ET.fromstring(text)
    except (UnicodeError, ValueError, ET.ParseError):
        raise InvalidSource("법령 API XML을 확인할 수 없습니다.") from None


def read_date(value):
    try:
        return datetime.strptime(value.strip(), "%Y%m%d").date()
    except (AttributeError, ValueError):
        raise InvalidSource("공식 시행일 또는 공포일을 확인할 수 없습니다.") from None


def law_catalogue(law_id, first_day, *, current_only=False):
    results = []
    states = "3" if current_only else "1,2,3" if first_day < timezone.localdate() else "2,3"
    for page in range(1, 6):
        root = law_xml("lawSearch", {
            "LID": law_id, "nw": states,
            "sort": "efdes", "display": 100, "page": page,
        })
        total = root.findtext("totalCnt", "").strip()
        if not total.isdecimal() or int(total) <= 0:
            raise InvalidSource("공식 법령 목록이 비어 있거나 형식이 잘못되었습니다.")
        for item in root.findall("law"):
            if item.findtext("법령ID", "").strip().zfill(6) != law_id:
                raise InvalidSource("다른 법령이 포함되어 있습니다.")
            mst = item.findtext("법령일련번호", "").strip()
            if not mst.isdecimal():
                raise InvalidSource("공식 법령 일련번호가 없습니다.")
            results.append((
                read_date(item.findtext("시행일자")),
                read_date(item.findtext("공포일자")),
                mst,
            ))
        if len(results) == int(total):
            return sorted(set(results))
        if len(results) > int(total) or not root.findall("law"):
            break
    raise InvalidSource("공식 법령 목록을 완전히 확인할 수 없습니다.")


def hierarchy(node, fields):
    # 식별키뿐 아니라 항·호·목의 계층과 순서를 보존한다.
    return [
        {child.tag: (hierarchy(child, fields) if len(child) else child.text or "")}
        for child in node if child.tag in fields
    ]


ARTICLE_FIELDS = {
    "조문번호", "조문가지번호", "조문제목", "조문내용", "항", "항번호", "항내용",
    "호", "호번호", "호내용", "목", "목번호", "목내용", "조문참고자료",
}
ARTICLE_TEXT_FIELDS = {"조문내용", "항내용", "호내용", "목내용"}


def body_text(node, fields):
    return "\n".join(
        item.text.strip() for item in node.iter()
        if item.tag in fields and item.text and item.text.strip()
    )


class PublicLawBody(HTMLParser):
    def __init__(self):
        super().__init__()
        self.metadata = {}
        self.articles = {}
        self.number = None
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("id") in {"lsId", "lsiSeq", "ancYd", "efYd"}:
            self.metadata[attrs["id"]] = attrs.get("value")
        if tag == "a" and not self.depth and (match := re.fullmatch(r"J(\d+):(\d+)", attrs.get("id", ""))):
            self.number = match[1] if match[2] == "0" else f"{match[1]}-{match[2]}"
        if tag == "div":
            if self.depth:
                self.depth += 1
            elif self.number and "lawcon" in attrs.get("class", "").split():
                self.depth = 1
                self.articles.setdefault(self.number, [])
        if self.depth and tag in {"p", "br"}:
            self.articles[self.number].append("\n")

    def handle_endtag(self, tag):
        if tag == "div" and self.depth:
            self.depth -= 1
            if not self.depth:
                self.number = None

    def handle_data(self, data):
        if self.depth:
            self.articles[self.number].append(data)


def public_law_preview(law_id, entry):
    effective, announced, mst = entry
    dates = {"lsiSeq": mst, "efYd": f"{effective:%Y%m%d}"}
    raw = exchange(LAW_HOST, "POST", "/LSW/lsInfoR.do", payload=urlencode(dict(
        dates, chrClsCd="010202", urlMode="lsInfoP", viewCls="lsInfoP", ancYnChk="0",
    )), headers={"Content-Type": "application/x-www-form-urlencoded"})
    parser = PublicLawBody()
    parser.feed(raw.decode("utf-8-sig"))
    parser.close()
    if parser.metadata != dict(dates, lsId=law_id, ancYd=f"{announced:%Y%m%d}"):
        raise InvalidSource("공개 법령 본문의 시행일 또는 식별자가 목록과 일치하지 않습니다.")
    name, numbers = TARGETS[law_id]
    articles = []
    for number, fragments in parser.articles.items():
        lines = "".join(fragments).splitlines()
        content = "\n".join(line.strip() for line in lines if line.strip())
        if content:
            articles.append({"number": number, "content": content, "effective_date": None})
    if not numbers.issubset({article["number"] for article in articles}):
        raise InvalidSource(f"{name} 현행 본문에 필수 조문이 누락됐습니다.")
    url = f"https://{LAW_HOST}/LSW/lsInfoP.do?{urlencode(dates)}"
    return {"law_id": law_id, "name": name, "announced_at": announced, "effective_date": effective, "edition": mst,
            "articles": articles, "source_url": url, "current_source": {"url": url, "effective_date": effective}}


def preview_laws():
    """오늘 시행 중인 버전의 본문을 조회 화면에 전달한다."""
    laws = []
    today = timezone.localdate()
    for law_id, (name, _) in TARGETS.items():
        catalogue = law_catalogue(law_id, today, current_only=True)
        current = max((entry for entry in catalogue if entry[0] <= today), default=None)
        if current is None:
            raise InvalidSource(f"오늘 시행 중인 {name} 버전을 확인할 수 없습니다.")
        laws.append(public_law_preview(law_id, current))
    return laws


def preview_law_period(start, end):
    laws = []
    for law_id, (name, _) in TARGETS.items():
        catalogue = law_catalogue(law_id, start)
        current = max((entry for entry in catalogue if entry[0] <= start), default=None)
        if current is None:
            raise InvalidSource(f"조회 시작일에 시행 중인 {name} 버전을 확인할 수 없습니다.")
        entries = [current] + [entry for entry in catalogue if start < entry[0] <= end]
        if len(entries) > 12:
            raise InvalidSource("법령 조회 기간을 좁혀 주세요.")
        laws.extend(public_law_preview(law_id, entry) for entry in entries)
    return laws


def law_body(law_id, entry):
    effective, announced, mst = entry
    used_promulgation_body = False
    try:
        root = law_xml("lawService", {"MST": mst, "efYd": effective.strftime("%Y%m%d")})
    except LawServiceNotRequested:
        root = law_xml("lawService", {"MST": mst}, target="law")
        used_promulgation_body = True
    info = root.find("기본정보")
    if info is None or root.findtext("기본정보/법령ID", "").strip().zfill(6) != law_id:
        raise InvalidSource("공식 법령 본문의 식별자가 일치하지 않습니다.")
    body_effective = read_date(info.findtext("시행일자"))
    body_announced = read_date(info.findtext("공포일자"))
    if body_effective != effective or body_announced != announced:
        if used_promulgation_body:
            raise InvalidSource(
                f"{TARGETS[law_id][0]} 시행일 기준 본문은 법제처에서 미신청으로 응답했습니다. "
                f"공포일 기준 본문의 날짜가 목록과 달라 저장할 수 없습니다 "
                f"(목록 시행 {effective}, 공포 {announced} / 본문 시행 {body_effective}, 공포 {body_announced})."
            )
        raise InvalidSource("공식 법령 목록과 본문의 날짜가 일치하지 않습니다.")
    name, numbers = TARGETS[law_id]
    number_string = info.findtext("공포번호", "").strip()
    if not number_string.isdecimal():
        raise InvalidSource("공식 공포번호를 확인할 수 없습니다.")
    source = f"https://www.law.go.kr/법령/{name}/({effective:%Y%m%d},{number_string},{announced:%Y%m%d})"
    common = {
        "external_law_id": law_id, "law_name": name, "announced_at": announced.isoformat(),
        "edition": mst, "source_url": source,
    }
    articles = []
    for article in root.findall("조문/조문단위"):
        raw_number = article.findtext("조문번호", "").strip()
        branch = article.findtext("조문가지번호", "0").strip()
        if not raw_number.isdecimal() or (branch and not branch.isdecimal()):
            raise InvalidSource("조문 식별자를 확인할 수 없습니다.")
        number = str(int(raw_number))
        if number not in numbers or int(branch or "0"):
            continue
        if not (text := body_text(article, ARTICLE_TEXT_FIELDS)):
            raise InvalidSource("수집 대상 조문의 원문이 누락되었습니다.")
        article_start = article.findtext("조문시행일자", "").strip()
        articles.append(dict(
            common, article_number=number, content=text,
            effective_date=(read_date(article_start) if article_start else effective).isoformat(),
            structure=hierarchy(article, ARTICLE_FIELDS),
        ))
    if {row["article_number"] for row in articles} != numbers:
        raise InvalidSource("수집 대상 조문이 일부 누락되었습니다. 삭제 여부는 별도 확인이 필요합니다.")
    if law_id == "003058":
        annex = next((item for item in root.findall("별표/별표단위")
                      if item.findtext("별표번호", "").strip().lstrip("0") in ("1", "100")
                      and not item.findtext("별표가지번호", "").strip().lstrip("0")), None)
        if annex is None:
            raise InvalidSource("시행령 별표 1을 확인할 수 없습니다.")
        content = body_text(annex, {"별표내용"})
        annex_start = annex.findtext("별표시행일자", "").strip()
        attachment = annex.findtext("별표서식PDF파일링크", "")
        parsed = urlsplit(attachment)
        # 공식 웹 원문 링크만 보관하고 API 링크나 쿼리는 남기지 않는다.
        if parsed.hostname in (LAW_HOST, "law.go.kr") and not parsed.query and not parsed.fragment and parsed.path.startswith("/"):
            official_link = f"https://www.law.go.kr{parsed.path}"
        else:
            official_link = source
        title = body_text(annex, {"별표제목", "별표제목문자열"})
        if not (content or title):
            raise InvalidSource("공식 별표 식별 정보를 확인할 수 없습니다.")
        articles.append(dict(
            common, article_number="별표 1", content=content or title,
            effective_date=(read_date(annex_start) if annex_start else effective).isoformat(),
            structure=hierarchy(annex, {"별표제목", "별표내용"}),
            missing_text=not bool(content), attachment_url=official_link,
        ))
    addenda = [
        hierarchy(item, {"부칙공포일자", "부칙공포번호", "부칙내용"})
        for item in root.findall("부칙/부칙단위")
    ]
    return articles, dict(common, effective_date=effective.isoformat(), addenda=addenda)


def fetch_laws(start, end):
    articles, editions = [], []
    for law_id in TARGETS:
        catalogue = law_catalogue(law_id, start)
        current = [entry for entry in catalogue if entry[0] <= start]
        if not current:
            raise InvalidSource("조회 시작일에 해당하는 법령 버전을 확인할 수 없습니다.")
        requested = [current[-1]] + [entry for entry in catalogue if start < entry[0] <= end]
        upcoming = next((entry for entry in catalogue if entry[0] > end), None)
        if upcoming:
            requested.append(upcoming)
        if len(requested) > 12:
            raise InvalidSource("법령 조회 기간을 좁혀 주세요.")
        for entry in requested:
            rows, edition = law_body(law_id, entry)
            articles.extend(rows)
            editions.append(edition)
    return {"articles": articles, "editions": editions}


def gms_chat(messages):
    if not all((settings.GMS_API_KEY, settings.GMS_BASE_URL, settings.LAW_LLM_MODEL)):
        raise ServiceUnavailable("GMS 주소, 모델 또는 인증이 미설정입니다.")
    try:
        address = urlsplit(settings.GMS_BASE_URL)
        if (
            address.scheme != "https" or address.netloc != "gms.ssafy.io"
            or address.query or address.fragment
            or not address.path.rstrip("/").startswith("/gmsapi/")
        ):
            raise ValueError()
        path = address.path.rstrip("/")
        responses_api = path.endswith("/responses")
        if not responses_api and not path.endswith("/chat/completions"):
            path += "/chat/completions"
        payload = {"model": settings.LAW_LLM_MODEL}
        if responses_api:
            payload.update(input=messages, store=False)
        else:
            payload["messages"] = messages
        response = exchange(
            "gms.ssafy.io", "POST", path,
            payload=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + settings.GMS_API_KEY, "Content-Type": "application/json"},
            timeout=75,
        )
        result = json.loads(response)
        if responses_api:
            if result["status"] != "completed":
                raise ValueError()
            raw = "".join(
                part["text"]
                for item in result["output"] if item["type"] == "message"
                for part in item["content"] if part["type"] == "output_text"
            )
        else:
            raw = result["choices"][0]["message"]["content"]
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 30000:
            raise ValueError()
        return raw
    except (ValueError, KeyError, IndexError, TypeError):
        raise InvalidSource("GMS 응답을 확인할 수 없습니다.") from None
