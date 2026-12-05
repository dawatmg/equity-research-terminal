"""Bounded public HTTP interface for the MIT-licensed edgarval model."""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from adapter import build

MAX_BODY = 4096
TTL = 3600
RATE_WINDOW = 600
RATE_MAX = 10
TOKEN = re.compile(r"^[a-f0-9]{32}$")

HTML = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SEC Equity Model</title><style>body{font:16px system-ui;max-width:900px;margin:3rem auto;padding:0 1rem;color:#183047}h1{font-size:2rem}form{display:flex;gap:.5rem;flex-wrap:wrap}input,button{font:inherit;padding:.7rem;border:1px solid #aab}button{background:#174d7d;color:white;cursor:pointer}pre{white-space:pre-wrap;word-break:break-word;background:#f3f6f9;padding:1rem}a{color:#174d7d}.muted{color:#566}</style>
<h1>SEC Equity Model</h1><p>Enter a US operating company ticker and a positive reference share price. The model builds historical financials, a five-year three-statement forecast, DCF and Excel workbook from SEC filings.</p>
<form id="f"><label>Ticker <input name="ticker" maxlength="10" required placeholder="TGT"></label><label>Share price (USD) <input name="price" type="number" min="0.01" step="any" required placeholder="50"></label><button>Build model</button></form>
<p class="muted">The price is user supplied; its timestamp is not verified. Financials and some tickers may be unsupported. This is a research model, not investment advice.</p><div id="status" role="status"></div><div id="out"></div>
<script>
function el(tag,text){let n=document.createElement(tag);n.textContent=text;return n}
function table(title,heads,rows){let section=document.createElement('section');section.append(el('h3',title));let t=document.createElement('table');t.style.cssText='border-collapse:collapse;width:100%;margin-bottom:1.5rem';let tr=document.createElement('tr');heads.forEach(x=>tr.append(el('th',x)));t.append(tr);rows.forEach(row=>{let tr=document.createElement('tr');row.forEach(x=>tr.append(el('td',String(x??'—'))));t.append(tr)});t.querySelectorAll('td,th').forEach(x=>x.style.cssText='border-bottom:1px solid #ccd;padding:.55rem;text-align:left');section.append(t);return section}
function fmt(v){return typeof v==='number'?v.toLocaleString(undefined,{maximumFractionDigits:2}):v}
document.getElementById('f').addEventListener('submit',async e=>{e.preventDefault();let s=document.getElementById('status'),o=document.getElementById('out');s.textContent='Building model…';o.replaceChildren();let f=new FormData(e.target);try{let r=await fetch('/api/model',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ticker:f.get('ticker'),price:Number(f.get('price'))})});let d=await r.json();s.textContent=d.ok?'Model complete':(d.error||'Request failed');if(!d.ok)return;o.append(el('h2',d.company+' ('+d.ticker+')'));let a=document.createElement('a');a.href=d.download;a.textContent='Download Excel model';o.append(a);o.append(table('Reported financials',['Item','Value (USD millions)','Period','Confidence'],(d.view.financials||[]).map(x=>[x.label,fmt(x.value),x.period_end,x.confidence])));let dc=d.view.dcf||{};o.append(table('Discounted cash flow',['Metric','Value'],[['Reference share price',fmt(d.view.price)],['WACC',(100*dc.wacc).toFixed(1)+'%'],['DCF low',fmt(dc.range?.min)],['DCF midpoint',fmt(dc.range?.mean)],['DCF high',fmt(dc.range?.max)]]));o.append(table('Five-year forecast',['Year','Revenue','Operating income','Net income','Operating cash flow','Cash','Debt','Equity'],(d.view.three_statement?.years||[]).map(y=>[y.year,fmt(y.revenue),fmt(y.ebit),fmt(y.net_income),fmt(y.cfo),fmt(y.cash),fmt(y.debt),fmt(y.equity)])));let src=document.createElement('a');src.href=d.source_url;src.target='_blank';src.rel='noopener noreferrer';src.textContent='SEC company facts source';o.append(src);(d.warnings||[]).forEach(w=>o.append(el('p',w)))}catch(x){s.textContent='Service unavailable. Retry later.'}})</script></html>"""


class ModelServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, *, root, client=None, max_jobs=2):
        super().__init__(address, ModelHandler)
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.client = client
        self.jobs = threading.BoundedSemaphore(max_jobs)
        self.lock = threading.Lock()
        self.requests = defaultdict(deque)
        self.files = {}

    def purge(self):
        now = time.time()
        with self.lock:
            expired = [key for key, (_, created) in self.files.items() if now - created > TTL]
            paths = [self.files.pop(key)[0].parent for key in expired]
            for ip in list(self.requests):
                q = self.requests[ip]
                while q and now - q[0] > RATE_WINDOW:
                    q.popleft()
                if not q:
                    del self.requests[ip]
        for path in paths:
            if path.parent == self.root:
                shutil.rmtree(path, ignore_errors=True)


class ModelHandler(BaseHTTPRequestHandler):
    server: ModelServer

    def log_message(self, fmt, *args):
        # No request body or identifying SEC contact in logs.
        pass

    def send(self, status, body, content_type="application/json", filename=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, message):
        self.send(status, json.dumps({"ok": False, "error": message}))

    def do_GET(self):
        self.server.purge()
        path = urlsplit(self.path).path
        if path == "/":
            return self.send(200, HTML, "text/html; charset=utf-8")
        if path.startswith("/download/"):
            token = path.removeprefix("/download/")
            if not TOKEN.fullmatch(token):
                return self.error(404, "Workbook not found.")
            with self.server.lock:
                item = self.server.files.get(token)
            if not item or not item[0].is_file():
                return self.error(404, "Workbook not found.")
            return self.send(200, item[0].read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "equity-model.xlsx")
        self.error(404, "Not found.")

    def do_POST(self):
        if urlsplit(self.path).path != "/api/model":
            return self.error(404, "Not found.")
        self.server.purge()
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self.error(411, "Content length required.")
        if size <= 0 or size > MAX_BODY:
            return self.error(413, "Request is too large or empty.")
        if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            return self.error(415, "Send JSON.")
        try:
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict) or not isinstance(data.get("ticker"), str):
                raise ValueError()
            ticker = data["ticker"]
            raw_price = data.get("price")
            if isinstance(raw_price, bool) or raw_price is None:
                raise ValueError()
            price = float(raw_price)
        except (ValueError, TypeError, OverflowError, json.JSONDecodeError):
            return self.error(400, "Provide a ticker and positive numeric share price.")
        ip = self.client_address[0]
        now = time.time()
        with self.server.lock:
            q = self.server.requests[ip]
            while q and now - q[0] > RATE_WINDOW:
                q.popleft()
            if len(q) >= RATE_MAX:
                return self.error(429, "Request limit reached. Retry later.")
            q.append(now)
        if not self.server.jobs.acquire(blocking=False):
            return self.error(429, "Service busy. Retry later.")
        run_dir = self.server.root / uuid.uuid4().hex
        try:
            outcome = build(ticker, str(run_dir), price=price, client=self.server.client)
            if not outcome["ok"]:
                shutil.rmtree(run_dir, ignore_errors=True)
                return self.error(422, outcome["error"])
            workbook = run_dir / outcome.pop("workbook")
            if not workbook.is_file() or workbook.parent != run_dir:
                shutil.rmtree(run_dir, ignore_errors=True)
                return self.error(503, "Workbook was not produced.")
            token = uuid.uuid4().hex
            with self.server.lock:
                self.server.files[token] = (workbook, time.time())
            outcome["download"] = "/download/" + token
            return self.send(200, json.dumps(outcome, allow_nan=False))
        except Exception:
            shutil.rmtree(run_dir, ignore_errors=True)
            return self.error(503, "Model service failed. Retry later.")
        finally:
            self.server.jobs.release()


def main():
    root = Path(os.environ.get("MODEL_OUTPUT_DIR", Path(__file__).resolve().parent / "runs"))
    port = int(os.environ.get("PORT", "7860"))
    server = ModelServer(("0.0.0.0", port), root=root)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
