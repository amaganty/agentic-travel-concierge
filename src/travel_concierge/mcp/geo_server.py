from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write(obj: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _read_line() -> Optional[str]:
    line = sys.stdin.readline()
    if not line:
        return None
    return line.strip()


def _http_get_json(url: str, headers: Dict[str, str], timeout_s: int = 20) -> Any:
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def tool_healthcheck(args: Dict[str, Any]) -> Dict[str, Any]:
    return {"status": "ok"}


def tool_geocode_city(args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Uses Nominatim search API (public) to geocode a city name.
    Note: public usage policy is rate-limited; we keep requests minimal.
    """
    city = str(args.get("city") or "").strip()
    if not city:
        raise ValueError("Missing required arg: city")

    limit = int(args.get("limit") or 1)
    if limit < 1:
        limit = 1
    if limit > 3:
        limit = 3

    # Nominatim Search API docs: https://nominatim.org/release-docs/latest/api/Search/ :contentReference[oaicite:3]{index=3}
    # Usage policy for the public instance: https://operations.osmfoundation.org/policies/nominatim/ :contentReference[oaicite:4]{index=4}
    params = {
        "q": city,
        "format": "jsonv2",
        "limit": str(limit),
        "addressdetails": "0",
    }
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(params)

    headers = {
        # Identify the application per good practice; keep generic.
        "User-Agent": "agentic-travel-concierge/0.1 (educational demo)",
        "Accept": "application/json",
    }

    items = _http_get_json(url, headers=headers, timeout_s=25)
    if not items:
        return {"found": False, "city": city, "items": []}

    out = []
    for it in items:
        try:
            out.append(
                {
                    "display_name": it.get("display_name"),
                    "lat": float(it.get("lat")),
                    "lon": float(it.get("lon")),
                    "type": it.get("type"),
                    "class": it.get("class"),
                }
            )
        except Exception:
            continue

    return {"found": bool(out), "city": city, "items": out}


TOOLS = {
    "healthcheck": {
        "description": "Returns ok=true and a timestamp.",
        "input_schema": {"type": "object", "properties": {}},
        "fn": tool_healthcheck,
    },
    "geocode_city": {
        "description": "Geocode a destination city to lat/lon using OSM Nominatim.",
        "input_schema": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["city"],
        },
        "fn": tool_geocode_city,
    },
}


def _handle_list_tools() -> Dict[str, Any]:
    tools = []
    for name, meta in TOOLS.items():
        tools.append(
            {
                "name": name,
                "description": meta["description"],
                "input_schema": meta["input_schema"],
            }
        )
    return {"tools": tools}


def _handle_call(tool: str, args: Dict[str, Any]) -> Any:
    if tool not in TOOLS:
        raise ValueError(f"Unknown tool: {tool}")
    return TOOLS[tool]["fn"](args)


def main() -> None:
    while True:
        line = _read_line()
        if line is None:
            return
        if not line:
            continue

        try:
            msg = json.loads(line)
            op = msg.get("op")
            if op == "list_tools":
                _write(
                    {
                        "ok": True,
                        "result": {"ok": True, "tool": "list_tools", "ts_utc": _utc_now(), "data": _handle_list_tools()},
                    }
                )
            elif op == "call":
                tool = str(msg.get("tool") or "")
                args = msg.get("args") or {}
                if not isinstance(args, dict):
                    raise ValueError("args must be an object")
                data = _handle_call(tool, args)
                _write(
                    {"ok": True, "result": {"ok": True, "tool": tool, "ts_utc": _utc_now(), "data": data}}
                )
            else:
                raise ValueError("Unknown op. Expected 'list_tools' or 'call'.")
        except Exception as e:
            _write({"ok": False, "error": str(e)})
            # small backoff on errors to be polite to public endpoints
            time.sleep(0.1)


if __name__ == "__main__":
    main()
