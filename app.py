#!/usr/bin/env python3
"""IT-support log analyzer — local only, stdlib only.

Run:  python app.py [--port 8000]
Open: http://localhost:8000

Upload a .log / .txt file, or click "Load sample" to analyse the bundled
sample without uploading anything. No accounts, no network, no telemetry.
"""
from __future__ import annotations

import argparse
import html
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote

from log_parser import analyse_text, analyse_file, report_text
from store import connect as store_connect, save_entries

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "log_analyzer.db")

def persist(result, source):
    try:
        conn = store_connect(DB_PATH)
        n = save_entries(conn, source, result.get("entries", []))
        conn.close()
        return n
    except Exception:
        return 0

LAST_RESULT = {"result": None, "source": None}


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def svg_chart(timeline) -> str:
    """Stacked hourly bars as inline SVG (no JS, no external libs)."""
    if not timeline:
        return "<p class=muted>No timeline data.</p>"
    w, h, pad = 720, 220, 28
    note = 16
    maxv = max((b["ERROR"] + b["WARNING"] + b["INFO"] + b["DEBUG"]) for b in timeline) or 1
    n = len(timeline)
    bw = max(10.0, (w - pad * 2) / max(n, 1) - 6)
    step = (w - pad * 2) / max(n, 1)
    parts = [f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Hourly error chart">']
    parts.append(f'<line x1="{pad}" y1="{h-note*2}" x2="{w-pad}" y2="{h-note*2}" stroke="#333" stroke-width="1"/>')
    for i, b in enumerate(timeline):
        x = pad + step * i + 3
        y_bottom = h - note * 2
        for key, color in (("INFO", "#4c98d7"), ("WARNING", "#eda24e"), ("ERROR", "#d94f4f"), ("DEBUG", "#9aa5b1")):
            n_seg = b[key]
            if not n_seg:
                continue
            seg_h = (n_seg / maxv) * (h - note * 3 - 10)
            y_bottom -= seg_h
            parts.append(f'<rect x="{x:.0f}" y="{y_bottom:.0f}" width="{bw:.0f}" height="{seg_h:.0f}" fill="{color}"><title>{esc(b["bucket"])} {key}: {n_seg}</title></rect>')
        label = b["bucket"][-5:] if len(b["bucket"]) >= 5 else b["bucket"]
        parts.append(f'<text x="{x + bw/2:.0f}" y="{h - note + 2}" font-size="9" text-anchor="middle" fill="#444">{esc(label[0:5])}</text>')
    parts.append("</svg>")
    parts.append('<p class="muted">Blue=INFO, amber=WARNING, red=ERROR, grey=DEBUG. Bars are per hour bucket.</p>')
    return "".join(parts)


CSS = """
body{font-family:system-ui,Arial,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#1c1c1c}
h1{font-size:26px} .sub{color:#555} .card{border:1px solid #ddd;border-radius:10px;padding:16px;margin:14px 0;background:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}
.stat{background:#f7f7f5;border:1px solid #e4e4e0;border-radius:8px;padding:10px;text-align:center}
.stat b{display:block;font-size:22px}
table{width:100%;border-collapse:collapse;font-size:14px} th,td{border-bottom:1px solid #eee;padding:6px 8px;text-align:left;vertical-align:top}
.muted{color:#666;font-size:13px} code{background:#f1f1ee;padding:1px 5px;border-radius:4px}
a.btn{display:inline-block;background:#1c1c1c;color:#fff;padding:8px 14px;border-radius:8px;text-decoration:none}
button{background:#1c1c1c;color:#fff;border:0;padding:9px 16px;border-radius:8px;cursor:pointer}
input[type=file]{margin:8px 0}
""".strip()


def page(title: str, body: str) -> bytes:
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{esc(title)}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>{CSS}</style></head><body>
<nav><a href="/">Log analyzer</a> — IT support, local only</nav>
{body}
</body></html>""".encode("utf-8")


HOME_BODY = """
<h1>Log analyzer</h1>
<p class="sub">Drop in a server/app log file and get instant triage: error counts, top repeat errors, an hourly chart, and a shareable report. Runs fully on your machine — nothing leaves it.</p>
<div class="card">
<form method="post" action="/analyze" enctype="multipart/form-data">
<label>Upload log file (.log / .txt)<br><input type="file" name="logfile" accept=".log,.txt" required></label><br>
<button type="submit">Analyse log</button>
</form>
<p class="muted">or</p>
<form method="get" action="/sample"><button type="submit">Load sample log</button></form>
<p class="muted">Tip: try the sample first. Then upload your own file (e.g. nginx, app, or auth logs).</p>
</div>
<div class="card"><h2>What you get</h2><ul>
<li>Level counts (INFO / WARNING / ERROR / CRITICAL / DEBUG)</li>
<li>Top 10 repeat errors, grouped so <code>user 123</code> and <code>user 456</code> count together</li>
<li>Hourly chart + per-service breakdown</li>
<li>Plain-text & CSV report downloads</li></ul>
<p class="muted">Run locally: <code>python app.py</code> → <code>http://localhost:8000</code>. Tests: <code>python -m unittest discover -s tests -v</code></p>
</div>
"""


def dashboard(result: dict, source: str, query: str = "") -> bytes:
    lc = result["level_counts"]
    top_rows = "".join(
        f"<tr><td>{i}</td><td>{esc(t['service'])}</td><td>{t['count']}</td><td>{esc(t['pattern'])}</td></tr>"
        for i, t in enumerate(result["top_errors"], 1)
    ) or "<tr><td colspan=4>No errors found.</td></tr>"
    svc_rows = "".join(f"<tr><td>{esc(k)}</td><td>{v}</td></tr>" for k, v in result["by_service"].items())
    recent = result["recent_errors"]
    if query:
        q = query.lower()
        recent = [e for e in recent if q in (e["raw"] or "").lower()]
    rec_rows = "".join(
        f"<tr><td>L{esc(e['line_no'])}</td><td>{esc(e.get('timestamp') or '')}</td><td>{esc(e['service'])}</td><td>{esc(e['message'])}</td></tr>"
        for e in recent[-20:]
    ) or "<tr><td colspan=4>No matching errors.</td></tr>"
    body = f"""
<h1>Log report</h1>
<p class="sub">Source: <code>{esc(source)}</code> — {result['total_lines']} lines, {result['parsed']} parsed, {result['unparsed']} unparsed</p>
<div class="card"><div class="grid">
<div class="stat"><b>{lc.get('ERROR',0)}</b>ERROR</div>
<div class="stat"><b>{lc.get('CRITICAL',0)}</b>CRITICAL</div>
<div class="stat"><b>{lc.get('WARNING',0)}</b>WARNING</div>
<div class="stat"><b>{lc.get('INFO',0)}</b>INFO</div>
<div class="stat"><b>{lc.get('DEBUG',0)}</b>DEBUG</div>
</div>
<p style="margin-top:12px"><a class="btn" href="/report.txt">Download TXT report</a> <a class="btn" href="/report.csv">Download CSV</a></p>
</div>
<div class="card"><h2>Hourly chart</h2>{svg_chart(result['timeline'])}</div>
<div class="card"><h2>Top errors</h2><table><thead><tr><th>#</th><th>Service</th><th>Count</th><th>Pattern</th></tr></thead><tbody>{top_rows}</tbody></table></div>
<div class="card"><h2>By service</h2><table><tbody>{svc_rows}</tbody></table></div>
<div class="card"><h2>Recent errors</h2>
<form method="get" action="/searcherr"><label>Filter: <input name="q" value="{esc(query)}"> <button>Search</button></label></form>
<table><thead><tr><th>Line</th><th>Time</th><th>Service</th><th>Message</th></tr></thead><tbody>{rec_rows}</tbody></table></div>
<p><a href="/">← Analyse another log</a></p>
"""
    return page("Log report", body)


def extract_uploaded_file(body: bytes, content_type: str):
    """Minimal multipart extractor: returns (filename, bytes) or (None, b'')."""
    if "boundary=" not in content_type:
        return None, b""
    boundary = content_type.split("boundary=", 1)[1].strip().strip('"')
    delim = ("--" + boundary).encode()
    parts = body.split(delim)
    for part in parts:
        if not part or part == b"--\r\n" or part == b"--":
            continue
        part = part.strip(b"\r\n")
        header, _, data = part.partition(b"\r\n\r\n")
        header_s = header.decode("utf-8", "replace")
        if 'name="logfile"' not in header_s:
            continue
        data = data.rstrip(b"\r\n")
        filename = ""
        for token in header_s.split(";"):
            token = token.strip()
            if token.startswith("filename="):
                filename = token.split("=", 1)[1].strip().strip('"')
        return filename or "uploaded.log", data
    return None, b""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # quiet
        pass

    def _send(self, data: bytes, ctype="text/html; charset=utf-8", status=200):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            self._send(page("Log analyzer", HOME_BODY))
        elif u.path == "/sample":
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample_logs", "app.log")
            if not os.path.exists(path):
                self._send(b"Sample missing", status=404)
                return
            res = analyse_file(path)
            LAST_RESULT["result"], LAST_RESULT["source"] = res, "sample_logs/app.log"
            persist(res, "sample_logs/app.log")
            self._send(dashboard(res, "sample_logs/app.log"))
        elif u.path == "/report.txt":
            if not LAST_RESULT["result"]:
                self._send(b"Analyse a log first.", status=400)
                return
            txt = report_text(LAST_RESULT["result"], LAST_RESULT["source"] or "log")
            self._send(txt.encode(), "text/plain; charset=utf-8")
        elif u.path == "/report.csv":
            if not LAST_RESULT["result"]:
                self._send(b"Analyse a log first.", status=400)
                return
            import csv, io
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["service", "pattern", "count"])
            for t in LAST_RESULT["result"]["top_errors"]:
                w.writerow([t["service"], t["pattern"], t["count"]])
            self._send(buf.getvalue().encode(), "text/csv; charset=utf-8")
        elif u.path == "/searcherr":
            qs = parse_qs(u.query)
            q = (qs.get("q") or [""])[0]
            if LAST_RESULT["result"]:
                self._send(dashboard(LAST_RESULT["result"], LAST_RESULT["source"] or "log", q))
            else:
                self._send(page("Log analyzer", HOME_BODY))
        else:
            self._send(b"Not found", status=404)

    def do_POST(self):
        if urlparse(self.path).path != "/analyze":
            self._send(b"Not found", status=404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        name, data = extract_uploaded_file(body, self.headers.get("Content-Type", ""))
        if not data:
            self._send(page("Log analyzer", HOME_BODY + "<p class=muted>No file received — try again.</p>"))
            return
        text = data.decode("utf-8", "replace")
        res = analyse_text(text)
        LAST_RESULT["result"], LAST_RESULT["source"] = res, name
        persist(res, name)
        self._send(dashboard(res, name))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Log analyzer running at http://{args.host}:{args.port} (Ctrl+C to stop)")
    srv.serve_forever()


if __name__ == "__main__":
    main()
