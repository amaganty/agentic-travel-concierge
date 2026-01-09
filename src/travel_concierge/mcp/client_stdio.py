from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class MCPResponse:
    ok: bool
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class MCPStdioClient:
    """
    Minimal stdio client for our Phase 2 MCP stub server.

    - Spawns: python -m travel_concierge.mcp.stub_server
    - Sends one JSON line
    - Reads one JSON line response
    - Exits process (one-shot)

    This is intentionally conservative for stability.
    Later we can add a persistent process, pooling, timeouts, etc.
    """

    def __init__(self, *, python_exe: str | None = None, env: Dict[str, str] | None = None, timeout_s: int = 10) -> None:
        self.python_exe = python_exe or sys.executable
        self.env = env
        self.timeout_s = timeout_s

    def call(self, *, tool: str, args: Dict[str, Any]) -> MCPResponse:
        cmd = [self.python_exe, "-m", "travel_concierge.mcp.stub_server"]

        # One-shot process
        try:
            proc = subprocess.run(
                cmd,
                input=json.dumps({"op": "call", "tool": tool, "args": args}, ensure_ascii=False) + "\n",
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
                env=self.env,
            )
        except subprocess.TimeoutExpired:
            return MCPResponse(ok=False, error=f"MCP call timed out after {self.timeout_s}s")

        if proc.returncode != 0:
            # stderr is most useful here
            err = (proc.stderr or "").strip() or f"Non-zero exit: {proc.returncode}"
            return MCPResponse(ok=False, error=err)

        # Server prints exactly one JSON line for one request in our one-shot model
        out = (proc.stdout or "").strip().splitlines()
        if not out:
            return MCPResponse(ok=False, error="No response from MCP server")

        last = out[-1].strip()
        try:
            payload = json.loads(last)
        except Exception as e:
            return MCPResponse(ok=False, error=f"Failed to parse MCP response JSON: {e}. Raw: {last[:200]}")

        if bool(payload.get("ok")) is True:
            return MCPResponse(ok=True, result=payload.get("result"))
        return MCPResponse(ok=False, error=str(payload.get("error") or "Unknown MCP error"))

    def list_tools(self) -> MCPResponse:
        cmd = [self.python_exe, "-m", "travel_concierge.mcp.stub_server"]
        try:
            proc = subprocess.run(
                cmd,
                input=json.dumps({"op": "list_tools"}, ensure_ascii=False) + "\n",
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
                env=self.env,
            )
        except subprocess.TimeoutExpired:
            return MCPResponse(ok=False, error=f"MCP list_tools timed out after {self.timeout_s}s")

        if proc.returncode != 0:
            err = (proc.stderr or "").strip() or f"Non-zero exit: {proc.returncode}"
            return MCPResponse(ok=False, error=err)

        out = (proc.stdout or "").strip().splitlines()
        if not out:
            return MCPResponse(ok=False, error="No response from MCP server")

        last = out[-1].strip()
        try:
            payload = json.loads(last)
        except Exception as e:
            return MCPResponse(ok=False, error=f"Failed to parse MCP response JSON: {e}. Raw: {last[:200]}")

        if bool(payload.get("ok")) is True:
            return MCPResponse(ok=True, result=payload.get("result"))
        return MCPResponse(ok=False, error=str(payload.get("error") or "Unknown MCP error"))
