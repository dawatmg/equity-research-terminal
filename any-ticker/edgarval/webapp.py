"""A tiny, dependency-free web UI.

Type a ticker, get the whole model: normalized LTM financials, a DCF with
both terminal methods across three horizons, a peer comps table (optional),
a linked 3-statement projection (optional), and a one-click download of the
live-formula Excel workbook.

Built on the stdlib http.server — no web framework — so it stays inside the
project's dependency budget (requests/pandas/openpyxl/pytest).
"""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .client import EdgarClient
from .config import Config, resolve_user_agent
from .guards import OutOfScope
from .service import run_analysis

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>edgarval — instant company model</title>
<style>
  :root{
    --bg:#0f172a; --panel:#1e293b; --panel2:#273449; --ink:#e2e8f0; --muted:#94a3b8;
    --accent:#38bdf8; --accent2:#22d3ee; --good:#4ade80; --warn:#fbbf24; --bad:#f87171;
    --line:#334155;
  }
  *{box-sizing:border-box}
  body{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
       background:linear-gradient(160deg,#0b1222,#0f172a 40%);color:var(--ink);min-height:100vh}
  header{padding:28px 20px 10px;text-align:center}
  header h1{margin:0;font-size:26px;letter-spacing:-.5px}
  header h1 span{background:linear-gradient(90deg,var(--accent),var(--accent2));-webkit-background-clip:text;background-clip:text;color:transparent}
  header p{margin:6px 0 0;color:var(--muted)}
  .wrap{max-width:960px;margin:0 auto;padding:16px 20px 60px}
  .card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:20px;margin:16px 0;
        box-shadow:0 8px 30px rgba(0,0,0,.25)}
  form .row{display:flex;flex-wrap:wrap;gap:14px;align-items:flex-end}
  .field{display:flex;flex-direction:column;gap:6px}
  .field label{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.5px}
  input[type=text]{background:var(--panel2);border:1px solid var(--line);color:var(--ink);
        padding:11px 13px;border-radius:9px;font-size:15px;min-width:120px}
  input#ticker{text-transform:uppercase;font-weight:700;letter-spacing:1px;width:130px}
  input:focus{outline:none;border-color:var(--accent)}
  .opts{display:flex;flex-wrap:wrap;gap:16px;margin-top:14px}
  .opts label{display:flex;gap:7px;align-items:center;color:var(--ink);font-size:14px;cursor:pointer}
  button{background:linear-gradient(90deg,var(--accent),var(--accent2));color:#04121f;border:none;
        font-weight:700;font-size:15px;padding:12px 22px;border-radius:9px;cursor:pointer}
  button:disabled{opacity:.5;cursor:wait}
  .hint{color:var(--muted);font-size:12.5px;margin-top:10px}
  h2{font-size:15px;text-transform:uppercase;letter-spacing:.6px;color:var(--accent);margin:0 0 12px}
  table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
  th,td{padding:8px 10px;text-align:right;border-bottom:1px solid var(--line)}
  th:first-child,td:first-child{text-align:left}
  thead th{color:var(--muted);font-size:12px;font-weight:600}
  tr.median td{font-weight:700;color:var(--accent2);border-top:2px solid var(--line)}
  .big{display:flex;gap:20px;flex-wrap:wrap;margin-top:6px}
  .stat{background:var(--panel2);border:1px solid var(--line);border-radius:11px;padding:14px 18px;min-width:150px}
  .stat .k{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.5px}
  .stat .v{font-size:24px;font-weight:700;margin-top:3px}
  .up{color:var(--good)} .down{color:var(--bad)}
  .pill{display:inline-block;font-size:11px;padding:1px 7px;border-radius:20px;margin-left:6px}
  .pill.HIGH{background:#14532d;color:#bbf7d0}.pill.MEDIUM{background:#78350f;color:#fde68a}
  .pill.LOW{background:#7f1d1d;color:#fecaca}.pill.derived{background:#334155;color:#cbd5e1}
  .warn{background:#422006;border:1px solid #a16207;color:#fde68a;border-radius:10px;padding:12px 14px;font-size:13px;margin:12px 0}
  .err{background:#450a0a;border:1px solid #b91c1c;color:#fecaca;border-radius:10px;padding:14px;margin:12px 0}
  .dl{display:inline-flex;gap:8px;align-items:center;background:var(--panel2);border:1px solid var(--accent);
      color:var(--accent);text-decoration:none;padding:11px 18px;border-radius:9px;font-weight:600}
  .spin{display:none;text-align:center;color:var(--muted);padding:30px}
  .spin.on{display:block}
  .dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:var(--accent);
       animation:b 1s infinite alternate;margin:0 2px}
  .dot:nth-child(2){animation-delay:.2s}.dot:nth-child(3){animation-delay:.4s}
  @keyframes b{to{opacity:.2}}
  .muted{color:var(--muted)} .small{font-size:12.5px}
  #results{display:none}
</style>
</head>
<body>
<header>
  <h1><span>edgarval</span> — instant company model</h1>
  <p>SEC XBRL → LTM financials, comps &amp; DCF. Enter a ticker.</p>
</header>
<div class="wrap">
  <div class="card">
    <form id="f" onsubmit="return run(event)">
      <div class="row">
        <div class="field"><label>Ticker</label><input type="text" id="ticker" placeholder="AAPL" required></div>
        <div class="field"><label>Share price ($)</label><input type="text" id="price" placeholder="auto" inputmode="decimal"></div>
        <div class="field" style="flex:1;min-width:200px"><label>Peers (optional, e.g. MSFT=505, GOOGL=185)</label>
          <input type="text" id="peers" placeholder="leave blank, or list peers"></div>
        <button id="go" type="submit">Run model</button>
      </div>
      <div class="opts">
        <label><input type="checkbox" id="dcf" checked> DCF valuation</label>
        <label><input type="checkbox" id="ts"> 3-statement model</label>
        <label><input type="checkbox" id="cal"> Calendarize peers</label>
        <label><input type="checkbox" id="auto"> Auto-select peers (slow)</label>
      </div>
      <div class="hint">Leave price blank to <b>auto-fetch the current quote</b> (Stooq/Yahoo); type one to override.
        Peers can each carry a price like <code>MSFT=505</code>, or leave them bare to auto-fetch too.
        Auto-select scans the industry — it fetches many filings and can take a minute.</div>
    </form>
  </div>

  <div class="spin" id="spin"><div class="dot"></div><div class="dot"></div><div class="dot"></div>
     <div style="margin-top:10px">Pulling filings and modeling…</div></div>
  <div id="error"></div>
  <div id="results"></div>
</div>

<script>
const $ = s => document.querySelector(s);
const num = (x,d=1)=> x==null? "—" : x.toLocaleString(undefined,{minimumFractionDigits:d,maximumFractionDigits:d});
const mm = x => x==null? "—" : (x/1e6).toLocaleString(undefined,{maximumFractionDigits:0});
const mult = x => x==null? "—" : num(x,1)+"x";
const pct = x => x==null? "—" : num(x*100,1)+"%";
const px = x => x==null? "—" : "$"+num(x,2);

async function run(e){
  e.preventDefault();
  $("#go").disabled=true; $("#results").style.display="none"; $("#error").innerHTML="";
  $("#spin").classList.add("on");
  const body = {
    ticker: $("#ticker").value.trim(),
    price: $("#price").value.trim(),
    peers: $("#peers").value.trim(),
    dcf: $("#dcf").checked, three_statement: $("#ts").checked,
    calendarize: $("#cal").checked, auto_peers: $("#auto").checked,
  };
  try{
    const r = await fetch("/api/model",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const d = await r.json();
    $("#spin").classList.remove("on"); $("#go").disabled=false;
    if(!d.ok){ $("#error").innerHTML = `<div class="err"><b>Couldn't model ${body.ticker.toUpperCase()}.</b><br>${d.error}</div>`; return; }
    render(d);
  }catch(err){
    $("#spin").classList.remove("on"); $("#go").disabled=false;
    $("#error").innerHTML = `<div class="err">Request failed: ${err}</div>`;
  }
  return false;
}

function render(d){
  const v=d.view; let h="";
  h += `<div class="card"><h2>${d.company} (${d.ticker})</h2>
        <div class="muted small">LTM as of ${v.as_of||"—"} · $ in millions`;
  if(v.price!=null) h += ` · price ${px(v.price)}${v.price_auto?' <span class="pill MEDIUM">auto-fetched</span>':''}`;
  h += `</div>`;
  if(d.warnings && d.warnings.length)
    h += `<div class="warn">${d.warnings.map(w=>"• "+w).join("<br>")}</div>`;
  h += `</div>`;

  // financials
  if(v.financials){
    h += `<div class="card"><h2>LTM financials</h2><table><thead><tr>
      <th>Line item</th><th>$mm</th><th>As of</th><th>Source</th></tr></thead><tbody>`;
    for(const f of v.financials){
      const pill = f.derived? `<span class="pill derived">derived</span>` : `<span class="pill ${f.confidence}">${f.confidence}</span>`;
      h += `<tr><td>${f.label}</td><td>${mm(f.value)}</td><td class="muted">${f.period_end||"—"}</td>
            <td class="small muted">${f.tag||"—"} ${pill}</td></tr>`;
    }
    h += `</tbody></table></div>`;
  }

  // DCF
  if(v.dcf){
    const dc=v.dcf;
    h += `<div class="card"><h2>DCF valuation</h2>`;
    if(dc.wacc==null){ h += `<div class="warn">Enter a share price to compute WACC and the DCF.</div>`; }
    else{
      h += `<div class="big">
        <div class="stat"><div class="k">WACC</div><div class="v">${pct(dc.wacc)}</div></div>
        <div class="stat"><div class="k">Implied price range</div><div class="v">${px(dc.range.min)} – ${px(dc.range.max)}</div></div>
        <div class="stat"><div class="k">Mean implied</div><div class="v">${px(dc.range.mean)}</div></div></div>`;
      h += `<table style="margin-top:14px"><thead><tr><th>Horizon</th>
            <th>Perpetuity growth</th><th>Exit multiple</th></tr></thead><tbody>`;
      for(const r of dc.horizons)
        h += `<tr><td>${r.horizon}-year</td><td>${px(r.perpetuity)}</td><td>${px(r.exit)}</td></tr>`;
      h += `</tbody></table>
        <div class="hint">Assumptions (editable in the workbook): growth ${pct(dc.assumptions.growth)},
        EBIT margin ${pct(dc.assumptions.ebit_margin)}, tax ${pct(dc.assumptions.tax_rate)},
        terminal g ${pct(dc.assumptions.terminal_g)}.</div>`;
      if(dc.warnings && dc.warnings.length) h += `<div class="warn">${dc.warnings.join("<br>")}</div>`;
    }
    h += `</div>`;
  }

  // comps
  if(v.comps){
    const c=v.comps;
    const missingPrice = c.peers.some(p=>p.ev==null);
    h += `<div class="card"><h2>Comparable companies</h2><table><thead><tr>
      <th>Company</th><th>Revenue</th><th>EBITDA</th><th>EV</th><th>EV/Rev</th><th>EV/EBITDA</th><th>P/E</th></tr></thead><tbody>`;
    const rowHtml = (p,cls="")=>`<tr class="${cls}"><td>${p.ticker}${p.name?` <span class="muted small">${p.name.slice(0,20)}</span>`:""}</td>
      <td>${mm(p.revenue)}</td><td>${mm(p.ebitda)}</td><td>${mm(p.ev)}</td>
      <td>${mult(p.ev_revenue)}</td><td>${mult(p.ev_ebitda)}</td><td>${mult(p.pe)}</td></tr>`;
    h += rowHtml(c.target)+`<tr><td colspan="7" class="muted small" style="padding-top:12px">Peers</td></tr>`;
    for(const p of c.peers) h += rowHtml(p);
    h += `<tr class="median"><td>Median (peers)</td><td>—</td><td>—</td><td>—</td><td>${mult(c.stats.ev_revenue.median)}</td>
          <td>${mult(c.stats.ev_ebitda.median)}</td><td>${mult(c.stats.pe.median)}</td></tr>`;
    h += `</tbody></table>`;
    if(missingPrice)
      h += `<div class="warn">Multiples need a current price for each peer. Add them in the
            <b>Peers</b> box (e.g. <code>AMD=140, AMAT=190</code>) or type them into the blue price
            cells on the workbook's Inputs sheet — the multiples then compute live.</div>`;
    if(c.implied_price!=null)
      h += `<div class="big"><div class="stat"><div class="k">Implied price (median EV/EBITDA)</div>
            <div class="v">${px(c.implied_price)}</div></div></div>`;
    h += `</div>`;
  }

  // 3-statement
  if(v.three_statement){
    const ts=v.three_statement;
    h += `<div class="card"><h2>3-statement projection</h2><table><thead><tr>
      <th>Year</th><th>Revenue</th><th>Net income</th><th>CFO</th><th>Cash</th><th>Equity</th><th>Balance check</th></tr></thead><tbody>`;
    for(const y of ts.years){
      const ok = Math.abs(y.balance_error)<1;
      h += `<tr><td>${y.year}</td><td>${mm(y.revenue)}</td><td>${mm(y.net_income)}</td><td>${mm(y.cfo)}</td>
            <td>${mm(y.cash)}</td><td>${mm(y.equity)}</td>
            <td class="${ok?'up':'down'}">${ok?'✓ balances':num(y.balance_error,0)}</td></tr>`;
    }
    h += `</tbody></table></div>`;
  }

  // download
  h += `<div class="card" style="text-align:center">
        <a class="dl" href="${d.download}">⬇ Download live Excel model (${d.ticker})</a>
        <div class="hint">Every cell is a formula — edit an assumption and the whole model recalculates in Excel.</div></div>`;

  $("#results").innerHTML=h; $("#results").style.display="block";
}
</script>
</body></html>"""


def make_handler(client, out_dir: Path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quieter console
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                return self._send(200, PAGE, "text/html; charset=utf-8")
            m = re.fullmatch(r"/download/([A-Za-z0-9._-]+\.xlsx)", self.path)
            if m:
                fp = out_dir / m.group(1)
                if fp.exists():
                    return self._send(
                        200, fp.read_bytes(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                return self._send(404, json.dumps({"error": "not found"}))
            return self._send(404, json.dumps({"error": "not found"}))

        def do_POST(self):
            if self.path != "/api/model":
                return self._send(404, json.dumps({"error": "not found"}))
            length = int(self.headers.get("Content-Length", 0))
            try:
                req = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                return self._send(400, json.dumps({"ok": False, "error": "bad JSON"}))

            ticker = (req.get("ticker") or "").strip()
            if not ticker:
                return self._send(200, json.dumps({"ok": False, "error": "enter a ticker"}))
            price = None
            if str(req.get("price", "")).strip():
                try:
                    price = float(req["price"])
                except ValueError:
                    return self._send(200, json.dumps({"ok": False, "error": "price must be a number"}))
            peer_specs = [p.strip() for p in (req.get("peers") or "").split(",") if p.strip()]

            try:
                result = run_analysis(
                    client, ticker, price=price, peer_specs=peer_specs,
                    auto_peers=bool(req.get("auto_peers")), auto_price=True,
                    dcf=bool(req.get("dcf", True)),
                    three_statement=bool(req.get("three_statement")),
                    calendarize=bool(req.get("calendarize")), out_dir=str(out_dir),
                )
            except KeyError as exc:
                return self._send(200, json.dumps({"ok": False, "error": str(exc).strip('"')}))
            except OutOfScope as exc:
                return self._send(200, json.dumps({"ok": False, "error": str(exc)}))
            except Exception as exc:  # surface, don't 500 the browser
                return self._send(200, json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))

            payload = {
                "ok": True, "ticker": result.ticker, "company": result.company,
                "view": result.view, "warnings": result.warnings,
                "download": f"/download/{Path(result.workbook_path).name}",
            }
            return self._send(200, json.dumps(payload))

    return Handler


def serve(host="127.0.0.1", port=8000, out_dir="web_workbooks"):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    config = Config(user_agent=resolve_user_agent())
    client = EdgarClient(config)
    httpd = ThreadingHTTPServer((host, port), make_handler(client, out))
    url = f"http://{host}:{port}"
    print(f"edgarval web UI running at {url}  (Ctrl-C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped.")
        httpd.server_close()
