from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    """
    Centralized runtime configuration.

    Rules:
    - Explicit, minimal config
    - Environment variables are the source of truth (optionally via .env)
    - Paths are resolved relative to the project root by default
    """

    project_root: Path
    duckdb_path: Path
    outputs_dir: Path
    data_dir: Path

    require_human_approval: bool
    log_level: str

    # API keys (blank is allowed for now; adapters will fail gracefully later)
    amadeus_api_key: str
    amadeus_api_secret: str
    places_api_key: str

    # Local LLM
    ollama_base_url: str
    ollama_model: str

    @staticmethod
    def from_env() -> "Settings":
        load_dotenv(override=False)

        project_root = Path(os.getenv("PROJECT_ROOT", Path.cwd())).resolve()

        duckdb_path = Path(os.getenv("DUCKDB_PATH", str(project_root / "data" / "travel_concierge.duckdb"))).resolve()
        outputs_dir = Path(os.getenv("OUTPUTS_DIR", str(project_root / "outputs"))).resolve()
        data_dir = Path(os.getenv("DATA_DIR", str(project_root / "data"))).resolve()

        require_human_approval = os.getenv("REQUIRE_HUMAN_APPROVAL", "true").strip().lower() in ("1", "true", "yes", "y")
        log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()

        amadeus_api_key = os.getenv("AMADEUS_API_KEY", "").strip()
        amadeus_api_secret = os.getenv("AMADEUS_API_SECRET", "").strip()
        places_api_key = os.getenv("PLACES_API_KEY", "").strip()

        ollama_base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
        ollama_model = os.getenv("OLLAMA_MODEL", "llama3.2").strip()

        # Ensure dirs exist
        outputs_dir.mkdir(parents=True, exist_ok=True)
        data_dir.mkdir(parents=True, exist_ok=True)
        duckdb_path.parent.mkdir(parents=True, exist_ok=True)

        return Settings(
            project_root=project_root,
            duckdb_path=duckdb_path,
            outputs_dir=outputs_dir,
            data_dir=data_dir,
            require_human_approval=require_human_approval,
            log_level=log_level,
            amadeus_api_key=amadeus_api_key,
            amadeus_api_secret=amadeus_api_secret,
            places_api_key=places_api_key,
            ollama_base_url=ollama_base_url,
            ollama_model=ollama_model,
        )
