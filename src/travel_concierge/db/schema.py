from __future__ import annotations

SCHEMA_DDL: list[str] = [
    # Trip intake (only destination, days, mode)
    """
    CREATE TABLE IF NOT EXISTS trip_requests (
        request_id VARCHAR PRIMARY KEY,
        destination_city VARCHAR NOT NULL,
        days INTEGER NOT NULL,
        mode VARCHAR NOT NULL, -- flights_only | package
        created_ts TIMESTAMP NOT NULL,
        status VARCHAR NOT NULL -- CREATED | SUGGESTIONS_READY | BOOKING_REQUESTED | BOOKED | ITINERARY_READY | FAILED
    );
    """,
    # Suggestions (normalized + raw source payloads)
    """
    CREATE TABLE IF NOT EXISTS suggestions (
        suggestion_id VARCHAR PRIMARY KEY,
        request_id VARCHAR NOT NULL,
        kind VARCHAR NOT NULL, -- flight | package | hotel
        rank INTEGER NOT NULL,
        score DOUBLE NOT NULL,
        currency VARCHAR,
        total_price DOUBLE,
        summary VARCHAR NOT NULL,
        deep_link VARCHAR,
        provider VARCHAR NOT NULL,
        source_ts TIMESTAMP NOT NULL,
        raw_json JSON NOT NULL,
        normalized_json JSON NOT NULL,
        created_ts TIMESTAMP NOT NULL
    );
    """,
    # Pipeline runs: auditable lifecycle across steps
    """
    CREATE TABLE IF NOT EXISTS pipeline_runs (
        run_id VARCHAR PRIMARY KEY,
        request_id VARCHAR NOT NULL,
        started_ts TIMESTAMP NOT NULL,
        finished_ts TIMESTAMP,
        status VARCHAR NOT NULL, -- RUNNING | NEEDS_APPROVAL | OK | FAILED
        step VARCHAR NOT NULL,   -- INTAKE | SEARCH | RANK | HITL | BOOK | ITINERARY
        error_message VARCHAR
    );
    """,
    # HITL approvals: required before any booking creation
    """
    CREATE TABLE IF NOT EXISTS approvals (
        approval_id VARCHAR PRIMARY KEY,
        run_id VARCHAR NOT NULL,
        reviewer VARCHAR NOT NULL,
        comment VARCHAR,
        decision VARCHAR NOT NULL, -- APPROVED | REJECTED
        decided_ts TIMESTAMP NOT NULL,
        approval_json JSON NOT NULL
    );
    """,
    # Dummy bookings (no payments)
    """
    CREATE TABLE IF NOT EXISTS bookings (
        booking_id VARCHAR PRIMARY KEY,
        request_id VARCHAR NOT NULL,
        suggestion_id VARCHAR NOT NULL,
        created_ts TIMESTAMP NOT NULL,
        status VARCHAR NOT NULL, -- DUMMY_CONFIRMED
        booking_json JSON NOT NULL
    );
    """,
    # Itineraries (only after booking)
    """
    CREATE TABLE IF NOT EXISTS itineraries (
        itinerary_id VARCHAR PRIMARY KEY,
        booking_id VARCHAR NOT NULL,
        created_ts TIMESTAMP NOT NULL,
        itinerary_json JSON NOT NULL
    );
    """,
]
