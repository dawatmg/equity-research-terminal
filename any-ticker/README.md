---
title: Equity Research Terminal
emoji: 📊
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
---

# Dynamic ticker model

This directory packages the MIT-licensed [edgarval](https://github.com/Botasaurusrex/edgar-comps-dcf-engine) engine with a bounded public HTTP interface. The upstream LICENSE is retained. The visitor enters an SEC-listed US operating-company ticker and a positive share price. The server requests SEC filings and, when the filing data supports it, produces reported statements, a five-year linked forecast, DCF, and an editable formula-linked Excel workbook. Unsupported inputs fail with a clear error. The share price is user-supplied and has no verified timestamp; it is not a live market quote.

The current public GitHub Pages project is an example gallery. This Python service must run on a server for arbitrary visitor tickers. It has **not been deployed or verified with a live new ticker**. Do not claim the any-ticker public system is operating until the acceptance tests below pass.

## Local run

Create a Python 3.12 environment, run `pip install .`, set `EDGARVAL_USER_AGENT` to your real name and contact email as required by SEC fair-access policy, then run `python server.py`. Open `http://127.0.0.1:7860`. Never commit the contact value. The server limits request size and rate, isolates workbook output by request, expires downloads after one hour, and caps concurrent model jobs.

## Free public hosting

Create a public Docker Space in your Hugging Face account using this directory as its source. Set the real `EDGARVAL_USER_AGENT` as a private Space secret. The Dockerfile binds port 7860. No visitor account or API key is needed. The hosting account owner must configure the Space and test it anonymously before linking it from the public portfolio page.

## Acceptance before advertising

Test at least two unfamiliar nonfinancial tickers end to end on the deployed Space. Verify source periods and units, balance checks, DCF calculations, workbook formulas and downloadable files. Test an invalid ticker, a bank, missing data, nonpositive price, repeated same-ticker requests and concurrent requests. Confirm the host rate/storage behavior and the visitor experience in a signed-out browser. The engine does not generate arbitrary-ticker reverse DCF or a sourced qualitative investment memo; the three curated examples remain the memo demonstration.
