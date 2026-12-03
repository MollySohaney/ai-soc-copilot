"""Purpose: Provide the no-database entry screen: bring your own API key, or explore a demo.

The key lives only in this browser session's server-side Streamlit state. It is never
written to disk, logged, or sent anywhere except the AI provider the visitor chose.
"""

from __future__ import annotations

import streamlit as st

from backend.ai.anthropic_provider import DEFAULT_MODEL, MODEL_OPTIONS, AnthropicProvider
from config.settings import AppConfig

_MODE_KEY = "_byok_mode"
_KEY_KEY = "_byok_api_key"
_MODEL_KEY = "_byok_model"
MODE_LIVE = "live"
MODE_DEMO = "demo"


def get_mode() -> str | None:
    """Return ``live``, ``demo``, or ``None`` when the visitor has not chosen yet."""
    return st.session_state.get(_MODE_KEY)


def is_live() -> bool:
    return get_mode() == MODE_LIVE and bool(st.session_state.get(_KEY_KEY))


def get_provider() -> AnthropicProvider | None:
    key = st.session_state.get(_KEY_KEY)
    return AnthropicProvider(key) if key and is_live() else None


def get_model() -> str:
    return st.session_state.get(_MODEL_KEY, DEFAULT_MODEL)


def valid_key_format(key: str) -> bool:
    """Cheap sanity check only; the provider is the real authority on validity."""
    return key.startswith("sk-ant-") and len(key) >= 20 and key.isprintable() and " " not in key


def end_session() -> None:
    """Forget the key and every piece of analysis held for this visitor."""
    st.session_state.clear()


def render_gate(config: AppConfig) -> None:
    """Render the key-entry / demo choice screen."""
    st.title(config.app_name)
    st.caption("Use your own AI key, or explore a demo. Nothing you enter is stored on our servers.")

    with st.container(border=True):
        st.markdown("**Use your own Anthropic API key**")
        with st.form("byok_form", clear_on_submit=True):
            key = st.text_input(
                "Anthropic API key",
                type="password",
                placeholder="sk-ant-...",
                autocomplete="off",
            )
            model = st.selectbox("Model", MODEL_OPTIONS, index=MODEL_OPTIONS.index(DEFAULT_MODEL))
            submitted = st.form_submit_button(
                "Start", type="primary", icon=":material/key:", width="stretch"
            )
        st.caption(
            "Your key stays in this browser session only: it is not saved to a database or disk "
            "and is forgotten when you close the tab or sign out. Your alerts and results are "
            "not kept either; download them to keep a copy."
        )
    if submitted:
        key = key.strip()
        if not valid_key_format(key):
            st.error("That doesn't look like an Anthropic API key (it should start with sk-ant-).")
        else:
            st.session_state[_KEY_KEY] = key
            st.session_state[_MODEL_KEY] = model
            st.session_state[_MODE_KEY] = MODE_LIVE
            st.rerun()

    st.divider()
    st.markdown("**Just looking around?**")
    st.caption("Demo mode uses simulated output. No key is needed and no AI service is called.")
    if st.button("Explore the demo", icon=":material/explore:", width="stretch", key="byok_demo"):
        st.session_state[_MODE_KEY] = MODE_DEMO
        st.rerun()
