from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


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


def _http_post_json(url: str, data: str, headers: Dict[str, str], timeout_s: int = 45) -> Any:
    body = data.encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def tool_healthcheck(args: Dict[str, Any]) -> Dict[str, Any]:
    return {"status": "ok"}


def _clamp_int(val: int, lo: int, hi: int) -> int:
    if val < lo:
        return lo
    if val > hi:
        return hi
    return val


def _overpass_query(lat: float, lon: float, radius_m: int, limit: int, kind: str) -> str:
    """
    Build an Overpass QL query.
    Public endpoints are rate-limited; keep queries modest.
    """
    radius_m = _clamp_int(int(radius_m), 2000, 30000)
    limit = _clamp_int(int(limit), 1, 60)

    around = f"(around:{radius_m},{lat},{lon})"

    if kind == "activities":
        selectors = [
            f'node{around}["tourism"="attraction"]',
            f'node{around}["tourism"="museum"]',
            f'node{around}["tourism"="viewpoint"]',
            f'node{around}["historic"]',
            f'node{around}["leisure"="park"]',
            f'node{around}["natural"="beach"]',
            f'node{around}["amenity"="marketplace"]',
            f'node{around}["tourism"="zoo"]',
            f'node{around}["tourism"="theme_park"]',
            f'node{around}["amenity"="place_of_worship"]',
        ]
    elif kind == "hotels":
        selectors = [
            f'node{around}["tourism"="hotel"]',
            f'node{around}["tourism"="hostel"]',
            f'node{around}["tourism"="guest_house"]',
            f'node{around}["tourism"="apartment"]',
            f'node{around}["tourism"="resort"]',
        ]
    else:
        raise ValueError("kind must be 'activities' or 'hotels'")

    query = f"""
    [out:json][timeout:25];
    (
      {";".join(selectors)};
    );
    out tags center;
    """
    return query.strip()


def _extract_elements(osm: Dict[str, Any], limit: int) -> List[Dict[str, Any]]:
    elements = osm.get("elements") or []
    out: List[Dict[str, Any]] = []

    for el in elements:
        tags = el.get("tags") or {}
        name = tags.get("name")
        if not name:
            continue

        lat = el.get("lat")
        lon = el.get("lon")
        if lat is None or lon is None:
            center = el.get("center") or {}
            lat = center.get("lat")
            lon = center.get("lon")

        if lat is None or lon is None:
            continue

        out.append(
            {
                "name": str(name),
                "lat": float(lat),
                "lon": float(lon),
                "tags": tags,
            }
        )

        if len(out) >= limit:
            break

    return out


def _search_overpass(lat: float, lon: float, radius_m: int, limit: int, kind: str) -> Dict[str, Any]:
    query = _overpass_query(lat, lon, radius_m=radius_m, limit=limit, kind=kind)

    # Public Overpass endpoint
    url = "https://overpass-api.de/api/interpreter"
    headers = {
        "User-Agent": "agentic-travel-concierge/0.1 (educational demo)",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }

    body = urllib.parse.urlencode({"data": query})
    osm = _http_post_json(url, body, headers=headers, timeout_s=60)
    items = _extract_elements(osm, limit=limit)

    return {
        "lat": float(lat),
        "lon": float(lon),
        "radius_m": int(_clamp_int(int(radius_m), 2000, 30000)),
        "count": len(items),
        "items": items,
    }


def tool_search_activities_osm(args: Dict[str, Any]) -> Dict[str, Any]:
    if "lat" not in args or "lon" not in args:
        raise ValueError("Missing required args: lat, lon")
    lat = float(args.get("lat"))
    lon = float(args.get("lon"))
    radius_m = int(args.get("radius_m") or 12000)
    limit = int(args.get("limit") or 30)
    return _search_overpass(lat, lon, radius_m, limit, kind="activities")


def tool_search_hotels_osm(args: Dict[str, Any]) -> Dict[str, Any]:
    if "lat" not in args or "lon" not in args:
        raise ValueError("Missing required args: lat, lon")
    lat = float(args.get("lat"))
    lon = float(args.get("lon"))
    radius_m = int(args.get("radius_m") or 12000)
    limit = int(args.get("limit") or 30)
    return _search_overpass(lat, lon, radius_m, limit, kind="hotels")


# -------------------------------------------------------------------
# Tool registry
# - Keep canonical names used by workflow.py
# - Add aliases to prevent “Unknown tool” if older code calls old names
# -------------------------------------------------------------------

COMMON_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "lat": {"type": "number"},
        "lon": {"type": "number"},
        "radius_m": {"type": "integer"},
        "limit": {"type": "integer"},
    },
    "required": ["lat", "lon"],
}

TOOLS = {
    "healthcheck": {
        "description": "Returns ok=true and a timestamp.",
        "input_schema": {"type": "object", "properties": {}},
        "fn": tool_healthcheck,
    },

    # canonical tool names (expected by workflow.py)
    "search_activities_osm": {
        "description": "Returns nearby activities/POIs from OpenStreetMap via Overpass API.",
        "input_schema": COMMON_INPUT_SCHEMA,
        "fn": tool_search_activities_osm,
    },
    "search_hotels_osm": {
        "description": "Returns nearby accommodation POIs from OpenStreetMap via Overpass API.",
        "input_schema": COMMON_INPUT_SCHEMA,
        "fn": tool_search_hotels_osm,
    },

    # backward-compatible aliases
    "activities_osm": {
        "description": "Alias for search_activities_osm.",
        "input_schema": COMMON_INPUT_SCHEMA,
        "fn": tool_search_activities_osm,
    },
    "hotels_osm": {
        "description": "Alias for search_hotels_osm.",
        "input_schema": COMMON_INPUT_SCHEMA,
        "fn": tool_search_hotels_osm,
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
                _write({"ok": True, "result": {"ok": True, "tool": "list_tools", "ts_utc": _utc_now(), "data": _handle_list_tools()}})
            elif op == "call":
                tool = str(msg.get("tool") or "")
                args = msg.get("args") or {}
                if not isinstance(args, dict):
                    raise ValueError("args must be an object")
                data = _handle_call(tool, args)
                _write({"ok": True, "result": {"ok": True, "tool": tool, "ts_utc": _utc_now(), "data": data}})
            else:
                raise ValueError("Unknown op. Expected 'list_tools' or 'call'.")
        except Exception as e:
            _write({"ok": False, "error": str(e)})
            time.sleep(0.1)


if __name__ == "__main__":
    main()
