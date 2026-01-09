from __future__ import annotations

"""
Ports (interfaces) for dependency inversion.

These are *not* used by the working baseline yet; they exist so Phase 2/3
integrations (MCP servers, real APIs, LLM agent) can be added without
rewriting the workflow layer.

Important: The current Store contract in the codebase returns tuple rows.
We reflect that here to prevent accidental "dict row" changes.
"""

from typing import Any, List, Optional, Protocol, Sequence, Tuple


class StorePort(Protocol):
    def execute(self, sql: str, params: Sequence[Any] | None = None) -> None: ...
    def fetch_one(self, sql: str, params: Sequence[Any] | None = None) -> Optional[Tuple[Any, ...]]: ...
    def fetch_all(self, sql: str, params: Sequence[Any] | None = None) -> List[Tuple[Any, ...]]: ...


# Phase 2: MCP tool ports (planned)
class FlightsSearchPort(Protocol):
    def search_flights(self, *, destination_city: str, days: int) -> list[dict[str, Any]]: ...


class PackagesSearchPort(Protocol):
    def search_packages(self, *, destination_city: str, days: int) -> list[dict[str, Any]]: ...


class ActivityPlanningPort(Protocol):
    def plan_days(self, *, destination_city: str, days: int) -> list[dict[str, Any]]: ...


class LLMPort(Protocol):
    def ask_minimal_intake(self, user_text: str) -> dict[str, Any]: ...
    def rank_and_summarize(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]: ...
