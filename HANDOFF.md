# Agentic Travel Concierge — HANDOFF

## Project State
Phase 3A frozen and stable.

This project implements an end-to-end agentic travel concierge with:
- Natural language intake
- Offer suggestions
- Human-in-the-loop approval
- Booking creation
- Multi-day itinerary generation

All data sources are free and require no API keys.

---

## Architecture Overview

### Core Flow
1. User intake (natural language)
2. Trip request created
3. Suggestions generated (stub / MCP)
4. HITL approval gate
5. Booking finalized
6. Itinerary generated (MCP-enriched)

### Key Components
- FastAPI web app (Jinja templates)
- DuckDB persistence
- MCP stdio servers (stateless)
- Ollama (local LLM, optional but enabled)

---

## MCP Servers (Free APIs)

### Geo
- OpenStreetMap Nominatim
- Purpose: city → lat/lon

### Places
- OpenStreetMap Overpass API
- Purpose: activities + hotels

### Weather
- Open-Meteo
- Purpose: daily forecast signals

Each MCP server:
- Runs as a Python module
- Communicates via stdio
- Implements `{ op: list_tools | call }`

---

## Environment Flags

Required for full functionality:

```bash
PYTHONPATH=src
TRAVEL_ENABLE_LLM_INTAKE=1
TRAVEL_AGENT_LANDING=1
TRAVEL_USE_MCP_SEARCH=1
TRAVEL_USE_MCP_PLACES=1
TRAVEL_USE_MCP_WEATHER=1
TRAVEL_ENABLE_ITIN_LLM=1
TRAVEL_OLLAMA_MODEL=llama3.2

Known Issues (Resolved)
❌ “Unknown tool: search_activities_osm”

Cause:

MCP server not launched correctly or wrong module path

Resolution:

Verified tool via list_tools

Confirmed correct module name

Ensured PYTHONPATH includes src

Design Decisions

Internal statuses like DUMMY_CONFIRMED kept for auditability

UI avoids audit/dummy language

MCP failures gracefully fallback to deterministic itinerary

LLM is advisory, never authoritative

No paid APIs by design

Current Limitations (Intentional)

Intake parsing is flexible but minimal

Travellers count deferred (default = 1)

UI is functional, not final

No authentication / accounts

Intended Next Steps
Phase 4

ChatGPT-style landing page

Progressive intake UI

Editable itinerary blocks

Multi-option day plans surfaced cleanly

Phase 5

Replace stub offers with real free datasets (where feasible)

Caching MCP responses

Export itinerary (PDF / calendar)

What To Ask the Owner Before Continuing

Do we add accounts or stay stateless?

Should itinerary editing be manual, AI-driven, or hybrid?

Should MCP calls be cached or live-only?

Target audience: demo, portfolio, or product?