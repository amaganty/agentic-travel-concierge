# Agentic Travel Concierge

An end-to-end, agentic travel planning system built with Python, FastAPI, DuckDB, MCP servers, and a local LLM.  
The system demonstrates how modern agent orchestration, free real-world APIs, and human-in-the-loop controls can be combined into a clean, auditable travel workflow.

---

## Overview

Agentic Travel Concierge guides a user through the full lifecycle of trip planning:

**Intake → Suggestions → Approval → Booking → Itinerary**

The project intentionally avoids paid APIs and external SaaS dependencies.  
All integrations rely on **free, public data sources** and **local execution**.

---

## Key Capabilities

- Natural-language trip intake (destination, duration, mode)
- Deterministic + MCP-based travel suggestions
- Human-in-the-loop approval gate before booking
- Post-booking itinerary generation with:
  - OpenStreetMap (places & hotels)
  - Open-Meteo (weather)
  - Local LLM synthesis (Ollama)
- Modular MCP server architecture
- Fully local database (DuckDB)
- Clean, minimal web UI (FastAPI + Jinja)

---

## Architecture

### Core Stack

- **Backend:** Python, FastAPI
- **Database:** DuckDB (local file)
- **Agent Runtime:** MCP (stdio-based servers)
- **LLM:** Local Ollama model (default: `llama3.2`)
- **APIs (Free):**
  - OpenStreetMap (Nominatim + Overpass)
  - Open-Meteo (weather forecasts)

### MCP Servers

| Server | Purpose |
|------|--------|
| `geo_server` | City → latitude/longitude |
| `places_server` | Activities & hotels via OSM |
| `weather_server` | Weather forecasts |
| `stub_server` | Deterministic fallback |

Each MCP server runs as a standalone stdio process and is invoked on demand.

---

## Project Structure

src/travel_concierge/
├── core/
│ ├── workflow.py # Orchestration logic
│ └── models.py # Domain models
├── db/
│ └── duckdb_store.py # DuckDB abstraction
├── mcp/
│ ├── geo_server.py
│ ├── places_server.py
│ ├── weather_server.py
│ ├── stub_server.py
│ └── stdio_client.py
├── web/
│ └── app.py # FastAPI app
templates/
static/
outputs/

markdown
Copy code

---

## Workflow Lifecycle

1. **Trip Intake**
   - User provides destination, duration, and mode
   - Stored in `trip_requests`

2. **Suggestions**
   - Generated via MCP or deterministic fallback
   - Ranked and persisted

3. **Approval (HITL)**
   - Explicit human approval required
   - Blocks booking until approved

4. **Booking**
   - Dummy booking only (no payments)
   - Persisted for traceability

5. **Itinerary**
   - Generated *only after booking*
   - Uses real POIs, hotels, and weather
   - Produces day-by-day plans

---

## Environment Setup

### Requirements

- Python 3.10+
- Ollama running locally
- Internet access (for free public APIs)

### Install

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
Running the App
powershell
Copy code
$env:PYTHONPATH="src"
$env:TRAVEL_ENABLE_LLM_INTAKE="1"
$env:TRAVEL_AGENT_LANDING="1"
$env:TRAVEL_USE_MCP_SEARCH="1"
$env:TRAVEL_USE_MCP_PLACES="1"
$env:TRAVEL_USE_MCP_WEATHER="1"
$env:TRAVEL_ENABLE_ITIN_LLM="1"
$env:TRAVEL_OLLAMA_MODEL="llama3.2"

python -m uvicorn travel_concierge.web.app:app --reload --port 8000
Open:
http://127.0.0.1:8000

