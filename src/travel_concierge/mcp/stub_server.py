from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    tool: str
    ts_utc: str
    data: Dict[str, Any]

    def as_json(self) -> str:
        return json.dumps(
            {"ok": self.ok, "tool": self.tool, "ts_utc": self.ts_utc, "data": self.data},
            ensure_ascii=False,
            indent=2,
        )


class StubMCPServer:
    """
    Phase 2 Step 1: MCP skeleton server.

    Purpose:
    - Validate "server starts" + "tools callable" behavior in isolation.
    - NO integration into FastAPI workflow yet.
    - Deterministic dummy outputs.

    This server is deliberately minimal so we do not introduce instability.
    """

    def list_tools(self) -> ToolResult:
        tools = [
            {
                "name": "healthcheck",
                "description": "Returns ok=true and a timestamp.",
                "input_schema": {},
            },
            {
                "name": "search_offers_stub",
                "description": "Returns deterministic stub offers for destination/days/mode.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "destination_city": {"type": "string"},
                        "days": {"type": "integer"},
                        "mode": {"type": "string", "enum": ["flights_only", "package"]},
                        "limit": {"type": "integer"},
                    },
                    "required": ["destination_city", "days", "mode"],
                },
            },
            {
                "name": "plan_activities_stub",
                "description": "Returns deterministic stub day plans (post-booking phase later).",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "destination_city": {"type": "string"},
                        "days": {"type": "integer"},
                    },
                    "required": ["destination_city", "days"],
                },
            },
        ]
        return ToolResult(ok=True, tool="list_tools", ts_utc=_utc_now_iso(), data={"tools": tools})

    def healthcheck(self) -> ToolResult:
        return ToolResult(ok=True, tool="healthcheck", ts_utc=_utc_now_iso(), data={"status": "ok"})

    def search_offers_stub(
        self,
        *,
        destination_city: str,
        days: int,
        mode: str,
        limit: int = 5,
    ) -> ToolResult:
        dest = destination_city.strip()
        days_i = int(days)
        mode_s = mode.strip()

        kind = "flight" if mode_s == "flights_only" else "package"
        base: List[Dict[str, Any]] = [
            {
                "kind": kind,
                "provider": "mcp_stub",
                "currency": "USD",
                "price": 520.0 if mode_s == "flights_only" else 980.0,
                "stops": 0,
                "duration_mins": 510,
                "summary": f"MCP Stub A to {dest}: nonstop, ~8h30m",
                "deep_link": "https://example.com/mcp/A",
            },
            {
                "kind": kind,
                "provider": "mcp_stub",
                "currency": "USD",
                "price": 430.0 if mode_s == "flights_only" else 890.0,
                "stops": 1,
                "duration_mins": 640,
                "summary": f"MCP Stub B to {dest}: 1 stop, ~10h40m",
                "deep_link": "https://example.com/mcp/B",
            },
            {
                "kind": kind,
                "provider": "mcp_stub",
                "currency": "USD",
                "price": 390.0 if mode_s == "flights_only" else 840.0,
                "stops": 2,
                "duration_mins": 780,
                "summary": f"MCP Stub C to {dest}: 2 stops, ~13h",
                "deep_link": "https://example.com/mcp/C",
            },
        ]

        # Deterministic “ranking” (cheapest first) just for stub behavior
        base.sort(key=lambda x: float(x.get("price", 0.0)))
        items = base[: max(1, min(int(limit), 10))]

        return ToolResult(
            ok=True,
            tool="search_offers_stub",
            ts_utc=_utc_now_iso(),
            data={
                "destination_city": dest,
                "days": days_i,
                "mode": mode_s,
                "items": items,
            },
        )

    def plan_activities_stub(self, *, destination_city: str, days: int) -> ToolResult:
        dest = destination_city.strip()
        days_i = int(days)

        plans: List[Dict[str, Any]] = []
        for d in range(1, days_i + 1):
            plans.append(
                {
                    "day": d,
                    "morning": f"Walk a popular area in {dest}.",
                    "afternoon": f"Visit a landmark or museum in {dest}.",
                    "evening": f"Try a signature local food spot in {dest}.",
                    "notes": "MCP stub activities (real Places/LLM comes later).",
                }
            )

        return ToolResult(
            ok=True,
            tool="plan_activities_stub",
            ts_utc=_utc_now_iso(),
            data={"destination_city": dest, "days": days_i, "days_plan": plans},
        )


def _read_json_line(line: str) -> Dict[str, Any]:
    return json.loads(line)


def _write_json_line(obj: Dict[str, Any]) -> None:
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def main() -> None:
    """
    Minimal stdio “tool server” loop.

    Input (one JSON per line):
      { "op": "list_tools" }
      { "op": "call", "tool": "healthcheck", "args": {} }
      { "op": "call", "tool": "search_offers_stub", "args": { ... } }

    Output (one JSON per line):
      { "ok": true, "result": {...} } or { "ok": false, "error": "..." }

    This is NOT a full MCP spec implementation; it's a stable stepping stone.
    In Phase 2 Step 2, we will swap to a proper MCP library/protocol layer.
    """
    server = StubMCPServer()

    while True:
        try:
            line = input().strip()
        except EOFError:
            break

        if not line:
            continue

        try:
            msg = _read_json_line(line)
            op = msg.get("op")

            if op == "list_tools":
                res = server.list_tools()
                _write_json_line({"ok": True, "result": json.loads(res.as_json())})
                continue

            if op == "call":
                tool = str(msg.get("tool", ""))
                args = msg.get("args") or {}
                if tool == "healthcheck":
                    res = server.healthcheck()
                    _write_json_line({"ok": True, "result": json.loads(res.as_json())})
                    continue
                if tool == "search_offers_stub":
                    res = server.search_offers_stub(
                        destination_city=str(args.get("destination_city", "")),
                        days=int(args.get("days", 0)),
                        mode=str(args.get("mode", "")),
                        limit=int(args.get("limit", 5)),
                    )
                    _write_json_line({"ok": True, "result": json.loads(res.as_json())})
                    continue
                if tool == "plan_activities_stub":
                    res = server.plan_activities_stub(
                        destination_city=str(args.get("destination_city", "")),
                        days=int(args.get("days", 0)),
                    )
                    _write_json_line({"ok": True, "result": json.loads(res.as_json())})
                    continue

                _write_json_line({"ok": False, "error": f"Unknown tool: {tool}"})
                continue

            _write_json_line({"ok": False, "error": f"Unknown op: {op}"})

        except Exception as e:
            _write_json_line({"ok": False, "error": str(e)})


if __name__ == "__main__":
    main()
