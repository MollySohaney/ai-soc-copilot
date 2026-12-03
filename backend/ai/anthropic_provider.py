"""Purpose: Call the Anthropic Messages API with a key the visitor supplied for this session."""

from __future__ import annotations

from time import monotonic

import httpx

from backend.ai.provider import (
    AIProviderError,
    AIRequest,
    AIResponse,
    AIResponseError,
    AITimeoutError,
    AIUnavailableError,
    AIUsage,
)

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-sonnet-5-5"
MODEL_OPTIONS = ("claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5")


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
        try:
            if self._client is not None:
                response = self._client.post(
                    API_URL, json=payload, headers=headers, timeout=request.timeout_seconds
                )
            else:
                with httpx.Client(timeout=request.timeout_seconds) as client:
                    response = client.post(API_URL, json=payload, headers=headers)
        except httpx.TimeoutException as error:
            raise AITimeoutError("ai_timeout", "The AI request timed out.", retryable=True) from error
        except httpx.HTTPError as error:
            raise AIUnavailableError(
                "ai_unreachable", "Could not reach the AI provider.", retryable=True
            ) from error

        if response.status_code in (401, 403):
            raise AIUnavailableError("ai_invalid_key", "The API key was rejected. Check it and try again.")
        if response.status_code == 429:
            raise AIProviderError("ai_rate_limited", "The AI provider rate limit was reached.", retryable=True)
        if response.status_code >= 400:
            raise AIResponseError("ai_provider_error", f"The AI provider returned HTTP {response.status_code}.")

        try:
            body = response.json()
            text = "".join(
                block.get("text", "") for block in body["content"] if block.get("type") == "text"
            )
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise AIResponseError("ai_bad_response", "The AI provider returned an unreadable response.") from error
        if not text.strip():
            raise AIResponseError("ai_empty_response", "The AI provider returned no content.")

        usage = body.get("usage") or {}
        in_tokens, out_tokens = usage.get("input_tokens"), usage.get("output_tokens")
        return AIResponse(
            content=text,
            provider=self.provider_name,
            model=request.model,
            latency_ms=max(0, round((monotonic() - started) * 1000)),
            usage=AIUsage(
                input_tokens=in_tokens,
                output_tokens=out_tokens,
                total_tokens=(in_tokens or 0) + (out_tokens or 0) if usage else None,
            ),
            request_id=response.headers.get("request-id"),
        )
