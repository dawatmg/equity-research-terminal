# Project distribution package

## What to send

Send the public terminal link with the Microsoft two-page memo. Keep the Excel workbook available behind the project link or attach it when requested. The recipient needs no account, API key or software installation to inspect the browser demonstration. Editing the Excel workbook requires a spreadsheet application.

Representative files: [Microsoft investment memo](examples/MSFT-Investment-Memo.pdf) and [Microsoft financial model](examples/MSFT-Financial-Model.xlsx). [Open the guided walkthrough](demo.html).

## Paragraph for existing cold-email templates

I recently built an equity research workbench that connects SEC annual statements to an editable three-statement forecast, DCF and reverse DCF. You can inspect Microsoft, Walmart and Coca-Cola examples in the browser, change operating assumptions, and download the formula-linked Excel models and investment memos. I built it to make the financial reasoning and source evidence easy to challenge, and I would welcome the opportunity to discuss the work with your investment team.

## CV description

Built an equity research workbench with SEC statement normalization, integrated five-year forecasts, DCF/reverse DCF, sensitivity analysis and formula-linked Excel/PDF exports; tested three established businesses with independent accounting checks and spreadsheet recalculation.

## 30-second explanation

I wanted an investment professional to see the reasoning behind a valuation rather than just a target price. This workbench starts with sourced SEC annual data, connects the income statement, balance sheet and cash flow forecast, and asks what revenue growth would justify a dated market reference. You can change the assumptions and inspect the Excel formulas. Microsoft, Walmart and Coca-Cola expose different investment and working-capital needs. The research also states what the model leaves unresolved.

## Technical investment interview explanation

The most useful design choice was separating source data from assumptions and calculations. The SEC input records retain annual period ends, reporting units, filing dates, concept names and accessions. A four-period input provides opening cash context for three displayed historical years. The same deterministic JavaScript engine runs the published terminal and the batch research pipeline.

Revenue, gross margin and EBIT margin drive the income statement. Current operating asset and liability ratios determine working capital. Cash capex and depreciation roll the fixed-asset base; amortization reduces other noncurrent assets. Net income flows into equity. Stock compensation has a noncash CFO addback and an equity credit, while remaining an expense in unlevered FCF. Debt movements and distributions flow through financing cash flow. An explicit revolver covers negative cash, with interest charged on opening debt. Consolidated and parent net income are distinguished for minority earnings and EPS.

The DCF discounts five annual unlevered cash flows at year-end, then applies a perpetual-growth terminal value. Cash and short-term investments are added and borrowing, existing finance leases and a book minority-interest proxy are deducted. Weighted-average diluted shares are a disclosed valuation proxy. Reverse DCF solves constant five-year revenue growth under fixed margins, tax, reinvestment and discount assumptions. It rejects unbracketed targets and checks the achieved price residual rather than treating iteration completion as convergence.

I tested the accounting identities separately from the implementation, recalculated valuation independently, mutated inputs, and recalculated exported workbooks in LibreOffice. The recovery audit also found prior work that should not be reused: an empty model repository, a workbook with header-offset formula errors and a reverse solver that silently accepted unreachable prices. Third-party research frameworks were evaluated but are not presented as my original implementation.

The main limitations are deliberate and visible. This is curated annual coverage rather than a live feed or an arbitrary-company model. Forecasts omit acquisitions and new finance leases. Walmart's combined D&A is allocated to the PP&E/finance-ROU pool because the source dataset does not support a separate intangible split. Minority interests use book value in the bridge. The terminal retains year-five reinvestment intensity, so terminal dependence must be inspected. The research does not claim an information advantage or force a buy/sell recommendation.

## Authorship and scope

Dawa Tamang is a Fordham MS in Finance graduate with experience in data analysis and business operations. Development, research synthesis and testing were AI-assisted. The public project distinguishes reused ideas, newly implemented calculations, source data and limitations. It contains no investment performance record, client claim or fabricated endorsement.

No outreach messages have been sent by this project.
