from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone

from travel_concierge.settings import Settings
from travel_concierge.db import DuckDBStore, SCHEMA_DDL
from travel_concierge.core.workflow import (
    approve_pending,
    create_trip,
    finalize_booking,
    generate_itinerary,
    generate_suggestions,
    get_status,
    list_bookings,
    request_booking_hitl,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def main() -> int:
    parser = argparse.ArgumentParser(prog="travel_concierge")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-db", help="Initialize DuckDB schema and write outputs/db_init.json")

    p_trip = sub.add_parser("create-trip", help="Create a TripRequest (destination, days, mode)")
    p_trip.add_argument("--destination", required=True, type=str)
    p_trip.add_argument("--days", required=True, type=int)
    p_trip.add_argument("--mode", required=True, choices=["flights_only", "package"])

    p_sug = sub.add_parser("generate-suggestions", help="Generate 3-5 suggestions (stubbed for now)")
    p_sug.add_argument("--request-id", required=True, type=str)

    p_req = sub.add_parser("request-booking", help="Request a dummy booking (creates HITL approval artifacts)")
    p_req.add_argument("--request-id", required=True, type=str)
    p_req.add_argument("--suggestion-id", required=True, type=str)

    p_apr = sub.add_parser("approve-pending", help="Approve or reject the pending booking request")
    p_apr.add_argument("--reviewer", required=True, type=str)
    p_apr.add_argument("--comment", required=True, type=str)
    p_apr.add_argument("--decision", required=False, default="APPROVED", choices=["APPROVED", "REJECTED"])

    sub.add_parser("finalize-booking", help="Finalize the dummy booking for the pending run (requires APPROVED)")
    sub.add_parser("list-bookings", help="List all bookings from DB")
    sub.add_parser("get-status", help="Show latest trip/run/booking/itinerary state")

    p_itn = sub.add_parser("generate-itinerary", help="Generate itinerary (post-booking only)")
    p_itn.add_argument("--booking-id", required=True, type=str)

    args = parser.parse_args()

    settings = Settings.from_env()
    store = DuckDBStore(settings.duckdb_path)

    # Ensure schema exists
    store.exec_many(SCHEMA_DDL)

    if args.cmd == "init-db":
        artifact = {
            "ok": True,
            "ts_utc": _utc_now_iso(),
            "duckdb_path": str(settings.duckdb_path),
            "tables": ["trip_requests", "suggestions", "pipeline_runs", "approvals", "bookings", "itineraries"],
        }
        (settings.outputs_dir / "db_init.json").write_text(json.dumps(artifact, indent=2), encoding="utf-8")
        print("DB initialized OK")
        return 0

    if args.cmd == "create-trip":
        req = create_trip(store, args.destination, args.days, args.mode)
        print(json.dumps({"ok": True, "request_id": req.request_id, "status": req.status}, indent=2))
        return 0

    if args.cmd == "generate-suggestions":
        items = generate_suggestions(settings, store, args.request_id)
        print(json.dumps({"ok": True, "request_id": args.request_id, "count": len(items)}, indent=2))
        return 0

    if args.cmd == "request-booking":
        approval = request_booking_hitl(settings, store, args.request_id, args.suggestion_id)
        print(json.dumps(approval, indent=2))
        return 0

    if args.cmd == "approve-pending":
        result = approve_pending(settings, store, args.reviewer, args.comment, args.decision)
        print(json.dumps(result, indent=2))
        return 0

    if args.cmd == "finalize-booking":
        result = finalize_booking(settings, store)
        print(json.dumps(result, indent=2))
        return 0

    if args.cmd == "list-bookings":
        result = list_bookings(store)
        print(json.dumps(result, indent=2))
        return 0

    if args.cmd == "get-status":
        result = get_status(store)
        print(json.dumps(result, indent=2))
        return 0

    if args.cmd == "generate-itinerary":
        result = generate_itinerary(settings, store, args.booking_id)
        print(json.dumps(result, indent=2))
        return 0

    raise RuntimeError("unreachable")


if __name__ == "__main__":
    raise SystemExit(main())
