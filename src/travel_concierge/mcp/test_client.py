from __future__ import annotations

import os
import sys

from travel_concierge.mcp.client_stdio import MCPStdioClient


def main() -> None:
    # Ensure src/ is on path when running from repo root on Windows
    # (If you already use editable install, you can remove this.)
    env = dict(os.environ)
    env.setdefault("PYTHONPATH", "src")

    client = MCPStdioClient(env=env, timeout_s=10)

    print("1) list_tools")
    r1 = client.list_tools()
    print(r1)

    print("\n2) healthcheck")
    r2 = client.call(tool="healthcheck", args={})
    print(r2)

    print("\n3) search_offers_stub")
    r3 = client.call(
        tool="search_offers_stub",
        args={"destination_city": "Tokyo", "days": 5, "mode": "flights_only", "limit": 3},
    )
    print(r3)

    if not (r1.ok and r2.ok and r3.ok):
        sys.exit(1)


if __name__ == "__main__":
    main()
