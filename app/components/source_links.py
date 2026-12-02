"""Purpose: Route selectable records and AI citations to their source views."""

from __future__ import annotations

from collections.abc import Sequence
from html import escape
from typing import Any

import streamlit as st


def navigate_to_source(source_type: str, source_id: Any) -> None:
    """Set navigation state for a SOC record or a dashboard filter."""
    if source_type == "alert_filter":
        st.session_state.pop("selected_alert", None)
        st.session_state.pop("alerts_page_filters", None)
        st.session_state.pop("alerts_filter_dates", None)
        st.session_state["alerts_filter_hostname"] = ""
        st.session_state["alerts_filter_username"] = ""
        st.session_state["alerts_filter_tactic"] = ""
        st.session_state["alerts_filter_technique"] = ""
        st.session_state["alerts_filter_severity"] = (
            source_id if source_id in {"critical", "high", "medium", "low"} else "All"
        )
        st.session_state["alerts_filter_status"] = "Investigating" if source_id == "in_progress" else "All"
        st.session_state["selected_page"] = "Investigations"
    elif source_type == "case_filter" and source_id == "open":
        st.session_state.pop("selected_case", None)
        st.session_state.pop("cases_page_filters", None)
        st.session_state["cases_filter_priority"] = "All"
        st.session_state["cases_filter_assignee"] = ""
        st.session_state["cases_filter_status"] = "Open or Investigating"
        st.session_state["selected_page"] = "Cases"
    elif source_type == "alert_date":
        st.session_state.pop("selected_alert", None)
        st.session_state.pop("alerts_page_filters", None)
        st.session_state["alerts_filter_severity"] = "All"
        st.session_state["alerts_filter_status"] = "All"
        st.session_state["alerts_filter_hostname"] = ""
        st.session_state["alerts_filter_username"] = ""
        st.session_state["alerts_filter_tactic"] = ""
        st.session_state["alerts_filter_technique"] = ""
        st.session_state["alerts_filter_dates"] = source_id
        st.session_state["selected_page"] = "Investigations"
    elif source_type == "alert":
        st.session_state.pop("selected_case", None)
        st.session_state["selected_alert"] = int(source_id)
        st.session_state["selected_page"] = "Investigations"
    elif source_type == "case":
        st.session_state.pop("selected_alert", None)
        st.session_state["selected_case"] = int(source_id)
        st.session_state["selected_page"] = "Cases"
    elif source_type in {"event", "event_key"}:
        if source_type == "event" and isinstance(source_id, int):
            st.session_state["selected_event_id"] = source_id
            st.session_state.pop("selected_event_key", None)
        else:
            st.session_state["selected_event_key"] = str(source_id)
            st.session_state.pop("selected_event_id", None)
        st.session_state["selected_page"] = "Events"
    elif source_type == "mitre":
        if st.session_state.get("selected_page") != "MITRE ATT&CK":
            # Arriving from another page: an old search or tactic filter must not hide the target.
            st.session_state["mitre_search"] = ""
            st.session_state["mitre_selected_tactic"] = "All"
        st.session_state["mitre_technique_selector"] = str(source_id)
        st.session_state["selected_page"] = "MITRE ATT&CK"
    elif source_type == "report":
        st.session_state["selected_report"] = str(source_id)
        st.session_state["selected_page"] = "Reports"
    elif source_type == "threat_intel":
        st.session_state["selected_threat_indicator"] = str(source_id)
        st.session_state["selected_page"] = "Threat Intelligence"


def select_table_row(
    table_key: str,
    source_ids: Sequence[Any],
    source_type: str,
) -> None:
    """Handle one selected table row and route to the record it represents."""
    state = st.session_state.get(table_key)
    if state is None:
        return
    selected_rows = state.get("selection", {}).get("rows", [])
    if not selected_rows:
        return
    index = selected_rows[0]
    if 0 <= index < len(source_ids):
        navigate_to_source(source_type, source_ids[index])


def render_evidence_links(
    refs: Sequence[str] | None,
    *,
    key_prefix: str,
    alert_id: int | None = None,
    case_id: int | None = None,
) -> None:
    """Render source citations as directly clickable text controls."""
    if not refs:
        return
    links: list[tuple[str, str, Any]] = []
    for ref in refs:
        source_type: str | None = None
        source_id: Any = None
        label = ref
        if ref.startswith("event-"):
            source_type, source_id = "event_key", ref.removeprefix("event-")
            label = f"Event · {source_id}"
        elif ref.startswith("alert-"):
            source_type, source_id = "alert", ref.removeprefix("alert-")
            label = f"Alert · {source_id}"
        elif ref.startswith("case-"):
            source_type, source_id = "case", ref.removeprefix("case-")
            label = f"Case · {source_id}"
        elif ref.startswith("mitre-"):
            source_type, source_id = "alert", alert_id or ref.removeprefix("mitre-")
            label = f"MITRE source · {ref.removeprefix('mitre-')}"
        elif ref.startswith("rule-snapshot-"):
            source_type, source_id = "alert", alert_id or ref.removeprefix("rule-snapshot-")
            label = f"Rule source · {ref.removeprefix('rule-snapshot-')}"
        elif ref.startswith("note-") and case_id is not None:
            source_type, source_id = "case", case_id
            label = f"Case note · {ref.removeprefix('note-')}"

        if source_type is None:
            continue
        links.append((label, source_type, source_id))

    if links:
        from .layout import render_clickable_block

        with st.container(horizontal=True):
            for index, (label, source_type, source_id) in enumerate(links):
                render_clickable_block(
                    f'<span class="soc-evidence-citation">{escape(label)}</span>',
                    label=f"Open {label}",
                    key=f"{key_prefix}_evidence_{index}",
                    on_click=navigate_to_source,
                    args=(source_type, source_id),
                )
