"""Purpose: Verify that dashboard cards and source links land on matching records."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

from api_client import cases as cases_api
from app.components import api_state
from app.data.mock_data import MITRE_TECHNIQUES
from db.models import Alert


def test_every_seeded_alert_technique_is_in_the_mitre_catalog(db_session: Session) -> None:
    seeded = {value for value in db_session.scalars(select(Alert.mitre_technique_id)) if value}

    assert seeded - {item["id"] for item in MITRE_TECHNIQUES} == set()


def test_open_cases_count_matches_the_list_the_card_opens(api_client_transport: httpx.Client) -> None:
    summary = api_client_transport.get("/dashboard/summary").json()

    listed = cases_api.list_cases(active=True, client=api_client_transport)

    assert listed.total == summary["open_cases"]


def test_open_cases_card_selects_the_matching_filter(
    monkeypatch: pytest.MonkeyPatch, api_client_transport: httpx.Client
) -> None:
    monkeypatch.setattr(api_state, "get_client", lambda: api_client_transport)
    at = AppTest.from_file(str(Path(__file__).parent / "_apptest_scripts" / "cases_script.py"))
    at.session_state["cases_filter_status"] = "Open or Investigating"
    at.run(timeout=15)

    assert not at.exception
    expected = api_client_transport.get("/dashboard/summary").json()["open_cases"]
    assert len(at.dataframe[0].value.index) == expected


def _mitre_page() -> None:
    from app.views import mitre_explorer
    from config.settings import AppConfig

    mitre_explorer.render(AppConfig())


def test_unknown_technique_shows_a_warning() -> None:
    at = AppTest.from_function(_mitre_page)
    at.session_state["mitre_technique_selector"] = "T9999"
    at.run(timeout=15)

    assert not at.exception
    assert any("T9999" in element.value for element in at.warning)
