"""Purpose: Provide the no-database entry screen: bring your own API key, or explore a demo.

The key lives only in this browser session's server-side Streamlit state. It is never
written to disk, logged, or sent anywhere except the AI provider the visitor chose.
"""

from __future__ import annotations

import streamlit as st

from backend.ai.http_providers import (
    PROVIDERS,
    InvalidProviderConfig,
    build_provider,
    valid_key_format,
    validate_model,
)
from backend.ai.provider import AIProvider
from config.settings import AppConfig, load_config

_MODE_KEY = "_byok_mode"
_KEY_KEY = "_byok_api_key"
_PROVIDER_KEY = "_byok_provider"
_BASE_URL_KEY = "_byok_base_url"
_MODEL_KEY = "_byok_model"
MODE_LIVE = "live"
MODE_DEMO = "demo"

__all__ = ["end_session", "get_mode", "get_model", "get_provider", "is_live", "render_gate", "describe"]


def get_mode() -> str | None:
    """Return ``live``, ``demo``, or ``None`` when the visitor has not chosen yet."""
    return st.session_state.get(_MODE_KEY)


def is_live() -> bool:
    return get_mode() == MODE_LIVE and _PROVIDER_KEY in st.session_state


def get_model() -> str:
    return st.session_state.get(_MODEL_KEY, "")


def describe() -> str:
    """Short, key-free label for the sidebar."""
    spec = PROVIDERS.get(st.session_state.get(_PROVIDER_KEY, ""))
    return f"Your own key · {spec.label.split(' (')[0]} · {get_model()}" if spec else "Demo · simulated output"


def get_provider() -> AIProvider | None:
    """Build a provider from session state, or ``None`` if the config is no longer valid."""
    if not is_live():
        return None
    try:
        return build_provider(
            st.session_state[_PROVIDER_KEY],
            st.session_state.get(_KEY_KEY, ""),
            base_url=st.session_state.get(_BASE_URL_KEY),
            allow_private=load_config().allow_private_provider_urls,
        )
    except InvalidProviderConfig as error:
        st.error(str(error))
        return None


def end_session() -> None:
    """Forget the key and every piece of analysis held for this visitor."""
    st.session_state.clear()


def render_gate(config: AppConfig) -> None:
    """Render the provider / key entry and demo choice screen."""
    st.title(config.app_name)
    st.caption("Use your own AI key, or explore a demo. Nothing you enter is stored on our servers.")

    with st.container(border=True):
        st.markdown("**Use your own AI API key**")
        # Outside the form so the model and URL fields update when the provider changes.
        provider_id = st.selectbox(
            "Provider", list(PROVIDERS), format_func=lambda p: PROVIDERS[p].label, key="byok_provider_choice"
        )
        spec = PROVIDERS[provider_id]
        with st.form("byok_form", clear_on_submit=True):
            base_url = ""
            if spec.needs_base_url:
                base_url = st.text_input(
                    "Base URL", placeholder="https://api.groq.com/openai/v1", help="The URL ending in /v1 that serves /chat/completions."
                )
            model = st.text_input(
                "Model", value=spec.default_model, placeholder="model name",
                help=("Examples: " + ", ".join(spec.models)) if spec.models else None,
            )
            key = st.text_input("API key", type="password", placeholder=spec.key_hint, autocomplete="off")
            submitted = st.form_submit_button("Start", type="primary", icon=":material/key:", width="stretch")
        st.caption(
            "Your key stays in this browser session only: it is not saved to a database or disk "
            "and is forgotten when you close the tab or end the session. Your alerts and results "
            "are not kept either; download them to keep a copy."
        )

    if submitted:
        key = key.strip()
        try:
            if not valid_key_format(key, required=spec.key_required):
                raise InvalidProviderConfig("That doesn't look like a valid API key.")
            model = validate_model(model)
            build_provider(provider_id, key, base_url=base_url, allow_private=config.allow_private_provider_urls)
        except InvalidProviderConfig as error:
            st.error(str(error))
        else:
            st.session_state.update({
                _KEY_KEY: key, _PROVIDER_KEY: provider_id, _MODEL_KEY: model,
                _BASE_URL_KEY: base_url.strip(), _MODE_KEY: MODE_LIVE,
            })
            st.rerun()

    st.divider()
    st.markdown("**Just looking around?**")
    st.caption("Demo mode uses simulated output. No key is needed and no AI service is called.")
    if st.button("Explore the demo", icon=":material/explore:", width="stretch", key="byok_demo"):
        st.session_state[_MODE_KEY] = MODE_DEMO
        st.rerun()
