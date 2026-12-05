# Professional build contract

Goal: anonymous visitor enters a supported US operating-company ticker and an explicit share-price reference, receives SEC-sourced annual financials, linked five-year statements, DCF and a downloadable formula workbook. The response must fail clearly when evidence or accounting checks are insufficient.

Roles: engine owner implements the upstream MIT code adapter and does not certify its own results; hosting owner provides a free public runtime and external visitor test; independent auditor rejects unsupported tickers, invalid prices, missing periods, spreadsheet errors, misleading claims and stale download links. The coordinator resolves findings in code and runs the final end-to-end acceptance.

Required tests: two unfamiliar live nonfinancial tickers; invalid and bank tickers; source date and unit checks; forecast balance and cash reconciliation; price mutation through valuation; native workbook recalculation and formula errors; anonymous public browser run and download; rate/concurrency/output isolation; source attribution. A failed critical test blocks a public any-ticker claim.

Current state: upstream 123 fixture tests and five integration tests pass. Live SEC requests and public deployment remain unverified until a real identifying SEC contact is configured privately and a Python host is authenticated. The existing three-company static portfolio is a separate, working example gallery.
