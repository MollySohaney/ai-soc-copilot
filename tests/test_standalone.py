"""Purpose: Verify the no-database bring-your-own-key provider and analysis normalization."""

from __future__ import annotations

import json

import httpx
import pytest

from app.components.byok import valid_key_format
from backend.ai.anthropic_provider import AnthropicProvider
from backend.ai.provider import AIProviderError, AIRequest, AIResponseError, FakeAIProvider
from backend.ai.standalone_analysis import analyze, normalize

REQ = AIRequest("sys", "user", "claude-sonnet-5-5", 100, 5.0)
SECRET = "sk-ant-secret-key-1234567890"


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_provider_sends_key_header_and_parses_text() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["key"] = request.headers["x-api-key"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "hi"}],
                                         "usage": {"input_tokens": 3, "output_tokens": 2}})

    out = AnthropicProvider(SECRET, client=_client(handler)).complete(REQ)
    assert out.content == "hi" and out.usage.total_tokens == 5
    assert seen["key"] == SECRET and seen["body"]["model"] == "claude-sonnet-5-5"


@pytest.mark.parametrize("status,code", [(401, "ai_invalid_key"), (429, "ai_rate_limited"), (500, "ai_provider_error")])
def test_provider_errors_are_sanitized(status: int, code: str) -> None:
    client = _client(lambda r: httpx.Response(status, text=f"leak {SECRET}"))
    with pytest.raises(AIProviderError) as info:
        AnthropicProvider(SECRET, client=client).complete(REQ)
    assert info.value.code == code and SECRET not in info.value.safe_message


def test_normalize_clamps_and_drops_unknown_fields() -> None:
    out = normalize({"summary": "s", "severity": "bogus", "risk_score": 999, "confidence": "x",
                     "evil": "field", "iocs": [{"type": "IP", "value": "1.1.1.1"}, {"value": ""}]})
    assert out["severity"] == "Medium" and out["risk_score"] == 100 and out["risk_label"] == "CRITICAL RISK"
    assert out["confidence"] == 0 and "evil" not in out and len(out["iocs"]) == 1


def test_analyze_rejects_non_json_and_missing_summary() -> None:
    with pytest.raises(AIResponseError):
        analyze(FakeAIProvider(content="not json"), "alert", model="m")
    with pytest.raises(AIResponseError):
        analyze(FakeAIProvider(content="{}"), "alert", model="m")


def test_analyze_extracts_json_from_wrapped_reply() -> None:
    provider = FakeAIProvider(content='Here: {"summary": "ok"} done')
    assert analyze(provider, "alert", model="m")["summary"] == "ok"


@pytest.mark.parametrize("key,ok", [(SECRET, True), ("hello", False), ("sk-ant- has space 1234567", False)])
def test_key_format_check(key: str, ok: bool) -> None:
    assert valid_key_format(key) is ok


def test_gate_then_live_and_demo_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The gate needs no API or database; the key is held only in session state."""
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    from config.settings import load_config

    monkeypatch.setenv("STANDALONE_MODE", "true")
    load_config.cache_clear()
    script = Path(__file__).resolve().parents[1] / "app" / "main.py"
    try:
        live = AppTest.from_file(str(script), default_timeout=30).run()
        assert not live.exception and [b.label for b in live.button] == ["Start", "Explore the demo"]
        live.text_input[0].input(SECRET)
        live.button[0].click()
        live.run()
        assert not live.exception and live.session_state["_byok_mode"] == "live"

        demo = AppTest.from_file(str(script), default_timeout=30).run()
        next(b for b in demo.button if b.key == "byok_demo").click()
        demo.run()
        next(b for b in demo.button if b.key == "sample_paste").click()
        demo.run()
        assert not demo.exception and "_byok_api_key" not in demo.session_state
    finally:
        load_config.cache_clear()
