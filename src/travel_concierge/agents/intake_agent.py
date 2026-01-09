from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from travel_concierge.agents.prompts import SYSTEM_INTAKE_PROMPT, build_user_prompt


@dataclass(frozen=True)
class IntakeResult:
    complete: bool
    destination_city: Optional[str]
    days: Optional[int]
    mode: Optional[str]  # flights_only | package
    follow_up_question: Optional[str]
    raw_text: str
    raw_json: Dict[str, Any]


# ----------------------------
# Deterministic pre-parse
# ----------------------------

_MODE_PAT = re.compile(r"\b(flights?\s*only|flight\s*only|flights-only|package|packages)\b", re.I)
_DAYS_PAT = re.compile(r"\b(\d{1,3})\s*(day|days|d)\b", re.I)

# Common leading phrases to strip so "I want to go to Bali..." becomes easier to parse.
_LEADING_NOISE = re.compile(
    r"^\s*(i\s*(want|wanna|would\s*like)\s*(to)?\s*(go|travel)\s*(to)?|go\s*to|travel\s*to)\s+",
    re.I,
)

# Remove obvious “extra” topics we never want to drive follow-ups (travellers, budget, etc.)
_IGNORE_TOKENS = re.compile(
    r"\b(travellers?|travelers?|people|persons?|adults?|kids?|children|budget|dates?|airport|airline|hotel|activities?)\b",
    re.I,
)


def _clean_message(msg: str) -> str:
    s = msg.strip()
    s = _LEADING_NOISE.sub("", s)
    # replace punctuation with spaces
    s = re.sub(r"[,\.;:\(\)\[\]\{\}\|]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _normalize_mode_text(s: str) -> Optional[str]:
    if not s:
        return None
    t = s.strip().lower()
    if "flight" in t and "only" in t:
        return "flights_only"
    if t in ("package", "packages"):
        return "package"
    if t in ("flights", "flight"):
        # ambiguous; we treat as flights_only only if explicitly says only elsewhere
        return None
    return None


def _extract_mode(msg: str) -> Optional[str]:
    m = _MODE_PAT.search(msg)
    if not m:
        return None
    return _normalize_mode_text(m.group(1))


def _extract_days(msg: str) -> Optional[int]:
    m = _DAYS_PAT.search(msg)
    if not m:
        # allow "for 5" patterns as fallback (conservative)
        m2 = re.search(r"\bfor\s+(\d{1,3})\b", msg, re.I)
        if not m2:
            return None
        try:
            n = int(m2.group(1))
            return n if n >= 1 else None
        except Exception:
            return None
    try:
        n = int(m.group(1))
        return n if n >= 1 else None
    except Exception:
        return None


def _extract_city(msg: str) -> Optional[str]:
    """
    Conservative city extraction:
    - Remove known patterns (days/mode)
    - What's left (first 1-4 tokens) is treated as destination_city
    """
    s = _clean_message(msg)
    s = _IGNORE_TOKENS.sub(" ", s)
    s = _MODE_PAT.sub(" ", s)
    s = _DAYS_PAT.sub(" ", s)
    s = re.sub(r"\bfor\s+\d{1,3}\b", " ", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()

    if not s:
        return None

    # take up to 4 tokens, to allow "New York City" style inputs
    tokens = s.split()
    city = " ".join(tokens[:4]).strip()

    # avoid returning generic words
    if city.lower() in ("flights", "flight", "only", "package"):
        return None

    return city


def _deterministic_parse(message: str) -> Tuple[Optional[str], Optional[int], Optional[str]]:
    city = _extract_city(message)
    days = _extract_days(message)
    mode = _extract_mode(message)
    return city, days, mode


# ----------------------------
# LLM fallback
# ----------------------------

def _extract_json_object(text: str) -> Dict[str, Any]:
    text = text.strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("LLM did not return a JSON object.")
    return json.loads(text[start : end + 1].strip())


def _normalize_mode(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("flights_only", "flight_only", "flights-only", "flights only", "flight only"):
        return "flights_only"
    if s in ("package", "packages"):
        return "package"
    return None


def _normalize_days(v: Any) -> Optional[int]:
    if v is None:
        return None
    try:
        n = int(str(v).strip())
        return n if n >= 1 else None
    except Exception:
        return None


def _normalize_city(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    return s if s else None


def _validate_schema(obj: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    for k in ("complete", "destination_city", "days", "mode", "follow_up_question"):
        if k not in obj:
            return False, f"Missing key '{k}' in model output."

    if not isinstance(obj["complete"], bool):
        return False, "Key 'complete' must be boolean."

    if obj["follow_up_question"] is not None and not isinstance(obj["follow_up_question"], str):
        return False, "Key 'follow_up_question' must be string or null."

    # If incomplete, must provide a follow-up question (ONE question)
    if obj["complete"] is False:
        q = str(obj.get("follow_up_question") or "").strip()
        if not q:
            return False, "Incomplete result must include a follow_up_question."

        # enforce guardrails: question must only be about destination/days/mode
        banned = re.compile(
            r"\b(budget|date|dates|airport|airline|hotel|activity|activities|preference|visa|passport|traveller|traveler|people|persons?)\b",
            re.I,
        )
        if banned.search(q):
            return False, "Follow-up question violates guardrails (asked about extra fields)."

    return True, None


def ollama_generate(prompt: str, model: str, timeout_s: int = 30) -> str:
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.2},
    }

    req = urllib.request.Request(
        "http://localhost:11434/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8")

    data = json.loads(raw)
    return str(data.get("response", "")).strip()


def run_intake(message: str) -> IntakeResult:
    """
    Primary behavior:
    1) Deterministic parse (fast, reliable) for city/days/mode
    2) If missing anything -> LLM fallback for a single follow-up question or extraction
    """
    # Step 1: deterministic parse
    city, days, mode = _deterministic_parse(message)

    if city and days and mode:
        return IntakeResult(
            complete=True,
            destination_city=city,
            days=int(days),
            mode=mode,
            follow_up_question=None,
            raw_text="deterministic_parse",
            raw_json={"source": "deterministic", "destination_city": city, "days": days, "mode": mode},
        )

    # Step 2: LLM fallback
    model = os.getenv("TRAVEL_OLLAMA_MODEL", "llama3.2").strip() or "llama3.2"
    full_prompt = SYSTEM_INTAKE_PROMPT + "\n\n" + build_user_prompt(message)
    raw_text = ollama_generate(full_prompt, model=model, timeout_s=45)

    try:
        obj = _extract_json_object(raw_text)
    except Exception as e:
        # Fail closed: one minimal question only
        return IntakeResult(
            complete=False,
            destination_city=city,
            days=days,
            mode=mode,
            follow_up_question="Please tell me the destination city, how many days, and whether you want flights only or a package.",
            raw_text=raw_text,
            raw_json={"error": str(e), "source": "llm_parse_failed"},
        )

    ok, err = _validate_schema(obj)
    if not ok:
        return IntakeResult(
            complete=False,
            destination_city=city,
            days=days,
            mode=mode,
            follow_up_question="Please tell me the destination city, how many days, and whether you want flights only or a package.",
            raw_text=raw_text,
            raw_json={"error": err, "model_output": obj, "source": "llm_schema_failed"},
        )

    # Merge deterministic values with LLM output (deterministic wins when present)
    llm_city = _normalize_city(obj.get("destination_city"))
    llm_days = _normalize_days(obj.get("days"))
    llm_mode = _normalize_mode(obj.get("mode"))

    final_city = city or llm_city
    final_days = days or llm_days
    final_mode = mode or llm_mode

    complete = bool(obj.get("complete"))
    if complete and (final_city is None or final_days is None or final_mode is None):
        complete = False

    follow_up = obj.get("follow_up_question")
    if not complete:
        if not follow_up or not str(follow_up).strip():
            # One question, only missing fields
            missing = []
            if not final_city:
                missing.append("destination city")
            if not final_days:
                missing.append("how many days")
            if not final_mode:
                missing.append("flights only or package")
            follow_up = "Please tell me " + ", ".join(missing) + "."

    return IntakeResult(
        complete=complete,
        destination_city=final_city,
        days=int(final_days) if final_days is not None else None,
        mode=final_mode,
        follow_up_question=str(follow_up).strip() if follow_up is not None else None,
        raw_text=raw_text,
        raw_json={"source": "llm_fallback", "model_output": obj, "deterministic": {"city": city, "days": days, "mode": mode}},
    )
