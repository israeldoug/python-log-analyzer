#!/usr/bin/env python3
"""SQLite storage for parsed log entries (stdlib only).

Local file DB, no accounts/network. The web app saves each analysed
log into ./log_analyzer.db so entries can be queried later.
"""
from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    line_no INTEGER NOT NULL,
    timestamp TEXT,
    bucket TEXT,
    level TEXT,
    service TEXT,
    message TEXT,
    raw TEXT
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_entries_level ON entries(level);
CREATE INDEX IF NOT EXISTS idx_entries_service ON entries(service);
CREATE INDEX IF NOT EXISTS idx_entries_bucket ON entries(bucket);
"""


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute(SCHEMA)
    conn.executescript(INDEXES)
    conn.commit()
    return conn


def save_entries(conn: sqlite3.Connection, source: str, entries: list[dict]) -> int:
    rows = [
        (
            source,
            e.get("line_no", 0),
            e.get("timestamp"),
            e.get("bucket"),
            e.get("level"),
            e.get("service"),
            e.get("message"),
            e.get("raw"),
        )
        for e in entries
    ]
    conn.executemany(
        "INSERT INTO entries (source, line_no, timestamp, bucket, level, service, message, raw)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return len(rows)


def count_by_level(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT level, COUNT(*) FROM entries GROUP BY level").fetchall()
    return {lvl: n for lvl, n in rows}


def count_by_service(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT service, COUNT(*) FROM entries GROUP BY service ORDER BY COUNT(*) DESC").fetchall()
    return {svc: n for svc, n in rows}


def error_timeline(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT bucket, level, COUNT(*) FROM entries GROUP BY bucket, level ORDER BY bucket"
    ).fetchall()
    out: dict[str, dict] = {}
    for bucket, level, n in rows:
        b = out.setdefault(bucket, {"bucket": bucket, "ERROR": 0, "WARNING": 0, "INFO": 0, "DEBUG": 0, "CRITICAL": 0})
        if level == "CRITICAL":
            b["ERROR"] += n
            b["CRITICAL"] += n
        else:
            b[level] = n
    return [out[k] for k in sorted(out)]
