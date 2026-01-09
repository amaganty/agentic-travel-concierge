from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Optional


Mode = Literal["flights_only", "package"]
TripStatus = Literal[
    "CREATED",
    "SUGGESTIONS_READY",
    "BOOKING_REQUESTED",
    "BOOKED",
    "ITINERARY_READY",
    "FAILED",
]
RunStatus = Literal["RUNNING", "NEEDS_APPROVAL", "OK", "FAILED"]
RunStep = Literal["INTAKE", "SEARCH", "RANK", "HITL", "BOOK", "ITINERARY"]
ApprovalDecision = Literal["APPROVED", "REJECTED"]


@dataclass(frozen=True)
class TripRequest:
    request_id: str
    destination_city: str
    days: int
    mode: Mode
    created_ts: datetime
    status: TripStatus


@dataclass(frozen=True)
class Suggestion:
    suggestion_id: str
    request_id: str
    kind: str  # flight | package | hotel
    rank: int
    score: float
    currency: Optional[str]
    total_price: Optional[float]
    summary: str
    deep_link: Optional[str]
    provider: str
    source_ts: datetime
    raw_json: dict[str, Any]
    normalized_json: dict[str, Any]
    created_ts: datetime


@dataclass(frozen=True)
class PipelineRun:
    run_id: str
    request_id: str
    started_ts: datetime
    finished_ts: Optional[datetime]
    status: RunStatus
    step: RunStep
    error_message: Optional[str]


@dataclass(frozen=True)
class Approval:
    approval_id: str
    run_id: str
    reviewer: str
    comment: Optional[str]
    decision: ApprovalDecision
    decided_ts: datetime
    approval_json: dict[str, Any]


@dataclass(frozen=True)
class Booking:
    booking_id: str
    request_id: str
    suggestion_id: str
    created_ts: datetime
    status: str  # DUMMY_CONFIRMED
    booking_json: dict[str, Any]


@dataclass(frozen=True)
class Itinerary:
    itinerary_id: str
    booking_id: str
    created_ts: datetime
    itinerary_json: dict[str, Any]
