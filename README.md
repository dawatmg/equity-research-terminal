# Equity Research Terminal

Deterministic annual equity research workbench. All published examples must be evaluated with their evidence and limitations, not as investment recommendations.

Launch: open `standalone.html` directly without installing software, or run `python3 -m http.server 8974` in this directory and open http://127.0.0.1:8974 . The public presentation includes the same engine, curated data and completed examples. The standalone page needs the adjacent examples folder for Excel/PDF downloads.

The browser and batch builder use the same `model.mjs` calculation engine. No hosted AI call, API key, paid data service, or login is required to inspect completed research. Source snapshots and provenance are bundled. Live data refresh is a separate research operation, not a feature of the published demo.

Supported coverage is restricted to curated MSFT, WMT and KO annual datasets after their individual acceptance checks pass. Banks, insurers, precommercial biotech and arbitrary ticker modeling are not supported. Annual statements and dated market references can be from different dates; no TTM representation is made.

Forecast convention: five annual periods, constant editable operating ratios, end-year discounting, no acquisitions, no new finance leases, no investment return or disposals, no forecast buybacks by default, and a disclosed cash-deficit revolver. Current working-capital residuals exclude cash, short-term investments and finance lease borrowings; noncurrent residuals are held flat except amortization. Historical cash flow adjustments include the difference between restricted cash and balance sheet cash. Diluted weighted-average shares are used as a disclosed valuation proxy, not spot fully diluted shares. Stock compensation remains an expense for UFCF, with a noncash addback in CFO and corresponding equity credit. A share-change assumption is independent of buybacks and SBC.

DCF adds cash and short-term investments, deducts debt including finance leases and book noncontrolling/mezzanine equity. Book NCI is a proxy, not a market valuation. Other noncurrent assets remain in the operating enterprise, with no arbitrary excess-asset premium. Terminal FCF retains year-five reinvestment intensity and grows at the terminal rate; inspect terminal dependence and sensitivity carefully. WACC and forecast assumptions are analyst inputs, not market-implied facts. Reverse DCF solves only constant revenue growth holding all other inputs fixed, with an explicit finite bracket and convergence check.

Historical source data is never invented. Missing required inputs and contradictory cash/BS values stop valuation. Accounting checks do not by themselves establish an investable thesis or forecasting accuracy.

Walmart's combined D&A is assigned to the PP&E plus finance-ROU pool as a forecast convention because this dataset does not provide a separate intangible amortization split. Zero separate amortization in this allocation is not an observed absence of amortization. Consolidated SBC expense calibrates a noncash addback proxy; parent/subsidiary awards are not separately modeled and the forecast SBC equity credit is assigned to parent equity. Coca-Cola amortization is derived transparently from total D&A less depreciation.

Trading comparables are not produced. No matched peer estimates, peer share counts and peer market references were verified; unrelated example companies are not treated as comparable businesses. The workbook records this data gap instead of inventing peer multiples. Segment facts inform research but the forecast is consolidated, not a full segment build.

To regenerate the research JSON and terminal data after approved source updates, run `node pipeline.mjs MSFT WMT KO`. The terminal requires no Node installation for ordinary viewing. `tools/data/README.md` documents the optional SEC refresh and curated normalization process. Export regeneration requirements and commands are in `tools/exports/README.md`.
