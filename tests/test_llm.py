from src.llm import classify_error


def test_daily_quota_error_is_not_retried():
    # Hết hạn mức trong ngày: phải báo ngay, không thử lại
    msg = "429 RESOURCE_EXHAUSTED. quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier"
    assert classify_error(msg) == "quota"


def test_per_minute_limit_is_retried():
    msg = "429 RESOURCE_EXHAUSTED. quotaId: GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
    assert classify_error(msg) == "overload"


def test_overload_errors_are_retried():
    assert classify_error("503 UNAVAILABLE. The model is overloaded") == "overload"
    assert classify_error("504 DEADLINE_EXCEEDED. Deadline expired") == "overload"


def test_other_error_is_raised():
    assert classify_error("400 INVALID_ARGUMENT") == "other"


def test_openai_out_of_credit_is_not_retried():
    msg = "Error code: 429 - {'error': {'code': 'insufficient_quota'}}"
    assert classify_error(msg) == "quota"


def test_openai_rate_limit_is_retried():
    assert classify_error("Error code: 429 - {'error': {'code': 'rate_limit_exceeded'}}") == "overload"


def test_cache_key_keeps_gemini_entries_and_separates_providers():
    from src.llm import cache_key
    gemini = cache_key("gemini", "m", "s", "p", False, False)
    openai = cache_key("openai", "m", "s", "p", False, False)
    assert gemini != openai


def test_get_provider_reads_env(monkeypatch):
    from src.llm import get_provider
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("OPENAI_MODEL", "model-x")
    assert get_provider() == ("openai", "OPENAI_API_KEY", "model-x")
    monkeypatch.setenv("LLM_PROVIDER", "khac")
    import pytest
    with pytest.raises(RuntimeError):
        get_provider()
