# Agentic Travel Concierge — Architecture (Frozen Baseline)

Date frozen: 2026-01-08
Baseline status: WORKING / STABLE

This document freezes the *current* system behavior and contracts.
Phase 2 (MCP + LLM agent) must integrate through the seams defined here,
without breaking the baseline.

---

## 1. Goals and Phased Roadmap

### Phase 1 (Current / Next)
- Freeze architecture and workflow contracts
- Clarify domain boundaries: Trip → Suggest → Book → Itinerary
- Keep deterministic / stub data, but stable
- Preserve tuple-based DB row contract

### Phase 2 (Planned)
- Add MCP servers (incremental)
- Add LLM-based agent that asks ONLY:
  - destination
  - duration
  - flights only vs package
- Avoid over-questioning; keep flow minimal

### Phase 3 (Planned)
- Replace stub search with real APIs (flights/hotels/packages)
- Keep dummy booking fallback
- Activity planning happens AFTER booking only
- Explicitly no price monitoring/alerts

---

## 2. System Overview

### Components
- Web UI (FastAPI + Jinja templates + static JS/CSS)
- Workflow (Python functions in `core/workflow.py`)
- Persistence (DuckDB via `DuckDBStore`)
- Artifacts (JSON files written to `settings.outputs_dir`)

### High-level Diagram

Browser
  → FastAPI routes (web/app.py)
     → Workflow functions (core/workflow.py)
        → DuckDBStore (db/duckdb_store.py)
        → Artifact outputs (outputs/*.json, outputs/pending_run_id.txt)

---

## 3. Domain Boundaries (Frozen)

### 3.1 Trip
- Entry: `POST /trip`
- Workflow: `create_trip(store, destination, days, mode)`
- DB write:
  - `trip_requests` insert
- Output:
  - Returns TripRequest with `request_id`

### 3.2 Suggest
- Entry:
  - `POST /trip` immediately calls suggestions generation
  - `GET /suggestions/{request_id}` also regenerates if needed
- Workflow: `generate_suggestions(settings, store, request_id, limit=5)`
- DB reads:
  - `trip_requests` by request_id
- DB writes:
  - `suggestions` insert N rows
  - `trip_requests.status` → `SUGGESTIONS_READY`
- Artifacts written:
  - `outputs/suggestions.json`
  - `outputs/last_run.json`

### 3.3 Book (Dummy + HITL)
- Entry: `POST /request-booking`
- Workflow: `request_booking_hitl(settings, store, request_id, suggestion_id)`
- DB writes:
  - `pipeline_runs` insert (status NEEDS_APPROVAL, step HITL)
  - `trip_requests.status` → `BOOKING_REQUESTED`
- Artifacts written:
  - `outputs/pending_run_id.txt` (contains run_id)
  - `outputs/approval.json`
  - `outputs/last_run.json`

Approval / Finalize:
- Entry: `POST /approve`
- Workflow:
  - `approve_pending(...)` then `finalize_booking(...)`
- DB reads/writes:
  - approvals insert (decision recorded)
  - bookings insert (dummy booking confirmed)
  - pipeline_runs status → OK (step BOOK)
  - trip_requests.status → BOOKED
- Artifacts written:
  - `outputs/approval_result.json`
  - `outputs/booking.json`
  - `outputs/last_run.json`

### 3.4 Itinerary (Post-booking only)
- Entry: `POST /generate-itinerary`
- Workflow: `generate_itinerary(settings, store, booking_id)`
- Hard rule:
  - booking_id must exist (enforced)
- DB reads:
  - bookings by booking_id
  - trip_requests by request_id
- DB writes:
  - itineraries insert
  - trip_requests.status → ITINERARY_READY
- Artifacts written:
  - `outputs/itinerary.json`
  - `outputs/last_run.json`

---

## 4. Storage Contract (Critical)

DuckDBStore has:
- execute(sql, params)
- fetch_one(sql, params) → Optional[tuple]
- fetch_all(sql, params) → list[tuple]

IMPORTANT:
Workflow relies on tuple semantics (row[0], row[1], etc.).
Do not change fetch_* to return dicts without a coordinated refactor.

---

## 5. State Machine Summary (Trip Status)

Observed statuses used by workflow:
- CREATED
- SUGGESTIONS_READY
- BOOKING_REQUESTED
- BOOKED
- ITINERARY_READY
- FAILED (in some reject paths)

Pipeline run statuses used:
- NEEDS_APPROVAL
- RUNNING (DuckDBStore helper exists, baseline uses NEEDS_APPROVAL directly)
- OK
- FAILED

---

## 6. MCP + LLM Integration Points (Planned Seams)

Phase 2 integration should replace *only* these “internal providers,” not the UI flow:

### 6.1 Suggestion Provider (Replace stub search)
Current:
- `_stub_search_results(req)` + `_score_stub()`

Planned:
- MCP tool calls:
  - flights search
  - hotel/package search
- LLM is allowed to rank/summarize, but must not ask extra questions beyond the required 3 fields.

### 6.2 Itinerary Provider (After booking only)
Current:
- Stub day plans (no Places)

Planned:
- MCP tool calls for activities/places (post-booking)
- LLM synthesizes day plan using tool outputs

### 6.3 HITL Policy
Current:
- `require_human_approval` gate
- pending_run_id + approval artifact

Planned:
- Keep HITL semantics
- Optionally move “approval bundle” into DB as well, but only after baseline remains stable

---

## 7. Non-goals (As of this baseline)
- Price monitoring / alerts
- Auto-booking without explicit approval
- Pre-booking activity planning

---

## 8. Known Contract Risks to Track (Do Not Change Yet)
- Workflow uses direct SQL for writes; DuckDBStore also includes higher-level methods.
  This is acceptable for baseline, but we should pick one approach in Phase 1 cleanup.
- Approvals/bookings/itineraries schemas may vary depending on earlier iterations.
  Any schema unification must be an explicit, step-by-step Phase 1 change.
