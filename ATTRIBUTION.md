# Sources, dependencies and attribution

The integrated model, terminal interface, curated pipeline, research templates and export adapter were implemented for this project with AI assistance. No TradingAgents, FinRobot, FinanceToolkit, BIWS or CFI source code or educational workbook was copied into the delivered application.

SEC EDGAR companyfacts and company 10-K filings provide the historical inputs. Per-field source locators, fiscal ends, raw units, accessions and filing dates are retained in the delivered JSON and workbook Sources tabs. Access to SEC data must follow its fair-access guidance and use a genuine identifying contact for refresh requests.

Yahoo Finance chart responses supply attributed, dated analytical price references. They are secondary snapshots, not an independently verified official close or licensed real-time feed. No redistribution license has been obtained and no Yahoo connector or continuous feed is distributed. Refreshing or commercially operating a market-data service requires separately determining applicable provider terms. The project does not claim such rights.

Recovery examined TauricResearch TradingAgents, Apache-2.0; FinRobot, Apache-2.0; FinanceToolkit; and previous user projects. Their existence is distinguished from verified functionality in the recovery inventory. Dawa Capital's deterministic DCF fixture was used as a methodological reference; its unchecked reverse solver was rejected. The new reverse solver has explicit bracket and residual tests.

The workbook generation process uses the host-provided @oai/artifact-tool authoring runtime. The browser terminal has no external runtime dependency. PDF generation uses ReportLab, BSD licensed. Native recalculation verification uses LibreOffice, MPL-2.0/LGPLv3+. Export validation also reads XLSX through a typed Python reader. These tools are used during generation and testing; their libraries and binaries are not bundled or relicensed here.

Provider filings and company names remain attributable to their issuers. This project makes no claim of sponsorship or endorsement.
