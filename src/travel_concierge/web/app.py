from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from travel_concierge.settings import Settings
from travel_concierge.db import DuckDBStore
from travel_concierge.core.workflow import (
    approve_pending,
    create_trip,
    finalize_booking,
    generate_itinerary,
    generate_suggestions,
    request_booking_hitl,
)
from travel_concierge.agents.intake_agent import run_intake

# ----------------------------
# App + templates + static
# ----------------------------

app = FastAPI(title="Agentic Travel Concierge", version="0.1.0")

# Resolve project root from this file location: src/travel_concierge/web/app.py -> project root is ../../..
PROJECT_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES_DIR = PROJECT_ROOT / "templates"
STATIC_DIR = PROJECT_ROOT / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Mount /static if folder exists
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _get_settings_and_store() -> tuple[Settings, DuckDBStore]:
    """
    Single source of truth for runtime config + DB store.
    Uses Settings.from_env() so web/cli/mcp stay aligned.
    """
    settings = Settings.from_env()
    store = DuckDBStore(settings.duckdb_path)
    return settings, store


def _flag_truthy(name: str, default: str = "0") -> bool:
    v = os.getenv(name, default).strip().lower()
    return v in ("1", "true", "yes", "y", "on")


# ----------------------------
# Routes
# ----------------------------

@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    """
    Landing behavior:
    - If TRAVEL_AGENT_LANDING=1 and TRAVEL_ENABLE_LLM_INTAKE=1, redirect to /agent-intake
    - Otherwise keep the classic intake form as the default
    """
    if _flag_truthy("TRAVEL_AGENT_LANDING", default="0") and _flag_truthy("TRAVEL_ENABLE_LLM_INTAKE", default="0"):
        return RedirectResponse(url="/agent-intake", status_code=303)

    return templates.TemplateResponse("intake.html", {"request": request})


@app.get("/agent-intake", response_class=HTMLResponse)
def agent_intake_page(request: Request) -> HTMLResponse:
    """
    Feature-flagged LLM intake page (local Ollama).
    """
    if not _flag_truthy("TRAVEL_ENABLE_LLM_INTAKE", default="0"):
        return RedirectResponse(url="/", status_code=303)

    return templates.TemplateResponse(
        "agent_intake.html",
        {"request": request, "follow_up_question": None, "message": "", "error": None, "debug": False, "debug_json": None},
    )


@app.post("/agent-intake", response_class=HTMLResponse)
def agent_intake_submit(request: Request, message: str = Form(...)) -> HTMLResponse:
    if not _flag_truthy("TRAVEL_ENABLE_LLM_INTAKE", default="0"):
        return RedirectResponse(url="/", status_code=303)

    settings, store = _get_settings_and_store()

    try:
        res = run_intake(message)
    except Exception as e:
        return templates.TemplateResponse(
            "agent_intake.html",
            {"request": request, "follow_up_question": None, "message": message, "error": str(e), "debug": False, "debug_json": None},
        )

    if not res.complete:
        return templates.TemplateResponse(
            "agent_intake.html",
            {
                "request": request,
                "follow_up_question": res.follow_up_question,
                "message": message,
                "error": None,
                "debug": False,
                "debug_json": None,
            },
        )

    # Route into the normal pipeline (existing stable flow)
    trip = create_trip(store, res.destination_city or "", int(res.days or 1), (res.mode or "flights_only"))
    generate_suggestions(settings, store, trip.request_id)
    return RedirectResponse(url=f"/suggestions/{trip.request_id}", status_code=303)


@app.post("/trip", response_class=HTMLResponse)
def create_trip_route(
    request: Request,
    destination_city: str = Form(...),
    days: int = Form(...),
    mode: str = Form(...),  # flights_only | package
) -> RedirectResponse:
    settings, store = _get_settings_and_store()
    trip = create_trip(store, destination_city.strip(), int(days), mode.strip())
    generate_suggestions(settings, store, trip.request_id)
    return RedirectResponse(url=f"/suggestions/{trip.request_id}", status_code=303)


@app.get("/suggestions/{request_id}", response_class=HTMLResponse)
def suggestions_page(request: Request, request_id: str) -> HTMLResponse:
    settings, store = _get_settings_and_store()
    suggestions = generate_suggestions(settings, store, request_id)
    return templates.TemplateResponse(
        "suggestions.html",
        {
            "request": request,
            "request_id": request_id,
            "items": [s.__dict__ for s in suggestions],
        },
    )


@app.post("/request-booking", response_class=HTMLResponse)
def request_booking_route(
    request: Request,
    request_id: str = Form(...),
    suggestion_id: str = Form(...),
) -> RedirectResponse:
    settings, store = _get_settings_and_store()
    result = request_booking_hitl(settings, store, request_id, suggestion_id)

    if result.get("status") == "NEEDS_APPROVAL":
        run_id = result["run_id"]
        return RedirectResponse(url=f"/approval/{run_id}", status_code=303)

    return RedirectResponse(url="/status", status_code=303)


@app.get("/approval/{run_id}", response_class=HTMLResponse)
def approval_page(request: Request, run_id: str) -> HTMLResponse:
    settings, store = _get_settings_and_store()
    approval_path = settings.outputs_dir / "approval.json"
    payload: Dict[str, Any] = {}
    if approval_path.exists():
        payload = __import__("json").loads(approval_path.read_text(encoding="utf-8"))
    payload.setdefault("run_id", run_id)
    return templates.TemplateResponse(
        "approval.html",
        {
            "request": request,
            "approval": payload,
        },
    )


@app.post("/approve", response_class=HTMLResponse)
def approve_route(
    request: Request,
    reviewer: str = Form(...),
    comment: str = Form(""),
    decision: str = Form(...),  # APPROVED | REJECTED
) -> RedirectResponse:
    settings, store = _get_settings_and_store()
    approve_pending(settings, store, reviewer=reviewer.strip(), comment=comment.strip(), decision=decision.strip())
    booking = finalize_booking(settings, store)
    booking_id = booking["booking_id"]
    return RedirectResponse(url=f"/booking/{booking_id}", status_code=303)


@app.get("/booking/{booking_id}", response_class=HTMLResponse)
def booking_page(request: Request, booking_id: str) -> HTMLResponse:
    settings, store = _get_settings_and_store()

    booking_path = settings.outputs_dir / "booking.json"
    payload: Dict[str, Any] = {"booking_id": booking_id}
    if booking_path.exists():
        payload = __import__("json").loads(booking_path.read_text(encoding="utf-8"))

    return templates.TemplateResponse(
        "booking.html",
        {"request": request, "booking": payload},
    )


@app.post("/generate-itinerary", response_class=HTMLResponse)
def generate_itinerary_route(
    request: Request,
    booking_id: str = Form(...),
) -> RedirectResponse:
    settings, store = _get_settings_and_store()
    itin = generate_itinerary(settings, store, booking_id.strip())
    itinerary_id = itin["itinerary_id"]
    return RedirectResponse(url=f"/itinerary/{itinerary_id}", status_code=303)


@app.get("/itinerary/{itinerary_id}", response_class=HTMLResponse)
def itinerary_page(request: Request, itinerary_id: str) -> HTMLResponse:
    settings, store = _get_settings_and_store()

    itin_path = settings.outputs_dir / "itinerary.json"
    payload: Dict[str, Any] = {"itinerary_id": itinerary_id}
    if itin_path.exists():
        payload = __import__("json").loads(itin_path.read_text(encoding="utf-8"))

    return templates.TemplateResponse(
        "itinerary.html",
        {"request": request, "itinerary": payload},
    )


@app.get("/status", response_class=HTMLResponse)
def status_page(request: Request) -> HTMLResponse:
    settings, store = _get_settings_and_store()
    status = store.get_status()
    return templates.TemplateResponse("ask.html", {"request": request, "status": status})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("travel_concierge.web.app:app", host="127.0.0.1", port=8000, reload=True)
