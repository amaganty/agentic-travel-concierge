from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import duckdb


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _json_dumps(obj: Any) -> str:
    def default(o: Any) -> Any:
        if isinstance(o, datetime):
            return o.astimezone(timezone.utc).isoformat()
        if is_dataclass(o):
            return asdict(o)
        return str(o)

    return json.dumps(obj, ensure_ascii=False, default=default)


def _json_loads(s: Optional[str]) -> Any:
    if not s:
        return None
    try:
        return json.loads(s)
    except Exception:
        return s


class DuckDBStore:
    """
    DuckDB persistence layer.

    IMPORTANT: fetch_one()/fetch_all() intentionally return DuckDB-native rows
    (tuples) to match workflow.py expectations like row[0], row[1], etc.

    This store is aligned to the project DDL:
    - approvals: (approval_id, run_id, reviewer, comment, decision, decided_ts, approval_json)
    - bookings:  (booking_id, request_id, suggestion_id, created_ts, status, booking_json)
    - itineraries:(itinerary_id, booking_id, created_ts, itinerary_json)
    """

    def __init__(self, path: Union[str, Path]) -> None:
        # DuckDB connect() expects a string path (esp. on Windows)
        self.path = str(path)

    def _conn(self) -> duckdb.DuckDBPyConnection:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        return duckdb.connect(self.path)

    # -----------------------------
    # Generic helpers (workflow expects these)
    # -----------------------------

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> None:
        """
        Execute a single statement. Used by workflow layer.
        """
        with self._conn() as con:
            if params is None:
                con.execute(sql)
            else:
                con.execute(sql, list(params))

    def fetch_one(self, sql: str, params: Sequence[Any] | None = None) -> Optional[Tuple[Any, ...]]:
        """
        Return a single row as a tuple (or None).
        This MUST be tuple-like to support workflow.py row[0] usage.
        """
        with self._conn() as con:
            if params is None:
                row = con.execute(sql).fetchone()
            else:
                row = con.execute(sql, list(params)).fetchone()
        return row  # tuple or None

    def fetch_all(self, sql: str, params: Sequence[Any] | None = None) -> List[Tuple[Any, ...]]:
        """
        Return rows as list[tuple].
        """
        with self._conn() as con:
            if params is None:
                rows = con.execute(sql).fetchall()
            else:
                rows = con.execute(sql, list(params)).fetchall()
        return rows

    # -----------------------------
    # Schema / bootstrap
    # -----------------------------

    def init_db(self, schema_ddl: str) -> List[str]:
        with self._conn() as con:
            con.execute(schema_ddl)
            rows = con.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='main' ORDER BY table_name"
            ).fetchall()
        return [r[0] for r in rows]

    # -----------------------------
    # Trip Requests
    # -----------------------------

    def insert_trip_request(
        self,
        request_id: str,
        destination_city: str,
        days: int,
        mode: str,
        created_ts: Optional[datetime] = None,
        status: str = "CREATED",
    ) -> None:
        now = created_ts or _utc_now()
        with self._conn() as con:
            con.execute(
                """
                INSERT INTO trip_requests (request_id, destination_city, days, mode, created_ts, status)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [request_id, destination_city, int(days), mode, now, status],
            )

    def update_trip_status(self, request_id: str, status: str) -> None:
        with self._conn() as con:
            con.execute("UPDATE trip_requests SET status=? WHERE request_id=?", [status, request_id])

    def get_trip(self, request_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as con:
            row = con.execute(
                """
                SELECT request_id, destination_city, days, mode, created_ts, status
                FROM trip_requests
                WHERE request_id=?
                """,
                [request_id],
            ).fetchone()
        if not row:
            return None
        return {
            "request_id": row[0],
            "destination_city": row[1],
            "days": int(row[2]),
            "mode": row[3],
            "created_ts_utc": row[4].astimezone(timezone.utc).isoformat() if isinstance(row[4], datetime) else str(row[4]),
            "status": row[5],
        }

    def get_latest_trip(self) -> Optional[Dict[str, Any]]:
        with self._conn() as con:
            row = con.execute(
                """
                SELECT request_id, destination_city, days, mode, created_ts, status
                FROM trip_requests
                ORDER BY created_ts DESC
                LIMIT 1
                """
            ).fetchone()
        if not row:
            return None
        return {
            "request_id": row[0],
            "destination_city": row[1],
            "days": int(row[2]),
            "mode": row[3],
            "created_ts_utc": row[4].astimezone(timezone.utc).isoformat() if isinstance(row[4], datetime) else str(row[4]),
            "status": row[5],
        }

    # -----------------------------
    # Suggestions
    # -----------------------------

    def insert_suggestions(self, items: Sequence[Dict[str, Any]]) -> None:
        """
        Insert suggestion rows aligned to DDL:
        (suggestion_id, request_id, kind, rank, score, currency, total_price, summary,
         deep_link, provider, source_ts, raw_json, normalized_json, created_ts)
        """
        if not items:
            return
        with self._conn() as con:
            for s in items:
                con.execute(
                    """
                    INSERT INTO suggestions (
                        suggestion_id, request_id, kind, rank, score,
                        currency, total_price, summary, deep_link, provider,
                        source_ts, raw_json, normalized_json, created_ts
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        s["suggestion_id"],
                        s["request_id"],
                        s.get("kind"),
                        int(s.get("rank", 0)),
                        float(s.get("score", 0.0)),
                        s.get("currency"),
                        float(s.get("total_price", 0.0)) if s.get("total_price") is not None else None,
                        s.get("summary"),
                        s.get("deep_link"),
                        s.get("provider"),
                        s.get("source_ts") or _utc_now(),
                        _json_dumps(s.get("raw_json")),
                        _json_dumps(s.get("normalized_json")),
                        s.get("created_ts") or _utc_now(),
                    ],
                )

    def list_suggestions(self, request_id: str) -> List[Dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute(
                """
                SELECT
                    suggestion_id, request_id, kind, rank, score,
                    currency, total_price, summary, deep_link, provider,
                    source_ts, raw_json, normalized_json, created_ts
                FROM suggestions
                WHERE request_id=?
                ORDER BY rank ASC
                """,
                [request_id],
            ).fetchall()

        out: List[Dict[str, Any]] = []
        for r in rows:
            out.append(
                {
                    "suggestion_id": r[0],
                    "request_id": r[1],
                    "kind": r[2],
                    "rank": int(r[3]),
                    "score": float(r[4]),
                    "currency": r[5],
                    "total_price": float(r[6]) if r[6] is not None else None,
                    "summary": r[7],
                    "deep_link": r[8],
                    "provider": r[9],
                    "source_ts": r[10].astimezone(timezone.utc).isoformat() if isinstance(r[10], datetime) else str(r[10]),
                    "raw_json": _json_loads(r[11]),
                    "normalized_json": _json_loads(r[12]),
                    "created_ts": r[13].astimezone(timezone.utc).isoformat() if isinstance(r[13], datetime) else str(r[13]),
                }
            )
        return out

    # -----------------------------
    # Pipeline runs
    # -----------------------------

    def create_pipeline_run(self, run_id: str, request_id: str, step: str, status: str = "RUNNING") -> None:
        now = _utc_now()
        with self._conn() as con:
            con.execute(
                """
                INSERT INTO pipeline_runs (run_id, request_id, started_ts, finished_ts, status, step, error_message)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [run_id, request_id, now, None, status, step, None],
            )

    def finish_pipeline_run(self, run_id: str, status: str, step: str, error_message: Optional[str] = None) -> None:
        now = _utc_now()
        with self._conn() as con:
            con.execute(
                """
                UPDATE pipeline_runs
                SET finished_ts=?, status=?, step=?, error_message=?
                WHERE run_id=?
                """,
                [now, status, step, error_message, run_id],
            )

    def get_latest_run(self) -> Optional[Dict[str, Any]]:
        with self._conn() as con:
            row = con.execute(
                """
                SELECT run_id, request_id, started_ts, finished_ts, status, step, error_message
                FROM pipeline_runs
                ORDER BY started_ts DESC
                LIMIT 1
                """
            ).fetchone()
        if not row:
            return None
        return {
            "run_id": row[0],
            "request_id": row[1],
            "started_ts_utc": row[2].astimezone(timezone.utc).isoformat() if isinstance(row[2], datetime) else str(row[2]),
            "finished_ts_utc": (
                row[3].astimezone(timezone.utc).isoformat()
                if isinstance(row[3], datetime)
                else (None if row[3] is None else str(row[3]))
            ),
            "status": row[4],
            "step": row[5],
            "error_message": row[6],
        }

    # -----------------------------
    # Approvals (DDL-aligned)
    # -----------------------------

    def create_approval(
        self,
        approval_id: str,
        run_id: str,
        reviewer: str,
        comment: str,
        decision: str,
        decided_ts: Optional[datetime] = None,
        approval_json: Optional[Dict[str, Any]] = None,
    ) -> None:
        ts = decided_ts or _utc_now()
        payload = approval_json or {
            "approval_id": approval_id,
            "run_id": run_id,
            "reviewer": reviewer,
            "comment": comment,
            "decision": decision,
            "decided_ts_utc": ts.isoformat(),
        }
        with self._conn() as con:
            con.execute(
                """
                INSERT INTO approvals (approval_id, run_id, reviewer, comment, decision, decided_ts, approval_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [approval_id, run_id, reviewer, comment, decision, ts, _json_dumps(payload)],
            )

    def get_latest_approval_for_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as con:
            row = con.execute(
                """
                SELECT approval_id, run_id, reviewer, comment, decision, decided_ts, approval_json
                FROM approvals
                WHERE run_id=?
                ORDER BY decided_ts DESC
                LIMIT 1
                """,
                [run_id],
            ).fetchone()
        if not row:
            return None
        return {
            "approval_id": row[0],
            "run_id": row[1],
            "reviewer": row[2],
            "comment": row[3],
            "decision": row[4],
            "decided_ts_utc": row[5].astimezone(timezone.utc).isoformat() if isinstance(row[5], datetime) else str(row[5]),
            "approval_json": _json_loads(row[6]),
        }

    # -----------------------------
    # Bookings (DDL-aligned)
    # -----------------------------

    def create_booking(
        self,
        booking_id: str,
        request_id: str,
        suggestion_id: str,
        status: str,
        booking_json: Dict[str, Any],
        created_ts: Optional[datetime] = None,
    ) -> None:
        now = created_ts or _utc_now()
        with self._conn() as con:
            con.execute(
                """
                INSERT INTO bookings (booking_id, request_id, suggestion_id, created_ts, status, booking_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [booking_id, request_id, suggestion_id, now, status, _json_dumps(booking_json)],
            )

    def get_latest_booking(self) -> Optional[Dict[str, Any]]:
        with self._conn() as con:
            row = con.execute(
                """
                SELECT booking_id, request_id, suggestion_id, created_ts, status
                FROM bookings
                ORDER BY created_ts DESC
                LIMIT 1
                """
            ).fetchone()
        if not row:
            return None
        return {
            "booking_id": row[0],
            "request_id": row[1],
            "suggestion_id": row[2],
            "created_ts_utc": row[3].astimezone(timezone.utc).isoformat() if isinstance(row[3], datetime) else str(row[3]),
            "status": row[4],
        }

    # -----------------------------
    # Itineraries (DDL-aligned)
    # -----------------------------

    def create_itinerary(
        self,
        itinerary_id: str,
        booking_id: str,
        itinerary_json: Dict[str, Any],
        created_ts: Optional[datetime] = None,
    ) -> None:
        now = created_ts or _utc_now()
        with self._conn() as con:
            con.execute(
                """
                INSERT INTO itineraries (itinerary_id, booking_id, created_ts, itinerary_json)
                VALUES (?, ?, ?, ?)
                """,
                [itinerary_id, booking_id, now, _json_dumps(itinerary_json)],
            )

    def get_latest_itinerary(self) -> Optional[Dict[str, Any]]:
        with self._conn() as con:
            row = con.execute(
                """
                SELECT itinerary_id, booking_id, created_ts
                FROM itineraries
                ORDER BY created_ts DESC
                LIMIT 1
                """
            ).fetchone()

        if not row:
            return None

        return {
            "itinerary_id": row[0],
            "booking_id": row[1],
            "created_ts_utc": row[2].astimezone(timezone.utc).isoformat() if isinstance(row[2], datetime) else str(row[2]),
        }

    # -----------------------------
    # Status
    # -----------------------------

    def get_status(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "ts_utc": _utc_now().isoformat(),
            "latest_trip": self.get_latest_trip(),
            "latest_run": self.get_latest_run(),
            "latest_booking": self.get_latest_booking(),
            "latest_itinerary": self.get_latest_itinerary(),
        }
