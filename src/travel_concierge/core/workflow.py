from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from travel_concierge.settings import Settings
from travel_concierge.db import DuckDBStore
from travel_concierge.core.models import Mode, TripRequest, Suggestion
from travel_concierge.mcp.stdio_client import MCPStdioClient


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    return str(obj)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, default=_json_default), encoding="utf-8")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _flag_truthy(name: str, default: str = "0") -> bool:
    v = os.getenv(name, default).strip().lower()
    return v in ("1", "true", "yes", "y", "on")


def create_trip(store: DuckDBStore, destination: str, days: int, mode: Mode) -> TripRequest:
    req = TripRequest(
        request_id=_new_id("req"),
        destination_city=destination.strip(),
        days=int(days),
        mode=mode,
        created_ts=_utc_now(),
        status="CREATED",
    )

    store.execute(
        """
        INSERT INTO trip_requests (request_id, destination_city, days, mode, created_ts, status)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [req.request_id, req.destination_city, req.days, req.mode, req.created_ts, req.status],
    )

    return req


def _stub_search_results(req: TripRequest) -> list[dict[str, Any]]:
    base = [
        {
            "kind": "flight" if req.mode == "flights_only" else "package",
            "provider": "stub",
            "currency": "USD",
            "price": 520.0 if req.mode == "flights_only" else 980.0,
            "stops": 0,
            "duration_mins": 510,
            "summary": f"Option A to {req.destination_city}: nonstop, ~8h30m",
            "deep_link": "https://example.com/offer/A",
        },
        {
            "kind": "flight" if req.mode == "flights_only" else "package",
            "provider": "stub",
            "currency": "USD",
            "price": 430.0 if req.mode == "flights_only" else 890.0,
            "stops": 1,
            "duration_mins": 640,
            "summary": f"Option B to {req.destination_city}: 1 stop, ~10h40m",
            "deep_link": "https://example.com/offer/B",
        },
        {
            "kind": "flight" if req.mode == "flights_only" else "package",
            "provider": "stub",
            "currency": "USD",
            "price": 390.0 if req.mode == "flights_only" else 840.0,
            "stops": 2,
            "duration_mins": 780,
            "summary": f"Option C to {req.destination_city}: 2 stops, ~13h",
            "deep_link": "https://example.com/offer/C",
        },
        {
            "kind": "flight" if req.mode == "flights_only" else "package",
            "provider": "stub",
            "currency": "USD",
            "price": 610.0 if req.mode == "flights_only" else 1100.0,
            "stops": 0,
            "duration_mins": 555,
            "summary": f"Option D to {req.destination_city}: nonstop, ~9h15m",
            "deep_link": "https://example.com/offer/D",
        },
        {
            "kind": "flight" if req.mode == "flights_only" else "package",
            "provider": "stub",
            "currency": "USD",
            "price": 455.0 if req.mode == "flights_only" else 920.0,
            "stops": 1,
            "duration_mins": 600,
            "summary": f"Option E to {req.destination_city}: 1 stop, ~10h",
            "deep_link": "https://example.com/offer/E",
        },
    ]
    return base


def _score_stub(it: dict[str, Any]) -> float:
    stops = float(it.get("stops", 0) or 0)
    duration = float(it.get("duration_mins", 0) or 0)
    price = float(it.get("price", 0) or 0)
    return (1.0 / (1.0 + stops)) * (1.0 / (1.0 + duration / 60.0)) * (1.0 / (1.0 + price / 100.0))


def generate_suggestions(settings: Settings, store: DuckDBStore, request_id: str, limit: int = 5) -> list[Suggestion]:
    row = store.fetch_one(
        "SELECT request_id, destination_city, days, mode, created_ts, status FROM trip_requests WHERE request_id = ?",
        [request_id],
    )
    if not row:
        raise ValueError(f"Unknown request_id: {request_id}")

    req = TripRequest(
        request_id=row[0],
        destination_city=row[1],
        days=int(row[2]),
        mode=row[3],
        created_ts=row[4],
        status=row[5],
    )

    raw_items = _stub_search_results(req)
    scored: list[dict[str, Any]] = []
    for it in raw_items:
        scored.append({**it, "score": _score_stub(it)})

    scored.sort(key=lambda x: x["score"], reverse=True)
    top = scored[: max(3, min(limit, 5))]

    now = _utc_now()
    suggestions: list[Suggestion] = []
    for idx, it in enumerate(top, start=1):
        sug = Suggestion(
            suggestion_id=_new_id("sug"),
            request_id=req.request_id,
            kind=it["kind"],
            rank=idx,
            score=float(it["score"]),
            currency=it.get("currency"),
            total_price=float(it["price"]) if it.get("price") is not None else None,
            summary=str(it["summary"]),
            deep_link=it.get("deep_link"),
            provider=str(it["provider"]),
            source_ts=now,
            raw_json=dict(it),
            normalized_json=dict(it),
            created_ts=now,
        )
        suggestions.append(sug)

        store.execute(
            """
            INSERT INTO suggestions (
                suggestion_id, request_id, kind, rank, score, currency, total_price,
                summary, deep_link, provider, source_ts, raw_json, normalized_json, created_ts
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                sug.suggestion_id,
                sug.request_id,
                sug.kind,
                sug.rank,
                sug.score,
                sug.currency,
                sug.total_price,
                sug.summary,
                sug.deep_link,
                sug.provider,
                sug.source_ts,
                json.dumps(sug.raw_json, default=_json_default),
                json.dumps(sug.normalized_json, default=_json_default),
                sug.created_ts,
            ],
        )

    store.execute("UPDATE trip_requests SET status = ? WHERE request_id = ?", ["SUGGESTIONS_READY", request_id])

    _write_json(settings.outputs_dir / "suggestions.json", {"request_id": request_id, "items": [asdict(s) for s in suggestions]})
    _write_json(settings.outputs_dir / "last_run.json", {"ts_utc": now.isoformat(), "request_id": request_id, "phase": "SUGGESTIONS_READY"})

    return suggestions


def request_booking_hitl(settings: Settings, store: DuckDBStore, request_id: str, suggestion_id: str) -> dict[str, Any]:
    if not settings.require_human_approval:
        raise RuntimeError("HITL is disabled by configuration; this project requires HITL enabled.")

    now = _utc_now()
    run_id = _new_id("run")

    store.execute(
        """
        INSERT INTO pipeline_runs (run_id, request_id, started_ts, finished_ts, status, step, error_message)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [run_id, request_id, now, None, "NEEDS_APPROVAL", "HITL", None],
    )
    store.execute("UPDATE trip_requests SET status = ? WHERE request_id = ?", ["BOOKING_REQUESTED", request_id])

    approval_payload = {
        "ok": False,
        "status": "NEEDS_APPROVAL",
        "ts_utc": now.isoformat(),
        "run_id": run_id,
        "request_id": request_id,
        "suggestion_id": suggestion_id,
        "action": "BOOKING_CREATE",
        "policy": "No booking may be created without explicit human approval.",
    }

    (settings.outputs_dir / "pending_run_id.txt").write_text(run_id, encoding="utf-8")
    _write_json(settings.outputs_dir / "approval.json", approval_payload)
    _write_json(settings.outputs_dir / "last_run.json", {"ts_utc": now.isoformat(), "request_id": request_id, "phase": "NEEDS_APPROVAL", "run_id": run_id})

    return approval_payload


def approve_pending(settings: Settings, store: DuckDBStore, reviewer: str, comment: str, decision: str = "APPROVED") -> dict[str, Any]:
    pending_path = settings.outputs_dir / "pending_run_id.txt"
    if not pending_path.exists():
        raise RuntimeError("No pending_run_id.txt found. Nothing to approve.")

    run_id = pending_path.read_text(encoding="utf-8").strip()
    if not run_id:
        raise RuntimeError("pending_run_id.txt is empty. Nothing to approve.")

    row = store.fetch_one("SELECT request_id, status, step FROM pipeline_runs WHERE run_id = ?", [run_id])
    if not row:
        raise RuntimeError(f"Unknown run_id: {run_id}")

    request_id, run_status, step = row[0], row[1], row[2]
    if run_status != "NEEDS_APPROVAL" or step != "HITL":
        raise RuntimeError(f"Run {run_id} is not awaiting HITL approval (status={run_status}, step={step}).")

    now = _utc_now()
    approval_id = _new_id("apr")
    decision_norm = decision.strip().upper()
    if decision_norm not in ("APPROVED", "REJECTED"):
        raise ValueError("decision must be APPROVED or REJECTED")

    approval_json = {
        "run_id": run_id,
        "request_id": request_id,
        "reviewer": reviewer,
        "comment": comment,
        "decision": decision_norm,
        "decided_ts_utc": now.isoformat(),
    }

    store.execute(
        """
        INSERT INTO approvals (approval_id, run_id, reviewer, comment, decision, decided_ts, approval_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [approval_id, run_id, reviewer, comment, decision_norm, now, json.dumps(approval_json, default=_json_default)],
    )

    if decision_norm == "REJECTED":
        store.execute(
            "UPDATE pipeline_runs SET finished_ts = ?, status = ?, error_message = ? WHERE run_id = ?",
            [now, "FAILED", "Booking rejected by reviewer.", run_id],
        )
        store.execute("UPDATE trip_requests SET status = ? WHERE request_id = ?", ["FAILED", request_id])

    _write_json(settings.outputs_dir / "approval_result.json", {"ok": True, **approval_json})
    _write_json(settings.outputs_dir / "last_run.json", {"ts_utc": now.isoformat(), "request_id": request_id, "phase": f"APPROVAL_{decision_norm}", "run_id": run_id})
    return {"ok": True, **approval_json}


def finalize_booking(settings: Settings, store: DuckDBStore) -> dict[str, Any]:
    pending_path = settings.outputs_dir / "pending_run_id.txt"
    if not pending_path.exists():
        raise RuntimeError("No pending_run_id.txt found. Nothing to finalize.")

    run_id = pending_path.read_text(encoding="utf-8").strip()
    if not run_id:
        raise RuntimeError("pending_run_id.txt is empty. Nothing to finalize.")

    run_row = store.fetch_one("SELECT request_id, status, step FROM pipeline_runs WHERE run_id = ?", [run_id])
    if not run_row:
        raise RuntimeError(f"Unknown run_id: {run_id}")

    request_id, run_status, step = run_row[0], run_row[1], run_row[2]
    if run_status != "NEEDS_APPROVAL" or step != "HITL":
        raise RuntimeError(f"Run {run_id} is not in a finalizable state (status={run_status}, step={step}).")

    appr = store.fetch_one(
        "SELECT decision, reviewer, decided_ts FROM approvals WHERE run_id = ? ORDER BY decided_ts DESC LIMIT 1",
        [run_id],
    )
    if not appr:
        raise RuntimeError("No approval found for pending run. You must approve before finalizing.")

    decision = str(appr[0]).upper()
    if decision != "APPROVED":
        raise RuntimeError(f"Pending run is not approved (decision={decision}). Cannot finalize booking.")

    approval_path = settings.outputs_dir / "approval.json"
    if not approval_path.exists():
        raise RuntimeError("Missing outputs/approval.json. Cannot finalize booking.")

    approval_payload = json.loads(approval_path.read_text(encoding="utf-8"))
    if approval_payload.get("run_id") != run_id:
        raise RuntimeError("approval.json run_id does not match pending_run_id.txt. Refusing to finalize.")

    suggestion_id = approval_payload.get("suggestion_id")
    if not suggestion_id:
        raise RuntimeError("approval.json missing suggestion_id. Cannot finalize.")

    existing = store.fetch_one("SELECT booking_id FROM bookings WHERE request_id = ? AND suggestion_id = ?", [request_id, suggestion_id])
    if existing:
        raise RuntimeError("Booking already exists for this request + suggestion. Refusing to create duplicate.")

    now = _utc_now()
    booking_id = _new_id("bok")
    booking_json = {
        "booking_id": booking_id,
        "request_id": request_id,
        "suggestion_id": suggestion_id,
        "status": "CONFIRMED",
        "created_ts_utc": now.isoformat(),
        "note": "Confirmed.",
    }

    store.execute(
        """
        INSERT INTO bookings (booking_id, request_id, suggestion_id, created_ts, status, booking_json)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [booking_id, request_id, suggestion_id, now, "DUMMY_CONFIRMED", json.dumps(booking_json, default=_json_default)],
    )

    store.execute("UPDATE trip_requests SET status = ? WHERE request_id = ?", ["BOOKED", request_id])
    store.execute("UPDATE pipeline_runs SET finished_ts = ?, status = ?, step = ? WHERE run_id = ?", [now, "OK", "BOOK", run_id])

    _write_json(settings.outputs_dir / "booking.json", booking_json)
    _write_json(settings.outputs_dir / "last_run.json", {"ts_utc": now.isoformat(), "request_id": request_id, "phase": "BOOKED", "run_id": run_id, "booking_id": booking_id})

    pending_path.write_text("", encoding="utf-8")

    return {"ok": True, **booking_json}


def list_bookings(store: DuckDBStore) -> dict[str, Any]:
    rows = store.fetch_all(
        """
        SELECT booking_id, request_id, suggestion_id, created_ts, status
        FROM bookings
        ORDER BY created_ts DESC
        """
    )
    items = []
    for r in rows:
        items.append(
            {
                "booking_id": r[0],
                "request_id": r[1],
                "suggestion_id": r[2],
                "created_ts_utc": r[3].isoformat() if hasattr(r[3], "isoformat") else str(r[3]),
                "status": r[4],
            }
        )
    return {"ok": True, "count": len(items), "items": items}


def get_status(store: DuckDBStore) -> dict[str, Any]:
    trip = store.fetch_one(
        """
        SELECT request_id, destination_city, days, mode, created_ts, status
        FROM trip_requests
        ORDER BY created_ts DESC
        LIMIT 1
        """
    )
    run = store.fetch_one(
        """
        SELECT run_id, request_id, started_ts, finished_ts, status, step, error_message
        FROM pipeline_runs
        ORDER BY started_ts DESC
        LIMIT 1
        """
    )
    booking = store.fetch_one(
        """
        SELECT booking_id, request_id, suggestion_id, created_ts, status
        FROM bookings
        ORDER BY created_ts DESC
        LIMIT 1
        """
    )
    itin = store.fetch_one(
        """
        SELECT itinerary_id, booking_id, created_ts
        FROM itineraries
        ORDER BY created_ts DESC
        LIMIT 1
        """
    )

    payload: dict[str, Any] = {"ok": True, "ts_utc": _utc_now().isoformat()}

    payload["latest_trip"] = (
        {
            "request_id": trip[0],
            "destination_city": trip[1],
            "days": int(trip[2]),
            "mode": trip[3],
            "created_ts_utc": trip[4].isoformat() if hasattr(trip[4], "isoformat") else str(trip[4]),
            "status": trip[5],
        }
        if trip
        else None
    )

    payload["latest_run"] = (
        {
            "run_id": run[0],
            "request_id": run[1],
            "started_ts_utc": run[2].isoformat() if hasattr(run[2], "isoformat") else str(run[2]),
            "finished_ts_utc": run[3].isoformat() if (run[3] is not None and hasattr(run[3], "isoformat")) else (str(run[3]) if run[3] is not None else None),
            "status": run[4],
            "step": run[5],
            "error_message": run[6],
        }
        if run
        else None
    )

    payload["latest_booking"] = (
        {
            "booking_id": booking[0],
            "request_id": booking[1],
            "suggestion_id": booking[2],
            "created_ts_utc": booking[3].isoformat() if hasattr(booking[3], "isoformat") else str(booking[3]),
            "status": booking[4],
        }
        if booking
        else None
    )

    payload["latest_itinerary"] = (
        {
            "itinerary_id": itin[0],
            "booking_id": itin[1],
            "created_ts_utc": itin[2].isoformat() if hasattr(itin[2], "isoformat") else str(itin[2]),
        }
        if itin
        else None
    )
    payload["mcp_health"] = get_mcp_health()


    return payload


def _ollama_generate(prompt: str, model: str, timeout_s: int = 60) -> str:
    payload = {"model": model, "prompt": prompt, "stream": False, "options": {"temperature": 0.4}}
    req = urllib.request.Request(
        "http://localhost:11434/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    data = json.loads(raw)
    return str(data.get("response", "")).strip()


def _best_effort_json(text: str) -> dict[str, Any]:
    text = text.strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    s = text.find("{")
    e = text.rfind("}")
    if s == -1 or e == -1 or e <= s:
        raise ValueError("LLM did not return JSON.")
    return json.loads(text[s : e + 1])


def generate_itinerary(settings: Settings, store: DuckDBStore, booking_id: str) -> dict[str, Any]:
    """
    Post-booking only.

    Phase 3A behavior:
    - Use free MCP servers (OSM + Open-Meteo) if enabled
    - Synthesize a richer plan with multiple options per time slot
    - Fallback to a varied, non-repeating plan if MCP/LLM is unavailable
    """
    b = store.fetch_one(
        "SELECT booking_id, request_id, suggestion_id, created_ts, status FROM bookings WHERE booking_id = ?",
        [booking_id],
    )
    if not b:
        raise RuntimeError(f"Unknown booking_id: {booking_id}")

    request_id = b[1]
    trip = store.fetch_one("SELECT destination_city, days, mode FROM trip_requests WHERE request_id = ?", [request_id])
    if not trip:
        raise RuntimeError(f"Missing trip_requests row for request_id: {request_id}")

    destination_city = str(trip[0])
    days = int(trip[1])

    use_mcp = _flag_truthy("TRAVEL_USE_MCP_PLACES", default="1")
    use_weather = _flag_truthy("TRAVEL_USE_MCP_WEATHER", default="1")
    use_llm = _flag_truthy("TRAVEL_ENABLE_ITIN_LLM", default="1")
    model = os.getenv("TRAVEL_OLLAMA_MODEL", "llama3.2").strip() or "llama3.2"

    geo = None
    activities = None
    hotels = None
    forecast = None

    # capture MCP debug info (not shown in UI unless you open raw JSON)
    mcp_debug: dict[str, Any] = {}

    if use_mcp:
        geo_client = MCPStdioClient("travel_concierge.mcp.geo_server")
        r_geo = geo_client.call("geocode_city", {"city": destination_city, "limit": 1})
        mcp_debug["geo_ok"] = r_geo.ok
        mcp_debug["geo_error"] = r_geo.error
        if r_geo.ok and r_geo.result and r_geo.result.get("data", {}).get("items"):
            geo = r_geo.result["data"]["items"][0]

    if geo and use_mcp:
        lat = float(geo["lat"])
        lon = float(geo["lon"])

        places_client = MCPStdioClient("travel_concierge.mcp.places_server")

        r_act = places_client.call("search_activities_osm", {"lat": lat, "lon": lon, "radius_m": 12000, "limit": 36})
        mcp_debug["places_activities_ok"] = r_act.ok
        mcp_debug["places_activities_error"] = r_act.error

        r_hot = places_client.call("search_hotels_osm", {"lat": lat, "lon": lon, "radius_m": 12000, "limit": 18})
        mcp_debug["places_hotels_ok"] = r_hot.ok
        mcp_debug["places_hotels_error"] = r_hot.error

        if r_act.ok and r_act.result:
            activities = r_act.result.get("data")
        if r_hot.ok and r_hot.result:
            hotels = r_hot.result.get("data")

        if use_weather:
            w_client = MCPStdioClient("travel_concierge.mcp.weather_server")
            r_w = w_client.call("forecast_open_meteo", {"lat": lat, "lon": lon, "days": min(days, 10)})
            mcp_debug["weather_ok"] = r_w.ok
            mcp_debug["weather_error"] = r_w.error
            if r_w.ok and r_w.result:
                forecast = r_w.result.get("data")

    def _fallback_day_plans() -> list[dict[str, Any]]:
        """
        Deterministic but varied fallback plan: no repetition per day.
        Your itinerary.html already only shows 'title', so this is cleaner immediately.
        """
        day_themes = [
            ("Arrival + orientation", "Light pace and getting bearings."),
            ("Iconic sights", "Core highlights day."),
            ("Culture & museums", "Indoor-forward culture day."),
            ("Neighborhoods & cafés", "Local streets and flexible time."),
            ("Nature & viewpoints", "Scenic, outdoors-forward day."),
            ("Food & markets", "Taste-driven itinerary day."),
            ("Relaxed/free day", "Buffer day with optional add-ons."),
            ("Hidden gems", "Smaller spots and less touristy areas."),
        ]

        morning_templates = [
            "Start with a calm breakfast spot, then take a short walk in {city}.",
            "Early landmark/photo stop to avoid crowds in {city}.",
            "Neighborhood loop: pick one district and explore on foot in {city}.",
            "Sunrise/sunny-hour viewpoint walk in {city}.",
        ]
        afternoon_templates = [
            "Choose one major museum or historic site in {city}.",
            "Core-sights walking route with breaks in {city}.",
            "Market area + nearby highlights in {city}.",
            "Scenic promenade/riverfront stroll in {city}.",
        ]
        evening_templates = [
            "Dinner in a well-known food area in {city}.",
            "Sunset viewpoint, then a relaxed dinner in {city}.",
            "Food crawl: try 2–3 iconic bites in {city}.",
            "Evening walk through a lively district in {city}.",
        ]

        plans: list[dict[str, Any]] = []
        for d in range(1, days + 1):
            theme_title, theme_why = day_themes[(d - 1) % len(day_themes)]
            m = morning_templates[(d - 1) % len(morning_templates)].format(city=destination_city)
            a = afternoon_templates[(d - 1) % len(afternoon_templates)].format(city=destination_city)
            e = evening_templates[(d - 1) % len(evening_templates)].format(city=destination_city)

            plans.append(
                {
                    "day": d,
                    "morning": [{"title": m, "why": theme_why}],
                    "afternoon": [{"title": a, "why": theme_why}],
                    "evening": [{"title": e, "why": theme_why}],
                }
            )
        return plans

    day_plans: list[dict[str, Any]] = []

    # Build a richer itinerary if we have POIs
    have_pois = bool(activities and isinstance(activities.get("items"), list) and activities.get("items"))
    if have_pois:
        pois = activities["items"][:30]
        lodging = (hotels.get("items") if hotels else []) or []

        if use_llm:
            prompt = {
                "task": "Build a realistic multi-day itinerary using the provided POIs.",
                "constraints": {
                    "must_only_use_provided_pois": True,
                    "days": days,
                    "format": "Return JSON only, schema below",
                    "slots_per_day": ["morning", "afternoon", "evening"],
                    "options_per_slot": 3,
                    "no_questions": True,
                    "no_extra_fields": True,
                },
                "schema": {
                    "days_plan": [
                        {
                            "day": 1,
                            "morning": [{"title": "string", "why": "string"}],
                            "afternoon": [{"title": "string", "why": "string"}],
                            "evening": [{"title": "string", "why": "string"}],
                        }
                    ]
                },
                "inputs": {
                    "destination_city": destination_city,
                    "weather_daily": forecast.get("daily") if forecast else None,
                    "lodging_candidates": [{"name": h.get("name"), "tags": h.get("tags")} for h in lodging[:10]],
                    "poi_candidates": [{"name": p.get("name"), "tags": p.get("tags")} for p in pois],
                },
                "notes": [
                    "Prefer variety across days.",
                    "If weather suggests rain, favor indoor options that day.",
                    "Cluster by similar tags where possible (e.g., beaches together, museums together).",
                ],
            }

            try:
                raw = _ollama_generate(json.dumps(prompt, ensure_ascii=False), model=model, timeout_s=90)
                obj = _best_effort_json(raw)
                dp = obj.get("days_plan")
                if isinstance(dp, list) and dp:
                    day_plans = dp
            except Exception as e:
                mcp_debug["itinerary_llm_error"] = str(e)
                day_plans = []

        if not day_plans:
            # Deterministic: rotate through POIs
            def pick(n: int, offset: int) -> list[dict[str, str]]:
                picks = []
                for i in range(n):
                    p = pois[(offset + i) % len(pois)]
                    title = str(p.get("name"))
                    tag_hint = ""
                    tags = p.get("tags") or {}
                    for k in ("tourism", "historic", "leisure", "natural", "amenity"):
                        if k in tags:
                            tag_hint = f"{k}:{tags.get(k)}"
                            break
                    picks.append({"title": title, "why": f"Popular nearby spot ({tag_hint})" if tag_hint else "Popular nearby spot."})
                return picks

            for d in range(1, days + 1):
                base = (d - 1) * 9  # spread choices further so days differ
                day_plans.append(
                    {
                        "day": d,
                        "morning": pick(3, base),
                        "afternoon": pick(3, base + 3),
                        "evening": pick(3, base + 6),
                    }
                )
    else:
        day_plans = _fallback_day_plans()

    # Source: reflect what actually worked (not "stub" when geo worked)
    source_parts: list[str] = []
    if geo:
        source_parts.append("mcp_geo")
    if have_pois:
        source_parts.append("mcp_places")
    if forecast:
        source_parts.append("mcp_weather")
    source = "+".join(source_parts) if source_parts else "stub"

    now = _utc_now()
    itinerary_id = _new_id("itn")
    itinerary_json = {
        "itinerary_id": itinerary_id,
        "booking_id": booking_id,
        "request_id": request_id,
        "destination_city": destination_city,
        "days": days,
        "created_ts_utc": now.isoformat(),
        "source": source,
        "geo": geo,
        "weather": forecast,
        "days_plan": day_plans,
        "mcp_debug": mcp_debug,
    }

    store.execute(
        """
        INSERT INTO itineraries (itinerary_id, booking_id, created_ts, itinerary_json)
        VALUES (?, ?, ?, ?)
        """,
        [itinerary_id, booking_id, now, json.dumps(itinerary_json, default=_json_default)],
    )

    store.execute("UPDATE trip_requests SET status = ? WHERE request_id = ?", ["ITINERARY_READY", request_id])

    _write_json(settings.outputs_dir / "itinerary.json", itinerary_json)
    _write_json(settings.outputs_dir / "last_run.json", {"ts_utc": now.isoformat(), "request_id": request_id, "phase": "ITINERARY_READY", "booking_id": booking_id, "itinerary_id": itinerary_id})

    return {"ok": True, **itinerary_json}

def get_mcp_health() -> dict[str, Any]:
    checks = {}

    def _check(name: str, module: str, tool: str):
        try:
            client = MCPStdioClient(module)
            r = client.call(tool, {})
            checks[name] = "ok" if r.ok else f"error: {r.error}"
        except Exception as e:
            checks[name] = f"error: {e}"

    _check("geo", "travel_concierge.mcp.geo_server", "healthcheck")
    _check("places", "travel_concierge.mcp.places_server", "healthcheck")
    _check("weather", "travel_concierge.mcp.weather_server", "healthcheck")

    return {
        "ok": all(v == "ok" for v in checks.values()),
        "checks": checks,
        "ts_utc": _utc_now().isoformat(),
    }
