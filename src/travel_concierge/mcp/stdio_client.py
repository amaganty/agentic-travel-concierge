from __future__ import annotations

import json
import os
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
    Minimal stdio MCP client for {op:list_tools}/{op:call}.
    Spawns a Python module as a subprocess, sends one request, reads one response, and exits.

    Hardened vs prior version:
    - uses communicate(timeout=...) rather than terminate() immediately
    - captures stderr reliably
    """

    def __init__(self, module: str) -> None:
        self.module = module

    def _env(self) -> Dict[str, str]:
        env = dict(os.environ)
        pp = env.get("PYTHONPATH", "")
        if "src" not in pp.split(os.pathsep):
            env["PYTHONPATH"] = (("src" + os.pathsep + pp) if pp else "src")
        return env

    def request(self, payload: Dict[str, Any], timeout_s: int = 60) -> MCPResponse:
        cmd = [sys.executable, "-m", self.module]
        try:
            p = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=self._env(),
            )

            input_text = json.dumps(payload) + "\n"
            try:
                out, err = p.communicate(input=input_text, timeout=timeout_s)
            except subprocess.TimeoutExpired:
                p.kill()
                out, err = p.communicate()
                return MCPResponse(ok=False, error=f"MCP timeout after {timeout_s}s. stderr={err.strip()}")

            out = (out or "").strip()
            err = (err or "").strip()

            if not out:
                return MCPResponse(ok=False, error=f"Empty response from MCP server. stderr={err}")

            # We expect one JSON object per line; take the first non-empty line.
            first_line = next((ln for ln in out.splitlines() if ln.strip()), "")
            if not first_line:
                return MCPResponse(ok=False, error=f"No JSON line in MCP output. stderr={err}")

            data = json.loads(first_line)
            if data.get("ok") is True:
                return MCPResponse(ok=True, result=data.get("result"))
            return MCPResponse(ok=False, error=str(data.get("error") or err or "Unknown MCP error"))
        except Exception as e:
            return MCPResponse(ok=False, error=str(e))

    def list_tools(self) -> MCPResponse:
        return self.request({"op": "list_tools"})

    def call(self, tool: str, args: Dict[str, Any]) -> MCPResponse:
        return self.request({"op": "call", "tool": tool, "args": args})
