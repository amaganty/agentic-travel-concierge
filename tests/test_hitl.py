from __future__ import annotations

import os
from pathlib import Path

import pytest

from travel_concierge.settings import Settings
from travel_concierge.db import DuckDBStore, SCHEMA_DDL
from travel_concierge.core.workflow import (
    approve_pending,
    create_trip,
    finalize_booking,
    generate_itinerary,
    generate_suggestions,
    request_booking_hitl,
)


def _set_test_env(tmp_path: Path) -> None:
    """
    Configure environment variables so Settings.from_env() works in tests
    without needing real API keys.
    """
    project_root = tmp_path
    data_dir = tmp_path / "data"
    outputs_dir = tmp_path / "outputs"

    data_dir.mkdir(parents=True, exist_ok=True)
    outputs_dir.mkdir(parents=True, exist_ok=True)

    # Settings paths / toggles
    os.environ["PROJECT_ROOT"] = str(project_root)
    os.environ["DATA_DIR"] = str(data_dir)
    os.environ["OUTPUTS_DIR"] = str(outputs_dir)
    os.environ["DUCKDB_PATH"] = str(data_dir / "test.duckdb")
    os.environ["REQUIRE_HUMAN_APPROVAL"] = "true"
    os.environ["LOG_LEVEL"] = "INFO"

    # API keys (dummy values; adapters should tolerate missing/unused in stub mode)
    os.environ["AMADEUS_API_KEY"] = "test_key"
    os.environ["AMADEUS_API_SECRET"] = "test_secret"
    os.environ["PLACES_API_KEY"] = "test_places_key"

    # Ollama config (dummy; tests don’t need a running Ollama)
    os.environ["OLLAMA_BASE_URL"] = "http://localhost:11434"
    os.environ["OLLAMA_MODEL"] = "llama3.2"


def _mk_settings(tmp_path: Path) -> Settings:
    _set_test_env(tmp_path)
    return Settings.from_env()


def _mk_store(settings: Settings) -> DuckDBStore:
    store = DuckDBStore(settings.duckdb_path)
    store.exec_many(SCHEMA_DDL)
    return store


def test_finalize_booking_fails_without_pending(tmp_path: Path) -> None:
    settings = _mk_settings(tmp_path)
    store = _mk_store(settings)

    with pytest.raises(RuntimeError, match="pending_run_id"):
        finalize_booking(settings, store)


def test_finalize_booking_fails_without_approval(tmp_path: Path) -> None:
    settings = _mk_settings(tmp_path)
    store = _mk_store(settings)

    req = create_trip(store, "Tokyo", 3, "flights_only")
    sugs = generate_suggestions(settings, store, req.request_id)

    request_booking_hitl(settings, store, req.request_id, sugs[0].suggestion_id)

    with pytest.raises(RuntimeError):
        finalize_booking(settings, store)


def test_generate_itinerary_fails_for_unknown_booking(tmp_path: Path) -> None:
    settings = _mk_settings(tmp_path)
    store = _mk_store(settings)

    with pytest.raises(RuntimeError, match="Unknown booking_id"):
        generate_itinerary(settings, store, "bok_does_not_exist")


def test_happy_path_booking_then_itinerary(tmp_path: Path) -> None:
    settings = _mk_settings(tmp_path)
    store = _mk_store(settings)

    req = create_trip(store, "Tokyo", 2, "flights_only")
    sugs = generate_suggestions(settings, store, req.request_id)

    request_booking_hitl(settings, store, req.request_id, sugs[0].suggestion_id)

    approve_pending(settings, store, reviewer="Tester", comment="OK", decision="APPROVED")

    booking = finalize_booking(settings, store)
    assert booking["ok"] is True
    booking_id = booking["booking_id"]

    itin = generate_itinerary(settings, store, booking_id)
    assert itin["ok"] is True
    assert itin["booking_id"] == booking_id
    assert len(itin["days_plan"]) == 2
