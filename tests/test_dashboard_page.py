"""Purpose: Verify the Dashboard page renders real seeded data via AppTest.

Script-runs `app/views/dashboard.py`'s `render()` through Streamlit's
`AppTest`, with `api_state.get_client` monkeypatched to the seeded
in-memory API (`api_client_transport`), so assertions exercise the same
seam the real page uses (`client=api_state.get_client()`) without a live
server or a browser.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from app.components import api_state

SCRIPT_PATH = str(Path(__file__).parent / "_apptest_scripts" / "dashboard_script.py")


@pytest.fixture()
def dashboard_app(monkeypatch: pytest.MonkeyPatch, api_client_transport: httpx.Client) -> AppTest:
    """Run the dashboard page against the seeded in-memory API."""
    monkeypatch.setattr(api_state, "get_client", lambda: api_client_transport)
    at = AppTest.from_file(SCRIPT_PATH)
    at.run(timeout=15)
    assert not at.exception
    return at


def _metric_card_labels(at: AppTest) -> list[str]:
    return [element.value for element in at.markdown if "soc-kpi-card" in element.value]


def _severity_rows_markup(at: AppTest) -> list[str]:
    return [element.value for element in at.markdown if "soc-status-row" in element.value]


def _recent_alert_rows(at: AppTest) -> list[str]:
    return [element.value for element in at.markdown if "soc-clickable-table-row" in element.value]


def test_metric_cards_match_seeded_totals(dashboard_app: AppTest) -> None:
    """The four KPI cards reflect the known seeded alert/case totals."""
    markup = "\n".join(_metric_card_labels(dashboard_app))

    assert "Total Alerts" in markup and "13" in markup
    assert "Critical Alerts" in markup and "2" in markup
    assert "In Progress Alerts" in markup and "4" in markup
    assert "Open Cases" in markup and "2" in markup


def test_severity_distribution_values_appear(dashboard_app: AppTest) -> None:
    """The severity breakdown list shows the known seeded counts for every severity."""
    rows = _severity_rows_markup(dashboard_app)
    combined = "\n".join(rows)
    assert "Low" in combined and "4" in combined
    assert "Medium" in combined and "4" in combined
    assert "High" in combined and "3" in combined
    assert "Critical" in combined and "2" in combined
    assert len(rows) == 1
    assert combined.count("soc-status-row") == 4
    assert all("soc-status-dot" not in row for row in rows)
    assert all("soc-severity-label" in row for row in rows)


def test_recent_alerts_table_renders_expected_row_count(dashboard_app: AppTest) -> None:
    """The recent alerts table renders exactly the requested limit of rows (6)."""
    rows = _recent_alert_rows(dashboard_app)
    assert len(rows) == 6
    assert any("Scheduled Maintenance Login Burst on db-prod-01" in row for row in rows)
    assert not dashboard_app.dataframe


def test_recent_alert_row_click_opens_that_alert_without_a_checkbox(dashboard_app: AppTest) -> None:
    """Clicking a row opens its source alert directly, with no selectable checkbox table."""
    dashboard_app.button(key="click_target_dashboard_recent_alerts_selection_row_0").click()
    dashboard_app.run(timeout=15)

    assert not dashboard_app.exception
    assert dashboard_app.session_state["selected_page"] == "Investigations"
    assert dashboard_app.session_state["selected_alert"]


def test_metric_card_click_navigates_within_the_current_session(dashboard_app: AppTest) -> None:
    """Clicking the card itself selects its destination without URL navigation."""
    dashboard_app.button(key="click_target_metric_card_critical_alerts_1").click()
    dashboard_app.run(timeout=15)

    assert not dashboard_app.exception
    assert dashboard_app.session_state["selected_page"] == "Investigations"
    assert dashboard_app.session_state["alerts_filter_severity"] == "critical"


def test_dashboard_sections_have_no_extra_click_targets(dashboard_app: AppTest) -> None:
    """Severity and technique text remain informational rather than navigation links."""
    keys = {button.key for button in dashboard_app.button}
    assert not any(key and key.startswith("click_target_dashboard_severity_") for key in keys)
    assert not any(key and key.startswith("click_target_dashboard_mitre_") for key in keys)


def test_public_demo_dashboard_has_no_suggested_tour(dashboard_app: AppTest) -> None:
    """The dashboard starts cleanly without a suggested-tour banner."""
    assert all("Suggested tour" not in element.value for element in dashboard_app.info)
