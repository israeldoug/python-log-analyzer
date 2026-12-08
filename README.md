# Python Log Analyzer

Local IT-support log triage tool. Stdlib-only Python, no accounts, no network calls.

## Run

```
python3 app.py           # http://localhost:8000
```

Click "Load sample log" or upload a .log/.txt. Dashboard shows level counts, hourly chart, top repeat errors (IDs masked), by-service breakdown, recent errors, TXT/CSV download.

## CLI

```
python3 log_parser.py sample_logs/app.log
```

Output matches `screenshots/report.txt`: 260 lines parsed, 0 missed.
Top repeat: `[db] x12 — DB connection timeout on shard #`. Worst hour: 10:00.

## Files

- `app.py` — ThreadingHTTPServer dashboard (stdlib only)
- `log_parser.py` — parser + aggregation (common log shapes, normalises levels, buckets hourly, groups errors masking IDs)
- `store.py` — SQLite store (`log_analyzer.db`, created on first run — not committed)
- `sample_logs/app.log` — 260 lines (ERROR=37 CRITICAL=8 WARNING=28 INFO=187)
- `screenshots/dashboard.png` + `screenshots/report.txt` — sample dashboard and CLI report

## Tests

```
python3 -m unittest discover -s tests -v
```

5 tests pass: normalisation, parsing, aggregation, unparsed counting, SQLite round-trip.

GitHub: israeldoug/python-log-analyzer
