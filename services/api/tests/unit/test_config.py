from app.core.config import Settings


def test_settings_defaults():
    s = Settings(_env_file=None)
    assert s.app_name == "JARVIS API"
    assert s.llm_configured is False
    assert s.access_token_minutes == 15


def test_settings_env_prefix(monkeypatch):
    monkeypatch.setenv("JARVIS_LLM_BASE_URL", "https://api.deepseek.com/v1")
    s = Settings(_env_file=None)
    assert s.llm_base_url == "https://api.deepseek.com/v1"
    assert s.llm_configured is False  # key 未配仍为 False
    monkeypatch.setenv("JARVIS_LLM_API_KEY", "sk-test")
    assert Settings(_env_file=None).llm_configured is True
