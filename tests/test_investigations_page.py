"""Purpose: Verify the Investigations (Alerts) page against real seeded data via AppTest.

Script-runs `app/views/investigations.py`'s `render()` through Streamlit's
`AppTest`, with `api_state.get_client` monkeypatched to the seeded
in-memory API (`api_client_transport`), so assertions exercise the same
seam the real page uses (`client=api_state.get_client()`) without a live
server or a browser.

Known seeded alert (see db/seed.py): the SSH brute-force alert (external_id
ALERT-0001, database id 1 in a fresh seeded session) is CLOSED / Medium
severity and has 7 linked events, making it a good fixed point for the
detail-view, timeline/evidence, and status-mutation assertions below.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from app.components import api_state
from config.settings import load_config

SCRIPT_PATH = str(Path(__file__).parent / "_apptest_scripts" / "investigations_script.py")

BRUTE_FORCE_ALERT_ID = 1


@pytest.fixture()
def list_app(monkeypatch: pytest.MonkeyPatch, api_client_transport: httpx.Client) -> AppTest:
    """Run the Investigations list view against the seeded in-memory API."""
    monkeypatch.setattr(api_state, "get_client", lambda: api_client_transport)
    at = AppTest.from_file(SCRIPT_PATH)
    at.run(timeout=15)
    assert not at.exception
    return at


@pytest.fixture()
def detail_app(monkeypatch: pytest.MonkeyPatch, api_client_transport: httpx.Client) -> AppTest:
    """Run the Investigations detail view for the known brute-force alert."""
    monkeypatch.setattr(api_state, "get_client", lambda: api_client_transport)
    at = AppTest.from_file(SCRIPT_PATH)
    at.session_state["selected_alert"] = BRUTE_FORCE_ALERT_ID
    at.run(timeout=15)
    assert not at.exception
    return at


def _table(at: AppTest):
    if at.dataframe:
        return at.dataframe[0].value
    raise AssertionError("Selectable alerts table not found in rendered page.")


def test_list_view_renders_all_seeded_alerts(list_app: AppTest) -> None:
    """The alerts table and columns render correctly for the full seeded set (13 alerts, page size 20)."""
    table = _table(list_app)
    assert len(table.index) == 13
    assert list(table.columns) == ["ID", "Alert", "Severity", "Status", "Host", "User", "Created"]

    page_info = next(
        element.value for element in list_app.markdown if "alerts</div>" in element.value
    )
    assert "Page 1 of 1" in page_info
    assert "13 alerts" in page_info


def test_detail_view_shows_alert_title_severity_and_status(detail_app: AppTest) -> None:
    """The detail view for the known brute-force alert shows its title, severity, and status."""
    card_markup = next(
        element.value for element in detail_app.markdown if "soc-section-card" in element.value
    )

    assert "Multiple Failed SSH Authentication Attempts" in card_markup
    assert "severity-medium" in card_markup and ">Medium<" in card_markup
    assert "status-resolved" in card_markup and ">Resolved<" in card_markup


def test_timeline_and_evidence_tabs_show_linked_event_count(detail_app: AppTest) -> None:
    """The Timeline and Evidence tabs show the 7 events linked to the brute-force alert."""
    tabs = detail_app.tabs
    tab_labels = [tab.label for tab in tabs]
    assert tab_labels == ["Overview", "Timeline", "Evidence", "MITRE", "Notes"]

    timeline_markup = tabs[tab_labels.index("Timeline")].markdown[0].value
    assert timeline_markup.count("soc-timeline-item") == 7

    evidence_table = tabs[tab_labels.index("Evidence")].dataframe[0].value
    assert len(evidence_table.index) == 7


def test_update_status_mutates_and_rerenders_new_status(detail_app: AppTest) -> None:
    """Clicking Update Status persists the new status and the rerendered page reflects it."""
    status_select = detail_app.selectbox(key=f"status_select_{BRUTE_FORCE_ALERT_ID}")
    assert status_select.value == "Resolved"

    status_select.set_value("Investigating")
    detail_app.button(key=f"update_status_{BRUTE_FORCE_ALERT_ID}").click()
    detail_app.run(timeout=15)

    assert not detail_app.exception
    card_markup = next(
        element.value for element in detail_app.markdown if "soc-section-card" in element.value
    )
    assert "status-investigating" in card_markup and ">Investigating<" in card_markup

    # Status widget itself resets to the new value on rerender, proving the
    # detail view re-fetched the alert rather than just leaving stale state.
    refreshed_select = detail_app.selectbox(key=f"status_select_{BRUTE_FORCE_ALERT_ID}")
    assert refreshed_select.value == "Investigating"


def test_ai_assistance_requires_explicit_action_and_shows_unavailable_state(detail_app: AppTest) -> None:
    """AI does not run on detail load and handles the disabled provider safely."""
    assert detail_app.button(key=f"analyze_with_ai_{BRUTE_FORCE_ALERT_ID}")
    assert any("No AI analysis requested yet" in element.value for element in detail_app.info)

    detail_app.button(key=f"analyze_with_ai_{BRUTE_FORCE_ALERT_ID}").click()
    detail_app.run(timeout=15)

    assert not detail_app.exception
    assert any("unavailable" in element.value.lower() for element in detail_app.warning)


def test_successful_ai_analysis_renders_clickable_evidence_citations(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, detail_app: AppTest
) -> None:
    """A completed analysis renders its citations, and clicking one targets the cited event."""
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv("AI_PROVIDER", "fake")
    # load_config is cached, so drop it here and again afterwards to avoid leaking into other tests.
    load_config.cache_clear()
    request.addfinalizer(load_config.cache_clear)

    detail_app.button(key=f"analyze_with_ai_{BRUTE_FORCE_ALERT_ID}").click()
    detail_app.run(timeout=15)

    assert not detail_app.exception
    citations = [button for button in detail_app.button if button.label.startswith("Open Event · ")]
    assert citations

    cited_event = citations[0].label.removeprefix("Open Event · ")
    citations[0].click()
    detail_app.run(timeout=15)

    assert not detail_app.exception
    assert detail_app.session_state["selected_page"] == "Events"
    assert detail_app.session_state["selected_event_key"] == cited_event
