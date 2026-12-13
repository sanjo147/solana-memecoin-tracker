"""SQLite history of token snapshots (one per run, keyed by hour) for run-over-run comparisons.

The `day` column holds the run's hour, e.g. "2026-12-13 14:00" (older rows hold a bare date).
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import config

COLUMNS = [
    "symbol", "name", "price_usd", "market_cap", "liquidity_usd", "volume_24h",
    "change_24h", "buys_24h", "sells_24h", "pair_age_hours", "sources",
]


def run_key(now: datetime | None = None) -> str:
    return (now or datetime.now()).strftime("%Y-%m-%d %H:00")


def _connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS snapshots (
               day TEXT NOT NULL,
               mint TEXT NOT NULL,
               symbol TEXT, name TEXT, price_usd REAL, market_cap REAL,
               liquidity_usd REAL, volume_24h REAL, change_24h REAL,
               buys_24h INTEGER, sells_24h INTEGER, pair_age_hours REAL, sources TEXT,
               PRIMARY KEY (day, mint))"""
    )
    return conn


def save_snapshot(key: str, tokens: list[dict]) -> None:
    cutoff = (datetime.now() - timedelta(days=config.SNAPSHOT_RETENTION_DAYS)).strftime("%Y-%m-%d")
    with closing(_connect()) as conn, conn:
        conn.executemany(
            f"INSERT OR REPLACE INTO snapshots (day, mint, {', '.join(COLUMNS)}) "
            f"VALUES (?, ?, {', '.join('?' for _ in COLUMNS)})",
            [(key, t["mint"], *[t.get(c) for c in COLUMNS]) for t in tokens],
        )
        conn.execute("DELETE FROM snapshots WHERE day < ?", (cutoff,))


def history(mint: str, limit: int = 48) -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM snapshots WHERE mint = ? ORDER BY day DESC LIMIT ?", (mint, limit)
        ).fetchall()
    return [dict(r) for r in rows]


def previous_snapshot(key: str) -> dict[str, dict]:
    """Most recent snapshot taken before `key`, as {mint: row}."""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT MAX(day) AS d FROM snapshots WHERE day < ?", (key,)).fetchone()
        if not row or not row["d"]:
            return {}
        rows = conn.execute("SELECT * FROM snapshots WHERE day = ?", (row["d"],)).fetchall()
    return {r["mint"]: dict(r) for r in rows}


def days_tracked(mint: str, exclude_day: str = "") -> int:
    """Number of distinct calendar days the token appeared, not counting `exclude_day` (YYYY-MM-DD)."""
    with closing(_connect()) as conn:
        return conn.execute(
            "SELECT COUNT(DISTINCT substr(day, 1, 10)) FROM snapshots WHERE mint = ? AND substr(day, 1, 10) != ?",
            (mint, exclude_day),
        ).fetchone()[0]


# --- Website reports ----------------------------------------------------------
# One row per (hour, kind). kind "market" = the rule-based hourly report (JSON),
# kind "ai" = the AI brief ({"html": ...}). The website reads only this table.

REPORT_RETENTION_DAYS = 14


def _reports_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS reports (
               key TEXT NOT NULL,
               kind TEXT NOT NULL,
               created_at TEXT NOT NULL,
               payload TEXT NOT NULL,
               PRIMARY KEY (key, kind))"""
    )


def save_report(key: str, kind: str, payload: dict, created_at: str | None = None) -> None:
    import json

    cutoff = (datetime.now() - timedelta(days=REPORT_RETENTION_DAYS)).strftime("%Y-%m-%d")
    with closing(_connect()) as conn, conn:
        _reports_table(conn)
        conn.execute(
            "INSERT OR REPLACE INTO reports (key, kind, created_at, payload) VALUES (?, ?, ?, ?)",
            (key, kind, created_at or datetime.now().astimezone().isoformat(timespec="seconds"),
             json.dumps(payload, default=str)),
        )
        conn.execute("DELETE FROM reports WHERE key < ?", (cutoff,))


def _row_to_report(row) -> dict:
    import json

    return {"key": row["key"], "kind": row["kind"], "created_at": row["created_at"], **json.loads(row["payload"])}


def latest_report(kind: str) -> dict | None:
    with closing(_connect()) as conn:
        _reports_table(conn)
        row = conn.execute(
            "SELECT * FROM reports WHERE kind = ? ORDER BY key DESC, created_at DESC LIMIT 1", (kind,)
        ).fetchone()
    return _row_to_report(row) if row else None


def report(key: str, kind: str) -> dict | None:
    with closing(_connect()) as conn:
        _reports_table(conn)
        row = conn.execute("SELECT * FROM reports WHERE key = ? AND kind = ?", (key, kind)).fetchone()
    return _row_to_report(row) if row else None


def report_index(limit: int = 72) -> list[dict]:
    """Recent hours that have a report: [{key, kinds: [...]}], newest first."""
    with closing(_connect()) as conn:
        _reports_table(conn)
        rows = conn.execute(
            "SELECT key, group_concat(kind) AS kinds FROM reports GROUP BY key ORDER BY key DESC LIMIT ?", (limit,)
        ).fetchall()
    return [{"key": r["key"], "kinds": sorted(r["kinds"].split(","))} for r in rows]
