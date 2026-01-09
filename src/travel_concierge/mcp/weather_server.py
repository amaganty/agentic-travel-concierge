from __future__ import annotations

import json
import sys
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


def _http_get_json(url: str, timeout_s: int = 25) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "agentic-travel-concierge/0.1"}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def tool_healthcheck(args: Dict[str, Any]) -> Dict[str, Any]:
    return {"status": "ok"}


def tool_forecast_open_meteo(args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Open-Meteo forecast API (no key).
    Docs: https://open-meteo.com/en/docs :contentReference[oaicite:7]{index=7}
    """
    lat = float(args.get("lat"))
    lon = float(args.get("lon"))
    days = int(args.get("days") or 7)
    if days < 1:
        days = 1
    if days > 16:
        days = 16

    params = {
        "latitude": str(lat),
        "longitude": str(lon),
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,weathercode",
        "timezone": "auto",
        "forecast_days": str(days),
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    data = _http_get_json(url, timeout_s=25)

    # Keep only what the planner needs
    daily = data.get("daily") or {}
    return {
        "lat": lat,
        "lon": lon,
        "timezone": data.get("timezone"),
        "daily": {
            "time": daily.get("time"),
            "temperature_2m_max": daily.get("temperature_2m_max"),
            "temperature_2m_min": daily.get("temperature_2m_min"),
            "precipitation_sum": daily.get("precipitation_sum"),
            "weathercode": daily.get("weathercode"),
        },
    }


TOOLS = {
    "healthcheck": {
        "description": "Returns ok=true and a timestamp.",
        "input_schema": {"type": "object", "properties": {}},
        "fn": tool_healthcheck,
    },
    "forecast_open_meteo": {
        "description": "Get a multi-day weather forecast from Open-Meteo (no API key).",
        "input_schema": {
            "type": "object",
            "properties": {
                "lat": {"type": "number"},
                "lon": {"type": "number"},
                "days": {"type": "integer"},
            },
            "required": ["lat", "lon"],
        },
        "fn": tool_forecast_open_meteo,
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
                _write({"ok": True, "result": {"ok": True, "tool": tool, "ts_utc": _utc_now(), "data": data}})
            else:
                raise ValueError("Unknown op. Expected 'list_tools' or 'call'.")
        except Exception as e:
            _write({"ok": False, "error": str(e)})


if __name__ == "__main__":
    main()
