import pytest


@pytest.fixture(autouse=True)
def draft_contract(settings):
    """기존 테스트는 웹 계약 초안(draft) 대역 서버를 쓴다. 엔진 테스트는 자체 fixture 에서 engine 으로 바꾼다."""
    settings.AI_CONTRACT = "draft"
