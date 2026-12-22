import pytest


@pytest.fixture(autouse=True)
def isolated_ai_settings(settings):
    """테스트가 개발자 .env 의 AI 설정(실제 엔진 연결 등)에 따라 달라지지 않도록 모의 계약을 기본으로 둔다.
    실제 엔진 계약을 시험하는 테스트는 각자 settings 로 덮어쓴다."""
    settings.AI_MOCK = True
    settings.AI_CONTRACT = "draft"
