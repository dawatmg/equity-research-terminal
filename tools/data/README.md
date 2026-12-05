# Reproduce the curated SEC financial inputs

These tools reproduce the **2026-12-04 information snapshot** for MSFT, WMT and KO. They are developer/research tooling; the recipient-facing demo needs no installation or API key. The mappings, filing accessions and classification policies were reviewed for these companies and periods. This is not an automatic financial model for arbitrary tickers or future filings.

## Run

From the delivered application folder, with Python 3.10 or newer:

```sh
python -m pip install -r tools/data/requirements.txt
python tools/data/refresh.py --user-agent "Your application name and actual contact email"
```

Replace the quoted contact description with your real SEC-compliant identification. Alternatively supply it in `SEC_USER_AGENT`. No SEC key, financial API subscription or paid service is needed. The command retrieves only public SEC facts and filings. It does not access credentials, publish anything, modify the application dataset, or fetch market data.

By default generated files go into `tools/data/cache/`; select another folder using `--cache`. Network errors stop execution. The scripts do not fill failed responses with fabricated values. If SEC blocks access, retain the delivered verified snapshot and disclose that refresh is unavailable.

To reproduce with previously downloaded files:

```sh
python tools/data/refresh.py --offline --cache tools/data/cache
```

An optional `--seed-from FOLDER` copies the eight required raw files from an existing source folder before processing. Do not use the same folder for `--seed-from` and `--cache`.

## Exact primary raw files

The download manifest is encoded in `refresh.py`. Its required filenames are:

- `MSFT-companyfacts.json`: SEC CIK 0000789019.
- `WMT-companyfacts.json`: SEC CIK 0000104169.
- `KO-companyfacts.json`: SEC CIK 0000021344.
- `MSFT-2026-10K.html`: accession 0001193125-26-323660, FY ending 2026-06-30.
- `MSFT-2025-10K.html`: accession 0000950170-25-100235, FY ending 2025-06-30.
- `WMT-2026-filing.html`: accession 0000104169-26-000055, FY ending 2026-01-31.
- `WMT-2025-10K.html`: accession 0000104169-25-000021, FY ending 2025-01-31.
- `KO-2026-filing.html`: accession 0001628280-26-010047, FY ending 2025-12-31. Filename indicates filing year.

Full filing HTML is downloaded as needed rather than bundled in the project. `retrieval-manifest.json` records URLs, lengths and SHA256 hashes. Public filings and financial facts remain attributed to the issuers/SEC; no third-party financial library code was incorporated into this tooling.

## Processing and checks

1. `normalize.py` selects annual 330–380-day 10-K durations and exact instant dates. It excludes filings after the fixed information date. Values remain unscaled USD and shares; EPS uses USD/share. The most recently filed eligible fact is selected, including restatements.
2. `supplement_msft.py` extracts dimensional lease liabilities directly from complete filings. These lease amounts are absent from the nondimensional companyfacts view. It documents the no-separate-short-term-borrowing classification.
3. `classify_absences.py` records reviewed classification policies. WMT receives no separate investment adjustment when none is separately presented; embedded investments are not asserted absent. KO receives no additional finance-lease adjustment because its mapped debt aggregate includes capital leases. A classification zero is explicitly distinguished from an observed reported zero.
4. `refine_assets.py` retrieves WMT finance-lease ROU assets. For KO, missing intangible amortization is transparently derived as reported D&A less reported depreciation.
5. `reconcile_filings.py` compares selected normalized values against complete-filing inline XBRL facts, with exact nondimensional contexts. The driver also validates seven required debt/investment/stock-compensation fields, their provenance and historical accounting residuals.

Outputs include `{TICKER}-annual.json`, `strict-input-checks.json`, `filing-reconciliation.json` and `retrieval-manifest.json`. The executed baseline produced **63 passing required-input checks** and **121 passing direct filing checks**, with no failures. This verifies historical inputs, not the quality of forecasts or the research judgment. Older balance-sheet dates absent from a latest filing are not labeled directly reconciled by that latest filing.

The refresh writes into its cache only. Review the generated inputs against the existing application data, preserve narrative/source annotations, and run the application, accounting, valuation, export and presentation tests before promoting a changed dataset. Passing retrieval alone is insufficient.

## Boundaries requiring review

- Fiscal dates and mappings are curated: MSFT latest FY2026-06-30, WMT FY2026-01-31, KO FY2025-12-31. A changed period requires review, not silent continuation.
- WMT total D&A combines PPE, finance-lease assets and intangible amortization. A separate finite-intangible split was unavailable. Any forecast charging combined D&A to PPE plus finance ROU is a disclosed simplification. Do not infer goodwill amortization.
- KO's separate finance-lease adjustment is zero to avoid duplicating its reported debt aggregate, not because leases are proven absent.
- Commercial paper cannot be universally treated as debt: MSFT also holds commercial paper investments. KO loans/notes payable already includes its commercial paper borrowings.
- Cash equivalents, restricted cash and short-term investments are separate concepts. Preserve the model's stated bridge policy.
- The first, fourth historical year is retained for context; the curated forecast seed uses the last three. Supplemental policy completeness is tested for those last three only.
- Market references and qualitative research are deliberately not refreshed by this financial-input command. Yahoo snapshots are attributed timestamped references; no licensed market-data feed or redistribution-rights claim is made. An independent official Nasdaq price lookup returned HTTP403. Use an explicitly dated manually supplied price if needed.
- This does not implement a point-in-time backtest database: latest eligible restatements are used as of the fixed snapshot date.
