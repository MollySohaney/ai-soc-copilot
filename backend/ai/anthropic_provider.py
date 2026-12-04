"""Purpose: Call the Anthropic Messages API with a key the visitor supplied for this session."""

from __future__ import annotations

from time import monotonic

import httpx

from backend.ai.http_providers import _finish, post_json
from backend.ai.provider import AIRequest, AIResponse, AIResponseError, AIUsage

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"


class AnthropicProvider:
    """Send one bounded request using a caller-held key that is never stored or logged."""

    provider_name = "anthropic"

    def __init__(self, api_key: str, *, client: httpx.Client | None = None) -> None:
        self._api_key = api_key
        self._client = client

    def complete(self, request: AIRequest) -> AIResponse:
        """Return the model's text or raise a sanitized provider error."""
        started = monotonic()
        payload = {
            "model": request.model,
            "max_tokens": request.max_output_tokens,
            "system": request.system_instruction,
            "messages": [{"role": "user", "content": request.user_content}],
        }
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        }
        body, response = post_json(self._client, API_URL, headers, payload, request.timeout_seconds)
        try:
            text = "".join(b.get("text", "") for b in body["content"] if b.get("type") == "text")
        except (KeyError, TypeError, AttributeError) as error:
            raise AIResponseError("ai_bad_response", "The AI provider returned an unreadable response.") from error
        u = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        i, o = u.get("input_tokens"), u.get("output_tokens")
        usage = AIUsage(i, o, (i or 0) + (o or 0) if u else None)
        return _finish(self.provider_name, request, started, text, usage, response.headers.get("request-id"))
