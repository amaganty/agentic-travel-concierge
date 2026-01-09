from __future__ import annotations

"""
Contracts for Agentic Travel Concierge.

This module is intentionally "low impact":
- It introduces types and invariants.
- It MUST NOT change runtime behavior by itself.

Phase 1 goal:
Freeze what the system means by Trip / Suggestion / Booking / Itinerary
so Phase 2 (MCP + LLM) can integrate cleanly.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional, TypedDict


Mode = Literal["flights_only", "package"]


@dataclass(frozen=True)
class Trip:
    request_id: str
    destination_city: str
    days: int
    mode: Mode
    created_ts: datetime
    status: str


@dataclass(frozen=True)
class SuggestionItem:
    suggestion_id: str
    request_id: str
    kind: str               # e.g., "flight" | "package"
    rank: int
    score: float
    currency: Optional[str]
    total_price: Optional[float]
    summary: str
    deep_link: Optional[str]
    provider: str
    source_ts: datetime
    raw_json: Dict[str, Any]
    normalized_json: Dict[str, Any]
    created_ts: datetime


@dataclass(frozen=True)
class PipelineRun:
    run_id: str
    request_id: str
    started_ts: datetime
    finished_ts: Optional[datetime]
    status: str             # e.g., NEEDS_APPROVAL | OK | FAILED
    step: str               # e.g., HITL | BOOK | ...
    error_message: Optional[str]


@dataclass(frozen=True)
class Booking:
    booking_id: str
    request_id: str
    suggestion_id: str
    created_ts: datetime
    status: str
    note: Optional[str] = None


class DayPlan(TypedDict):
    day: int
    morning: str
    afternoon: str
    evening: str
    notes: str


@dataclass(frozen=True)
class Itinerary:
    itinerary_id: str
    booking_id: str
    request_id: str
    destination_city: str
    days: int
    created_ts: datetime
    source: str
    days_plan: List[DayPlan]


# -----------------------------
# Frozen invariants (Phase 1)
# -----------------------------

# 1) Suggest must only depend on the 3 intake fields:
#    destination_city, days, mode
# 2) Booking must remain HITL gated (no silent auto-booking)
# 3) Itinerary generation must be post-booking only
# 4) Storage fetch contract is tuple-based (see ports.py StorePort)
