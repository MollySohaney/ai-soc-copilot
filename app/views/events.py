"""Purpose: Browse telemetry events and open their normalized and raw source records."""

from __future__ import annotations

import streamlit as st

from api_client import events as events_api
from api_client.http import ApiClientError

from ..components import api_state
from ..components.layout import render_data_table, render_html_block
from ..components.source_links import select_table_row
from ..components.theme import render_shell_end, render_shell_start
from config.settings import AppConfig


@st.cache_data(ttl=30)
def _load_events():
    return events_api.list_events(page_size=100, client=api_state.get_client())


def _render_event_detail(event_id: int | None, event_key: str | None) -> None:
    try:
        if event_id is not None:
            event = events_api.get_event(event_id, client=api_state.get_client())
        else:
            result = events_api.list_events(event_id=event_key, page_size=1, client=api_state.get_client())
            event = result.items[0] if result.items else None
            if event is None:
                st.error("The cited event could not be found.")
                return
    except ApiClientError as error:
        api_state.render_error(error)
        return

    if st.button("Back to events", key="event_detail_back"):
        st.session_state.pop("selected_event_id", None)
        st.session_state.pop("selected_event_key", None)
        st.session_state.pop("events_table_selection", None)
        st.rerun()

    st.subheader(event.event_id)
    st.caption(f"Event {event.id} · {event.timestamp:%Y-%m-%d %H:%M:%S %Z} · {event.source}")
    with st.container(border=True):
        st.markdown("#### Normalized event")
        st.json(
            {
                "event_id": event.event_id,
                "category": event.event_category,
                "action": event.event_action,
                "outcome": event.event_outcome,
                "severity": event.severity,
                "source": event.source,
                "provider": event.source_provider,
                "host": event.hostname,
                "user": event.username,
                "source_ip": event.source_ip,
                "destination_ip": event.destination_ip,
                "message": event.message,
                "ingestion_run_id": event.ingestion_run_id,
            }
        )
    with st.expander("Raw source record", expanded=True):
        st.json(event.raw_payload or event.raw_event or {"message": event.message})


def _render_event_list() -> None:
    try:
        result = _load_events()
    except ApiClientError as error:
        api_state.render_error(error)
        return
    if not result.items:
        api_state.render_empty_state("No telemetry events are available.")
        return

    rows = [
        {
            "event_id": event.event_id,
            "time": event.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            "category": event.event_category or "—",
            "action": event.event_action or "—",
            "outcome": event.event_outcome or "—",
            "host": event.hostname or "—",
            "user": event.username or "—",
            "source": event.source,
            "message": event.message or "—",
        }
        for event in result.items
    ]
    render_data_table(
        columns=["Event ID", "Time", "Category", "Action", "Outcome", "Host", "User", "Source", "Message"],
        rows=rows,
        keys=["event_id", "time", "category", "action", "outcome", "host", "user", "source", "message"],
        selection_key="events_table_selection",
        on_row_select=lambda: select_table_row(
            "events_table_selection", [event.id for event in result.items], "event"
        ),
    )
    st.caption(f"Showing {len(result.items)} of {result.total} events. Select a row to inspect normalized fields and raw source evidence.")


def render(config: AppConfig) -> None:
    """Render a searchable-by-citation event source view."""
    _ = config
    render_shell_start(
        title="Events",
        description="Inspect normalized telemetry and open the original source record.",
        breadcrumb="SOC workspace / events",
        status_chips=[("Source records", "API-backed")],
    )

    event_id = st.session_state.get("selected_event_id")
    event_key = st.session_state.get("selected_event_key")
    if event_id is not None or event_key is not None:
        _render_event_detail(event_id, event_key)
    else:
        _render_event_list()

    render_shell_end()
