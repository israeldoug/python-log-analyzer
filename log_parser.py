#!/usr/bin/env python3
"""Log parser for the IT-support log analyzer.

Stdlib only. Parses common log line shapes:

  2026-12-08 09:15:23 ERROR [auth] Failed login for user 123
  2026-12-08T09:15:23Z WARN payment: gateway timeout
  09:15:23 ERROR Failed login

Output is a plain dict (JSON-serialisable) so the web app and CLI can share it.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from datetime import datetime

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

LEVEL_ALIASES = {
    "WARN": "WARNING",
    "ERR": "ERROR",
    "FATAL": "CRITICAL",
}

# service bracket or colon, e.g. [auth] or auth:
SERVICE_RE = re.compile(r"(?:\[([A-Za-z0-9_\-/]+)\]|([A-Za-z][A-Za-z0-9_\-/]*):)")

LINE_RE = re.compile(
    r"^\s*"
    r"(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?(?:Z|[+-]\d{2}:?\d{2})?|\d{2}:\d{2}(:\d{2})?)?"
    r"\s*[ -]?\s*"
    r"(?P<level>DEBUG|INFO|WARNING|WARN|ERROR|ERR|CRITICAL|FATAL)\b"
    r"(?P<rest>.*)$",
    re.IGNORECASE,
)


def normalise_level(level: str) -> str:
    lvl = level.strip().upper()
    return LEVEL_ALIASES.get(lvl, lvl)


def _parse_ts(ts: str):
    """Return a datetime (or None) for bucketing. Accepts common formats."""
    if not ts:
        return None
    ts = ts.strip()
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%SZ",
        "%H:%M:%S",
        "%H:%M",
    ):
        try:
            return datetime.strptime(ts, fmt)
        except ValueError:
            continue
    return None


def _bucket(dt) -> str:
    if dt is None:
        return "unknown"
    if dt.year == 1900:  # time-only parse
        return f"{dt.hour:02d}:00"
    return f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d} {dt.hour:02d}:00"


def normalise_message(msg: str) -> str:
    """Group similar errors: mask ids, numbers, urls, IPs."""
    s = msg.strip()
    s = re.sub(r"https?://\S+", "<url>", s)
    s = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "<ip>", s)
    s = re.sub(r"\b[0-9a-f]{8,}-[0-9a-f]{4,}.*", "<id>", s, flags=re.I)
    s = re.sub(r"\buser[-_]?\d+\b", "user #", s, flags=re.I)
    s = re.sub(r"\b#?\d+\b", "#", s)
    s = re.sub(r"\s+", " ", s)
    return s if s else "(empty message)"


def parse_line(line: str, line_no: int = 0) -> dict | None:
    line = line.rstrip("\n")
    if not line.strip():
        return None
    m = LINE_RE.match(line)
    if not m:
        return {"line_no": line_no, "raw": line, "parsed": False}
    ts_raw = (m.group("ts") or "").strip()
    level = normalise_level(m.group("level"))
    rest = (m.group("rest") or "").strip()
    service = "unknown"
    sm = SERVICE_RE.match(rest)
    if sm:
        service = (sm.group(1) or sm.group(2) or "unknown").strip()
        rest = rest[sm.end():].strip(" :")
    dt = _parse_ts(ts_raw)
    return {
        "line_no": line_no,
        "raw": line,
        "parsed": True,
        "timestamp": ts_raw or None,
        "bucket": _bucket(dt),
        "level": level,
        "service": service,
        "message": rest,
    }


def analyse_text(text: str) -> dict:
    lines = text.splitlines()
    entries = []
    unparsed = 0
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        e = parse_line(line, i)
        if e is None:
            continue
        if e.get("parsed"):
            entries.append(e)
        else:
            unparsed += 1

    level_counts = Counter(e["level"] for e in entries)
    for lvl in LEVELS:
        level_counts.setdefault(lvl, 0)

    err_entries = [e for e in entries if e["level"] in ("ERROR", "CRITICAL")]
    err_counter = Counter(
        (e["service"], normalise_message(e["message"])) for e in err_entries
    )
    top_errors = [
        {"service": svc, "pattern": pat, "count": n}
        for (svc, pat), n in err_counter.most_common(10)
    ]

    buckets = sorted({e["bucket"] for e in entries})
    timeline = [
        {
            "bucket": b,
            "INFO": sum(1 for e in entries if e["bucket"] == b and e["level"] == "INFO"),
            "WARNING": sum(1 for e in entries if e["bucket"] == b and e["level"] == "WARNING"),
            "ERROR": sum(1 for e in entries if e["bucket"] == b and e["level"] in ("ERROR", "CRITICAL")),
            "DEBUG": sum(1 for e in entries if e["bucket"] == b and e["level"] == "DEBUG"),
        }
        for b in buckets
    ]

    by_service = Counter(e["service"] for e in entries)
    recent_errors = sorted(err_entries, key=lambda e: e["line_no"])[-20:]

    return {
        "total_lines": len([l for l in lines if l.strip()]),
        "parsed": len(entries),
        "unparsed": unparsed,
        "level_counts": dict(level_counts),
        "top_errors": top_errors,
        "timeline": timeline,
        "by_service": dict(by_service.most_common()),
        "recent_errors": recent_errors,
        "entries": entries,
    }


def analyse_file(path: str) -> dict:
    with open(path, encoding="utf-8", errors="replace") as f:
        return analyse_text(f.read())


def report_text(result: dict, source_name: str = "uploaded log") -> str:
    lc = result["level_counts"]
    out = []
    out.append(f"Log report — {source_name}")
    out.append("=" * 60)
    out.append(f"Total lines: {result['total_lines']}  Parsed: {result['parsed']}  Unparsed: {result['unparsed']}")
    out.append(
        f"Levels: ERROR={lc.get('ERROR',0)} CRITICAL={lc.get('CRITICAL',0)} "
        f"WARNING={lc.get('WARNING',0)} INFO={lc.get('INFO',0)} DEBUG={lc.get('DEBUG',0)}"
    )
    out.append("")
    out.append("Top errors (normalised pattern):")
    if result["top_errors"]:
        for i, t in enumerate(result["top_errors"], 1):
            out.append(f"  {i}. [{t['service']}] x{t['count']} — {t['pattern']}")
    else:
        out.append("  (none)")
    out.append("")
    out.append("Timeline (hourly):")
    for b in result["timeline"]:
        out.append(f"  {b['bucket']}: ERROR={b['ERROR']} WARNING={b['WARNING']} INFO={b['INFO']} DEBUG={b['DEBUG']}")
    out.append("")
    out.append("By service:")
    for svc, n in result["by_service"].items():
        out.append(f"  {svc}: {n}")
    out.append("")
    out.append("Recent errors (last 20):")
    for e in result["recent_errors"]:
        out.append(f"  L{e['line_no']} {e.get('timestamp') or ''} [{e['service']}] {e['level']} — {e['message']}")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python log_parser.py <logfile>")
        sys.exit(2)
    res = analyse_file(sys.argv[1])
    print(report_text(res, sys.argv[1]))
