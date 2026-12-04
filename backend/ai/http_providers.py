"""Purpose: Provide bring-your-own-key AI providers for OpenAI, Gemini and OpenAI-compatible APIs."""

from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass
from time import monotonic
from typing import Any
from urllib.parse import urlsplit

import httpx

from backend.ai.provider import (
    AIProvider,
    AIProviderError,
    AIRequest,
    AIResponse,
    AIResponseError,
    AITimeoutError,
    AIUnavailableError,
    AIUsage,
)


@dataclass(frozen=True)
class ProviderSpec:
    """Describe one provider choice offered to visitors."""

    id: str
    label: str
    default_model: str
    models: tuple[str, ...]
    key_hint: str
    needs_base_url: bool = False
    key_required: bool = True


PROVIDERS: dict[str, ProviderSpec] = {
    spec.id: spec
    for spec in (
        ProviderSpec("anthropic", "Anthropic (Claude)", "claude-sonnet-5-5",
                     ("claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"), "sk-ant-..."),
        ProviderSpec("openai", "OpenAI", "gpt-4o-mini", ("gpt-4o-mini", "gpt-4o"), "sk-..."),
        ProviderSpec("gemini", "Google Gemini", "gemini-2.0-flash",
                     ("gemini-2.0-flash", "gemini-1.5-pro"), "AIza..."),
        ProviderSpec("custom", "OpenAI-compatible (Mistral, Groq, OpenRouter, Ollama, ...)", "",
                     (), "API key (optional for local servers)", needs_base_url=True, key_required=False),
    )
}

_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$")


class InvalidProviderConfig(ValueError):
    """Raised for a bad model name, key, or base URL; the message is safe to show."""


def valid_key_format(key: str, *, required: bool = True) -> bool:
    """Cheap sanity check only; the provider is the real authority on validity."""
    if not key:
        return not required
    return 8 <= len(key) <= 300 and key.isprintable() and not any(c.isspace() for c in key)


def validate_model(model: str) -> str:
    model = model.strip()
    if not _MODEL_RE.fullmatch(model):
        raise InvalidProviderConfig("Enter a valid model name.")
    return model


def validate_base_url(url: str, *, allow_private: bool) -> str:
    """Require an https URL whose host does not resolve to an internal address."""
    parts = urlsplit(url.strip())
    if parts.scheme not in {"https", "http"} or not parts.hostname or parts.username or parts.password:
        raise InvalidProviderConfig("Enter a base URL like https://api.example.com/v1.")
    if parts.query or parts.fragment:
        raise InvalidProviderConfig("The base URL must not contain a query or fragment.")
    if not allow_private:
        if parts.scheme != "https":
            raise InvalidProviderConfig("The base URL must use https.")
        try:
            infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
        except socket.gaierror as error:
            raise InvalidProviderConfig("Could not resolve that host.") from error
        for info in infos:
            address = ipaddress.ip_address(info[4][0])
            if not address.is_global:
                raise InvalidProviderConfig("That address is not allowed: it points to a private or internal network.")
    return url.strip().rstrip("/")


def post_json(
    client: httpx.Client | None, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float
) -> tuple[dict[str, Any], httpx.Response]:
    """POST and map every failure to a sanitized AIProviderError (never echoes bodies or keys)."""
    try:
        if client is not None:
            response = client.post(url, json=payload, headers=headers, timeout=timeout)
        else:
            with httpx.Client(timeout=timeout, follow_redirects=False) as own:
                response = own.post(url, json=payload, headers=headers)
    except httpx.TimeoutException as error:
        raise AITimeoutError("ai_timeout", "The AI request timed out.", retryable=True) from error
    except httpx.HTTPError as error:
        raise AIUnavailableError("ai_unreachable", "Could not reach the AI provider.", retryable=True) from error
    if response.status_code in (401, 403):
        raise AIUnavailableError("ai_invalid_key", "The API key was rejected. Check it and try again.")
    if response.status_code == 429:
        raise AIProviderError("ai_rate_limited", "The AI provider rate limit was reached.", retryable=True)
    if response.status_code >= 400:
        raise AIResponseError("ai_provider_error", f"The AI provider returned HTTP {response.status_code}.")
    try:
        body = response.json()
    except ValueError as error:
        raise AIResponseError("ai_bad_response", "The AI provider returned an unreadable response.") from error
    if not isinstance(body, dict):
        raise AIResponseError("ai_bad_response", "The AI provider returned an unreadable response.")
    return body, response


def _finish(provider: str, request: AIRequest, started: float, text: str, usage: AIUsage, rid: str | None) -> AIResponse:
    if not text.strip():
        raise AIResponseError("ai_empty_response", "The AI provider returned no content.")
    return AIResponse(
        content=text, provider=provider, model=request.model,
        latency_ms=max(0, round((monotonic() - started) * 1000)), usage=usage, request_id=rid,
    )


class OpenAICompatibleProvider:
    """Chat Completions API: OpenAI itself and the many services that mimic it."""

    def __init__(self, api_key: str, *, base_url: str = "https://api.openai.com/v1",
                 provider_name: str = "openai", client: httpx.Client | None = None) -> None:
        self.provider_name = provider_name
        self._key, self._base, self._client = api_key, base_url.rstrip("/"), client

    def complete(self, request: AIRequest) -> AIResponse:
        started = monotonic()
        official = self.provider_name == "openai"
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [
                {"role": "system", "content": request.system_instruction},
                {"role": "user", "content": request.user_content},
            ],
            # OpenAI's newer models reject max_tokens; most compatible servers only know it.
            ("max_completion_tokens" if official else "max_tokens"): request.max_output_tokens,
        }
        headers = {"content-type": "application/json"}
        if self._key:
            headers["authorization"] = f"Bearer {self._key}"
        body, response = post_json(self._client, f"{self._base}/chat/completions", headers, payload, request.timeout_seconds)
        try:
            text = body["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as error:
            raise AIResponseError("ai_bad_response", "The AI provider returned an unreadable response.") from error
        u = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        usage = AIUsage(u.get("prompt_tokens"), u.get("completion_tokens"), u.get("total_tokens"))
        return _finish(self.provider_name, request, started, text, usage, response.headers.get("x-request-id"))


class GeminiProvider:
    """Google Generative Language API (generateContent)."""

    provider_name = "gemini"
    _BASE = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, api_key: str, *, client: httpx.Client | None = None) -> None:
        self._key, self._client = api_key, client

    def complete(self, request: AIRequest) -> AIResponse:
        started = monotonic()
        model = validate_model(request.model)
        payload = {
            "systemInstruction": {"parts": [{"text": request.system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": request.user_content}]}],
            "generationConfig": {"maxOutputTokens": request.max_output_tokens},
        }
        headers = {"content-type": "application/json", "x-goog-api-key": self._key}
        body, response = post_json(self._client, f"{self._BASE}/{model}:generateContent", headers, payload, request.timeout_seconds)
        try:
            parts = body["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise AIResponseError("ai_bad_response", "The AI provider returned an unreadable response.") from error
        u = body.get("usageMetadata") if isinstance(body.get("usageMetadata"), dict) else {}
        usage = AIUsage(u.get("promptTokenCount"), u.get("candidatesTokenCount"), u.get("totalTokenCount"))
        return _finish(self.provider_name, request, started, text, usage, response.headers.get("x-request-id"))


def build_provider(
    provider_id: str, api_key: str, *, base_url: str | None = None, allow_private: bool = False
) -> AIProvider:
    """Build the provider a visitor chose; raises InvalidProviderConfig for bad input."""
    from backend.ai.anthropic_provider import AnthropicProvider

    spec = PROVIDERS.get(provider_id)
    if spec is None:
        raise InvalidProviderConfig("Unknown provider.")
    if provider_id == "anthropic":
        return AnthropicProvider(api_key)
    if provider_id == "openai":
        return OpenAICompatibleProvider(api_key)
    if provider_id == "gemini":
        return GeminiProvider(api_key)
    if not base_url:
        raise InvalidProviderConfig("Enter the provider's base URL.")
    return OpenAICompatibleProvider(
        api_key, base_url=validate_base_url(base_url, allow_private=allow_private), provider_name="custom"
    )
