from __future__ import annotations

import os
from pathlib import Path

from travel_concierge.settings import Settings
from travel_concierge.db import DuckDBStore, SCHEMA_DDL
from travel_concierge.core.workflow import create_trip, generate_suggestions


def _set_test_env(tmp_path: Path) -> None:
    project_root = tmp_path
    data_dir = tmp_path / "data"
    outputs_dir = tmp_path / "outputs"

    data_dir.mkdir(parents=True, exist_ok=True)
    outputs_dir.mkdir(parents=True, exist_ok=True)

    os.environ["PROJECT_ROOT"] = str(project_root)
    os.environ["DATA_DIR"] = str(data_dir)
    os.environ["OUTPUTS_DIR"] = str(outputs_dir)
    os.environ["DUCKDB_PATH"] = str(data_dir / "test.duckdb")
    os.environ["REQUIRE_HUMAN_APPROVAL"] = "true"
    os.environ["LOG_LEVEL"] = "INFO"

    os.environ["AMADEUS_API_KEY"] = "test_key"
    os.environ["AMADEUS_API_SECRET"] = "test_secret"
    os.environ["PLACES_API_KEY"] = "test_places_key"

    os.environ["OLLAMA_BASE_URL"] = "http://localhost:11434"
    os.environ["OLLAMA_MODEL"] = "llama3.2"


def test_generate_suggestions_smoke(tmp_path: Path) -> None:
    _set_test_env(tmp_path)
    settings = Settings.from_env()

    store = DuckDBStore(settings.duckdb_path)
    store.exec_many(SCHEMA_DDL)

    req = create_trip(store, "Tokyo", 5, "flights_only")
    sugs = generate_suggestions(settings, store, req.request_id)

    assert 3 <= len(sugs) <= 5

    # Artifact should exist under the test outputs dir
    assert (settings.outputs_dir / "suggestions.json").exists()
