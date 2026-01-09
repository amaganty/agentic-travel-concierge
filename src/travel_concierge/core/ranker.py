from __future__ import annotations

from typing import Any


def score_suggestion(item: dict[str, Any]) -> float:
    """
    Deterministic scoring for MVP.

    For stub suggestions we just rank by:
    - lower stops is better
    - lower duration_mins is better
    - lower price is better

    Score is a weighted inverse; higher is better.
    """
    stops = float(item.get("stops", 0) or 0)
    duration = float(item.get("duration_mins", 0) or 0)
    price = float(item.get("price", 0) or 0)

    # Avoid division by zero
    return (1.0 / (1.0 + stops)) * (1.0 / (1.0 + duration / 60.0)) * (1.0 / (1.0 + price / 100.0))
