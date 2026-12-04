"""Purpose: Render the Analyze Alert upload/paste workflow and mock AI analysis results."""

from __future__ import annotations

from html import escape

import streamlit as st

from ..components import api_state, byok
from ..components.layout import (
    render_checklist,
    render_bullet_list,
    render_html_block,
    render_ioc_chips,
    render_risk_gauge,
)
from ..components.theme import render_shell_end, render_shell_start
from ..data.mock_data import ANALYSIS_RESULT, PLATFORM_OPTIONS, SAMPLE_ALERT_JSON
import json

from backend.ai import standalone_analysis
from backend.ai.provider import AIProviderError
from backend.services.upload_service import AlertUploadService
from config.settings import AppConfig


def _run_live_analysis(alert_text: str, *, key: str) -> None:
    """Analyze with the visitor's own key. Result is held in session only."""
    if not alert_text.strip():
        st.warning("Paste or upload an alert first.")
        return
    provider = byok.get_provider()
    if provider is None:
        return
    try:
        with st.spinner("Analyzing with your API key..."):
            result = standalone_analysis.analyze(provider, alert_text, model=byok.get_model())
    except AIProviderError as error:
        st.error(error.safe_message, icon=":material/error:")
        return
    st.session_state["live_analysis"] = result
    st.session_state["analysis_ready"] = True


def _analysis_buttons(alert_text: str, *, key: str) -> None:
    if byok.is_live():
        if st.button("Analyze with my AI key", type="primary", key=f"live_{key}"):
            _run_live_analysis(alert_text, key=key)
    elif st.button("Show sample output", type="primary", key=f"sample_{key}"):
        st.session_state["analysis_ready"] = True
        st.session_state.pop("live_analysis", None)


def _render_upload_tab(config: AppConfig, upload_service: AlertUploadService) -> None:
    with st.container(border=True):
        render_html_block(
            """
            <div style="text-align:center; padding:1.4rem 1rem;">
              <div style="font-size:1.05rem; font-weight:700; color:var(--text-primary);">
                Drop a security alert here
              </div>
              <div style="color:var(--text-secondary); font-size:0.88rem; margin-top:0.4rem;">
                Supports JSON, CSV, TXT
              </div>
            </div>
            """
        )
        uploaded_file = st.file_uploader(
            label="Choose File",
            type=config.allowed_upload_types,
            help=f"Max file size: {config.max_upload_size_mb} MB",
            key="analyze_upload",
        )
        st.caption(f"Max file size: {config.max_upload_size_mb} MB")

        if uploaded_file is None:
            return

        result = upload_service.process_upload(file_name=uploaded_file.name, content=uploaded_file.getvalue())
        if not result.is_valid:
            st.error(result.message)
            return

        st.success(result.message)
        if byok.is_live():
            _analysis_buttons(uploaded_file.getvalue().decode("utf-8", errors="replace"), key="upload")
        elif st.button("Show sample output", type="primary", key="analyze_from_upload"):
            st.session_state["analysis_ready"] = True


def _render_paste_tab() -> None:
    with st.container(border=True):
        render_html_block('<div class="soc-card-label">Alert payload</div>')
        alert_text = st.text_area(
            label="Paste alert JSON",
            value=SAMPLE_ALERT_JSON,
            height=220,
            key="analyze_paste_text",
            label_visibility="collapsed",
        )
        st.selectbox("Platform", options=PLATFORM_OPTIONS, index=0, key="analyze_platform")
        if byok.get_mode() is None:
            if st.button("Show sample output", type="primary", key="analyze_from_paste"):
                st.session_state["analysis_ready"] = True
        else:
            _analysis_buttons(alert_text, key="paste")


def _render_analysis_results() -> None:
    live = st.session_state.get("live_analysis")
    result = live if live else ANALYSIS_RESULT
    with st.container(border=True):
        if live:
            render_html_block('<div class="soc-section-title">AI analysis</div>')
            st.caption(
                "Generated with your API key. Advisory only; verify against the source alert. "
                "Nothing is saved: download it to keep a copy."
            )
            st.download_button(
                "Download analysis (JSON)",
                data=json.dumps(live, indent=2),
                file_name="alert-analysis.json",
                mime="application/json",
                icon=":material/download:",
                key="download_analysis",
            )
        else:
            render_html_block('<div class="soc-section-title">Simulated analysis</div>')
            st.caption("This is fixed sample output. It does not analyze the pasted alert or call an AI provider.")
        render_html_block(f'<p class="soc-note">{escape(result["summary"])}</p>')
        render_html_block(
            f"""
            <div class="soc-inline-list" style="margin-top:0.9rem;">
              <span><strong style="color:var(--text-primary);">Severity:</strong> {escape(str(result['severity']))}</span>
              <span><strong style="color:var(--text-primary);">Confidence:</strong> {int(result['confidence'])}%</span>
              <span><strong style="color:var(--text-primary);">Category:</strong> {escape(str(result['category']))}</span>
            </div>
            """
        )

    st.markdown('<div style="margin-top:1rem;"></div>', unsafe_allow_html=True)
    col_risk, col_mitre = st.columns([1.75, 1])
    with col_risk:
        with st.container(border=True):
            render_html_block('<div class="soc-section-title">Risk Score</div>')
            render_risk_gauge(result["risk_score"], result["risk_label"])
            render_html_block('<div class="soc-card-label" style="margin-top:1.1rem;">RISK FACTORS</div>')
            render_bullet_list(result["risk_factors"])
    with col_mitre:
        with st.container(border=True):
            mitre = result["mitre"]
            render_html_block(
                f"""
                <div class="soc-section-title">MITRE ATT&amp;CK</div>
                <div class="soc-card-label">TACTIC</div>
                <div style="color:var(--text-primary); font-weight:600; margin-bottom:0.8rem;">{escape(mitre['tactic'])}</div>
                <div class="soc-card-label">TECHNIQUE</div>
                <div class="soc-mono" style="font-size:0.98rem; margin-bottom:0.6rem;">{escape(mitre['technique_id'])} — {escape(mitre['technique'])} ↗</div>
                <div class="soc-card-label">SUB-TECHNIQUE</div>
                <div class="soc-mono" style="font-size:0.92rem;">{escape(mitre['sub_technique_id'])} — {escape(mitre['sub_technique'])} ↗</div>
                """
            )

    st.markdown('<div style="margin-top:1rem;"></div>', unsafe_allow_html=True)
    with st.container(border=True):
        render_html_block('<div class="soc-section-title">Indicators of Compromise</div>')
        render_ioc_chips(result["iocs"])

    st.markdown('<div style="margin-top:1rem;"></div>', unsafe_allow_html=True)
    col_checklist, col_fp = st.columns([1.75, 1])
    with col_checklist:
        with st.container(border=True):
            render_html_block('<div class="soc-section-title">Investigation Checklist</div>')
            render_checklist(result["checklist"], key_prefix="analysis_checklist")
    with col_fp:
        with st.container(border=True):
            render_html_block('<div class="soc-section-title">False Positive Considerations</div>')
            render_bullet_list(result["false_positives"])

    st.markdown('<div style="margin-top:1rem;"></div>', unsafe_allow_html=True)
    with st.container(border=True):
        render_html_block('<div class="soc-section-title">Recommended Response</div>')
        response_cols = st.columns(3)
        for col, (stage, actions) in zip(response_cols, result["response"].items()):
            with col:
                render_html_block(f'<div class="soc-case-name">{stage}</div>')
                render_bullet_list(actions)

    st.caption("Follow-up actions are not part of this sample workflow.")


def render(config: AppConfig, upload_service: AlertUploadService) -> None:
    """Render the Analyze Alert page.

    Args:
        config: Application configuration.
        upload_service: Service that handles upload validation and file preview parsing.
    """
    render_shell_start(
        title="Analyze Alert",
        description="Preview the alert-analysis experience with a sample alert and simulated output.",
        breadcrumb="SOC workspace / analyze",
        status_chips=[("Analysis", "Sample preview")],
    )

    if api_state.is_public_demo():
        st.info("File uploads are disabled in visitor mode. Use the sample alert below.", icon=":material/description:")
        paste_tab = st.tabs(["Paste sample alert"])[0]
        with paste_tab:
            _render_paste_tab()
    else:
        tab_upload, tab_paste = st.tabs(["Upload File", "Paste Alert"])
        with tab_upload:
            _render_upload_tab(config, upload_service)
        with tab_paste:
            _render_paste_tab()

    if st.session_state.get("analysis_ready"):
        st.markdown('<div style="margin-top:1.4rem;"></div>', unsafe_allow_html=True)
        _render_analysis_results()

    render_shell_end()
