"""Excel writer — a *live model*, not a report.

Every computed cell holds a formula string (``=Comps!H5/Comps!J5``), never a
precomputed number. Change one input and the whole model recalculates in
Excel. The only literals in the book are labelled inputs (blue) and figures
pulled straight from filings (blue, on the Data sheet, each carrying a cell
comment with its XBRL tag / accession / filing date — the audit trail).

Font grammar (industry standard):
    blue  = hardcoded input or assumption
    black = formula computed on the same sheet
    green = formula that links to another sheet

Number formats: currency shown in $ millions with thousands separators,
multiples as ``0.0"x"``, percentages ``0.0%``, negatives in red parentheses.

openpyxl does not evaluate formulas, so the file opens with cached values of
0 until Excel/LibreOffice recalculates on first open. That is expected and
is what makes the model "live".
"""

from __future__ import annotations

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from .comps import CompsModel, PeerData
from .dcf import HORIZONS, MAX_YEARS, SENSITIVITY_HORIZON

# -- fonts -------------------------------------------------------------------
BLUE = Font(color="0000FF")                    # inputs / assumptions
GREEN = Font(color="008000")                   # cross-sheet links
BLACK = Font(color="000000")                   # same-sheet formulas
HEADER = Font(bold=True)
TITLE = Font(bold=True, size=13)
MISSING = Font(color="FF0000", italic=True)    # flagged missing input

# -- number formats (negatives -> red parentheses, accounting convention) ----
FMT_MM = '#,##0.0,,;[Red](#,##0.0,,)'          # $ in millions
FMT_MULT = '0.0"x";[Red](0.0"x")'
FMT_PCT = '0.0%;[Red](0.0%)'
FMT_PRICE = '#,##0.00'                          # per-share $, not scaled
FMT_SHARES = '#,##0'                            # full share count, not scaled

# EV-bridge components pulled from the Data sheet, in build order.
# (concept, label, sign in EV) — sign feeds the EV formula in Comps.
_EV_BRIDGE = [
    ("total_debt", "(+) Total debt", +1),
    ("preferred_stock", "(+) Preferred", +1),
    ("noncontrolling_interest", "(+) NCI", +1),
    ("cash", "(-) Cash", -1),
    ("short_term_investments", "(-) ST investments", -1),
]
# preferred / NCI absent legitimately means zero (company has none).
_ASSUME_ZERO = {"preferred_stock", "noncontrolling_interest"}


# Extra balance-sheet concepts the 3-statement model links to (beyond the
# comps set), written onto the Data sheet only when a model is requested.
EXTRA_MODEL_CONCEPTS = [
    "accounts_receivable", "inventory", "accounts_payable",
    "current_assets", "current_liabilities", "total_assets",
    "current_debt", "equity",
]


class CompsWorkbook:
    def __init__(self, model: CompsModel, dcf=None, three_stmt=None, calendarize=False):
        self.model = model
        self.dcf = dcf                              # DcfAssumptions | None (target)
        self.three_stmt = three_stmt                # ThreeStmtAssumptions | None (target)
        self.calendarize = calendarize              # align LTM to a common reference date
        self.calendar_cell: dict[tuple[str, str], str] = {}  # (ticker, concept) -> calendarized cell
        self.wb = Workbook()
        # address registries filled while writing Inputs/Data, consumed downstream
        self.price_cell: dict[str, str] = {}
        self.shares_cell: dict[str, str] = {}
        self.sti_toggle_cell: str = ""
        self.data_cell: dict[tuple[str, str], str] = {}
        self.dcf_in: dict[str, str] = {}            # assumption name -> "Inputs!Bxx"
        self.dcf_ref: dict[str, str] = {}           # key DCF-sheet coords for sensitivity
        self.ts_in: dict[str, str] = {}             # 3-statement assumption cells

    # -- low-level cell helper ----------------------------------------------
    @staticmethod
    def _put(ws, row, col, value, *, font=None, fmt=None, comment=None, align=None):
        cell = ws.cell(row=row, column=col, value=value)
        if font:
            cell.font = font
        if fmt:
            cell.number_format = fmt
        if comment:
            cell.comment = Comment(comment, "edgarval")
        if align:
            cell.alignment = Alignment(horizontal=align)
        return cell

    # -- build ---------------------------------------------------------------
    def build(self):
        self.wb.remove(self.wb.active)              # drop default sheet
        if self.three_stmt is not None:
            # the interest->debt->cash->interest loop needs iterative calc
            self.wb.calculation.iterate = True
            self.wb.calculation.iterateCount = 100
            self.wb.calculation.iterateDelta = 1e-6
            self.wb.calculation.fullCalcOnLoad = True
        self._write_inputs()
        self._write_data()
        if self.calendarize:
            self._write_calendar()
        if self.model.peers:
            self._write_comps()
        if self.dcf is not None:
            self._write_dcf()
            self._write_sensitivity()
        if self.three_stmt is not None:
            self._write_model()
        return self.wb

    def _data_concepts(self):
        from .comps import COMPS_CONCEPTS
        concepts = list(COMPS_CONCEPTS)
        if self.three_stmt is not None:
            for c in EXTRA_MODEL_CONCEPTS:
                if c not in concepts:
                    concepts.append(c)
        return concepts

    def save(self, path):
        self.build().save(path)

    # -- Inputs sheet --------------------------------------------------------
    def _write_inputs(self):
        ws = self.wb.create_sheet("Inputs")
        ws.column_dimensions["A"].width = 40
        for c in "BCD":
            ws.column_dimensions[c].width = 18

        self._put(ws, 1, 1, "Inputs — assumptions (blue cells are yours to edit)", font=TITLE)

        # EV toggle
        self._put(ws, 3, 1, "Subtract short-term investments in EV? (1 = yes, 0 = no)")
        tcell = self._put(ws, 3, 2, 1 if self.model.subtract_sti else 0, font=BLUE)
        self.sti_toggle_cell = f"Inputs!{tcell.coordinate}"

        # per-company market inputs
        self._put(ws, 5, 1, "Company", font=HEADER)
        self._put(ws, 5, 2, "Share price ($)", font=HEADER)
        self._put(ws, 5, 3, "Diluted shares", font=HEADER)
        self._put(ws, 5, 4, "Source of share count", font=HEADER)

        r = 6
        for co in self.model.companies:
            self._put(ws, r, 1, co.ticker)
            price = self._put(ws, r, 2, co.price, font=BLUE, fmt=FMT_PRICE)
            if co.price is None:
                price.comment = Comment("Enter current share price", "edgarval")
                price.font = MISSING
            shares_row = co.row("cover_page_shares")
            shares_val = shares_row.value if shares_row else None
            shares = self._put(ws, r, 3, shares_val, font=BLUE, fmt=FMT_SHARES)
            src = "EDGAR cover page" if shares_val else "ENTER MANUALLY"
            self._put(ws, r, 4, src, font=None if shares_val else MISSING)
            if shares_val is None:
                shares.comment = Comment("Cover-page share count not found; enter manually", "edgarval")
            self.price_cell[co.ticker] = f"Inputs!{price.coordinate}"
            self.shares_cell[co.ticker] = f"Inputs!{shares.coordinate}"
            r += 1

        nxt = r + 2
        if self.dcf is not None:
            nxt = self._write_dcf_inputs(ws, nxt) + 2
        if self.three_stmt is not None:
            self._write_three_stmt_inputs(ws, nxt)

    def _write_three_stmt_inputs(self, ws, start):
        """3-statement assumptions — self-contained editable block."""
        a = self.three_stmt
        self._put(ws, start, 1, "3-statement model assumptions (blue = edit)", font=HEADER)
        rows = [
            ("ts_growth", "Revenue growth (per year)", a.growth, FMT_PCT),
            ("ts_ebit_margin", "EBIT margin  [LTM]", a.ebit_margin, FMT_PCT),
            ("ts_tax_rate", "Tax rate  [LTM effective]", a.tax_rate, FMT_PCT),
            ("ts_da_pct", "D&A % of revenue  [LTM]", a.da_pct, FMT_PCT),
            ("ts_capex_pct", "CapEx % of revenue  [LTM]", a.capex_pct, FMT_PCT),
            ("ts_ar_pct", "Accounts receivable % of revenue  [LTM]", a.ar_pct, FMT_PCT),
            ("ts_inv_pct", "Inventory % of revenue  [LTM]", a.inv_pct, FMT_PCT),
            ("ts_ap_pct", "Accounts payable % of revenue  [LTM]", a.ap_pct, FMT_PCT),
            ("ts_cost_of_debt", "Interest rate on debt", a.cost_of_debt, FMT_PCT),
            ("ts_cash_yield", "Interest rate on cash", a.cash_yield, FMT_PCT),
            ("ts_payout", "Dividend payout ratio", a.payout, FMT_PCT),
            ("ts_min_cash", "Minimum cash balance ($)", a.min_cash, FMT_MM),
        ]
        r = start + 1
        for key, label, val, fmt in rows:
            self._put(ws, r, 1, label)
            cell = self._put(ws, r, 2, val, font=BLUE, fmt=fmt)
            self.ts_in[key] = f"Inputs!{cell.coordinate}"
            r += 1
        if a.warnings:
            self._put(ws, r + 1, 1, "3-statement seed warnings:", font=MISSING)
            for i, w in enumerate(a.warnings):
                self._put(ws, r + 2 + i, 1, f"• {w}", font=MISSING)
        return r

    def _write_dcf_inputs(self, ws, start):
        """DCF assumptions — every one a labelled, editable blue cell."""
        a = self.dcf
        self._put(ws, start, 1, "DCF assumptions (blue = edit; seeded from LTM where noted)", font=HEADER)
        # (key, label, value, format)  -- order is display order
        rows = [
            ("growth", "Revenue growth (per year)", a.growth, FMT_PCT),
            ("ebit_margin", "EBIT margin  [LTM]", a.ebit_margin, FMT_PCT),
            ("tax_rate", "Tax rate  [LTM effective]", a.tax_rate, FMT_PCT),
            ("da_pct", "D&A % of revenue  [LTM]", a.da_pct, FMT_PCT),
            ("capex_pct", "CapEx % of revenue  [LTM]", a.capex_pct, FMT_PCT),
            ("nwc_pct", "Net working capital % of revenue  [LTM]", a.nwc_pct, FMT_PCT),
            ("rf", "Risk-free rate", a.rf, FMT_PCT),
            ("erp", "Equity risk premium", a.erp, FMT_PCT),
            ("beta", "Beta", a.beta, "0.00"),
            ("cost_of_debt", "Pre-tax cost of debt", a.cost_of_debt, FMT_PCT),
            ("terminal_g", "Terminal growth rate (g)", a.terminal_g, FMT_PCT),
            ("exit_multiple", "Exit EV/EBITDA multiple", a.exit_multiple, FMT_MULT),
            ("midyear", "Mid-year convention? (1 = yes, 0 = no)", 1 if a.midyear else 0, "0"),
            ("wacc_step", "Sensitivity: WACC step", 0.01, FMT_PCT),
            ("g_step", "Sensitivity: growth step", 0.005, FMT_PCT),
            ("mult_step", "Sensitivity: exit-multiple step", 1.0, FMT_MULT),
        ]
        r = start + 1
        for key, label, val, fmt in rows:
            self._put(ws, r, 1, label)
            cell = self._put(ws, r, 2, val, font=BLUE, fmt=fmt)
            self.dcf_in[key] = f"Inputs!{cell.coordinate}"
            r += 1
        if a.warnings:
            self._put(ws, r + 1, 1, "Seed warnings:", font=MISSING)
            for i, w in enumerate(a.warnings):
                self._put(ws, r + 2 + i, 1, f"• {w}", font=MISSING)
            r += 2 + len(a.warnings)
        return r

    # -- Data sheet ----------------------------------------------------------
    def _write_data(self):
        ws = self.wb.create_sheet("Data")
        widths = {"A": 12, "B": 22, "C": 16, "D": 8, "E": 12,
                  "F": 46, "G": 22, "H": 12, "I": 9, "J": 11}
        for col, w in widths.items():
            ws.column_dimensions[col].width = w

        self._put(ws, 1, 1, "Data — figures pulled from filings ($ in millions; hover for audit trail)", font=TITLE)
        headers = ["Company", "Line item", "Value", "Unit", "Period end",
                   "XBRL tag", "Accession", "Filed", "Derived", "Confidence"]
        for j, h in enumerate(headers, start=1):
            self._put(ws, 2, j, h, font=HEADER)

        r = 3
        for co in self.model.companies:
            for concept in self._data_concepts():
                if concept == "cover_page_shares":
                    continue  # share count lives on Inputs
                row = co.row(concept)
                value, tag, accn, filed, derived, conf, period = self._resolve_data(concept, row)
                unit = row.unit if row else "USD"
                is_currency = unit == "USD"
                fmt = FMT_MM if is_currency else FMT_SHARES

                self._put(ws, r, 1, co.ticker)
                self._put(ws, r, 2, concept)
                comment = self._audit_comment(concept, row, value)
                vcell = self._put(ws, r, 3, value, font=(BLUE if value is not None else MISSING),
                                  fmt=fmt, comment=comment)
                self._put(ws, r, 4, unit)
                self._put(ws, r, 5, period)
                self._put(ws, r, 6, tag)
                self._put(ws, r, 7, accn)
                self._put(ws, r, 8, filed)
                self._put(ws, r, 9, "Y" if derived else "")
                self._put(ws, r, 10, conf)
                self.data_cell[(co.ticker, concept)] = f"Data!{vcell.coordinate}"
                r += 1

    def _resolve_data(self, concept, row):
        if row is not None and row.value is not None:
            return row.value, row.tag or "", row.accn, row.filed, row.derived, row.confidence, row.period_end
        if concept in _ASSUME_ZERO:
            return 0, "", "n/a", "", False, "assumed", ""
        return None, "", "", "", False, "MISSING", ""

    def _audit_comment(self, concept, row, value):
        if row is not None and row.value is not None:
            parts = [f"tag: {row.tag}", f"accession: {row.accn}", f"filed: {row.filed}",
                     f"method: {row.method}"]
            if row.note:
                parts.append(f"note: {row.note}")
            return "\n".join(parts)
        if concept in _ASSUME_ZERO:
            return "not reported → assumed 0 (company has none)"
        return "MISSING — no usable value found in filings; verify before relying on this row"

    # -- Comps sheet ---------------------------------------------------------
    def _write_comps(self):
        ws = self.wb.create_sheet("Comps")
        ws.column_dimensions["A"].width = 22
        for j in range(2, 15):
            ws.column_dimensions[get_column_letter(j)].width = 14

        self._put(ws, 1, 1, "Comparable company analysis (LTM; $ in millions)", font=TITLE)

        cols = ["Company", "Equity value", "(+) Debt", "(+) Pref", "(+) NCI",
                "(-) Cash", "(-) ST inv", "Enterprise value",
                "LTM Revenue", "LTM EBITDA", "LTM Net income",
                "EV / Revenue", "EV / EBITDA", "P / E"]
        for j, h in enumerate(cols, start=1):
            self._put(ws, 2, j, h, font=HEADER, align="center")
        # column indices
        C = {name: i + 1 for i, name in enumerate(cols)}

        first_peer_row = None
        last_peer_row = None
        target_row = None

        r = 3
        for co in self.model.companies:
            is_target = co is self.model.target
            self._write_comps_row(ws, r, co, C, label_suffix=" (target)" if is_target else "")
            if is_target:
                target_row = r
            else:
                first_peer_row = first_peer_row or r
                last_peer_row = r
            r += 1

        # summary statistics over the PEER rows only (exclude the target)
        stats_start = r + 1
        self._write_stats(ws, stats_start, C, first_peer_row, last_peer_row)

        # implied valuation of the target from peer medians
        self._write_implied(ws, stats_start + 6, C, target_row, stats_start)

    def _write_comps_row(self, ws, r, co: PeerData, C, label_suffix=""):
        t = co.ticker
        self._put(ws, r, C["Company"], f"{t}{label_suffix}")

        price = self.price_cell[t]
        shares = self.shares_cell[t]
        # Equity value = price * shares -> links to Inputs (green)
        eq = self._put(ws, r, C["Equity value"], f"={price}*{shares}", font=GREEN, fmt=FMT_MM)

        # EV bridge components -> link to Data (green)
        for concept, label, _sign in _EV_BRIDGE:
            col = {"total_debt": "(+) Debt", "preferred_stock": "(+) Pref",
                   "noncontrolling_interest": "(+) NCI", "cash": "(-) Cash",
                   "short_term_investments": "(-) ST inv"}[concept]
            ref = self.data_cell[(t, concept)]
            if concept == "short_term_investments":
                # gated by the Inputs toggle so it stays a live switch
                self._put(ws, r, C[col], f"={self.sti_toggle_cell}*{ref}", font=GREEN, fmt=FMT_MM)
            else:
                self._put(ws, r, C[col], f"={ref}", font=GREEN, fmt=FMT_MM)

        # LTM figures -> link to Data, or to the calendarized cell if enabled
        for concept, col in [("revenue", "LTM Revenue"), ("ebitda", "LTM EBITDA"),
                             ("net_income", "LTM Net income")]:
            self._put(ws, r, C[col], f"={self._ltm_ref(t, concept)}", font=GREEN, fmt=FMT_MM)

        # Enterprise value = equity + debt + pref + nci - cash - sti (same sheet -> black).
        # The (-) Cash / (-) ST inv columns hold the amounts as positive links to
        # Data; the subtraction happens here, so the bridge reads correctly.
        def cell(colname):
            return f"{get_column_letter(C[colname])}{r}"
        self._put(
            ws, r, C["Enterprise value"],
            f"={cell('Equity value')}+{cell('(+) Debt')}+{cell('(+) Pref')}"
            f"+{cell('(+) NCI')}-{cell('(-) Cash')}-{cell('(-) ST inv')}",
            font=BLACK, fmt=FMT_MM,
        )

        # Multiples (same sheet -> black)
        self._put(ws, r, C["EV / Revenue"], f"={cell('Enterprise value')}/{cell('LTM Revenue')}",
                  font=BLACK, fmt=FMT_MULT)
        self._put(ws, r, C["EV / EBITDA"], f"={cell('Enterprise value')}/{cell('LTM EBITDA')}",
                  font=BLACK, fmt=FMT_MULT)
        # P/E = equity value / net income  (= price / EPS)
        self._put(ws, r, C["P / E"], f"={cell('Equity value')}/{cell('LTM Net income')}",
                  font=BLACK, fmt=FMT_MULT)

    def _write_stats(self, ws, start, C, first_peer_row, last_peer_row):
        self._put(ws, start - 1, 1, "Peer statistics", font=HEADER)
        mult_cols = ["EV / Revenue", "EV / EBITDA", "P / E"]
        stats = [
            ("Min", "MIN({rng})"),
            ("25th pctile", "QUARTILE({rng},1)"),
            ("Median", "MEDIAN({rng})"),
            ("75th pctile", "QUARTILE({rng},3)"),
            ("Max", "MAX({rng})"),
        ]
        self._stats_rows = {}
        for i, (label, formula) in enumerate(stats):
            r = start + i
            self._put(ws, r, 1, label, font=HEADER)
            for col in mult_cols:
                letter = get_column_letter(C[col])
                rng = f"{letter}{first_peer_row}:{letter}{last_peer_row}"
                self._put(ws, r, C[col], "=" + formula.format(rng=rng), font=BLACK, fmt=FMT_MULT)
            if label == "Median":
                self._median_row = r

    def _write_implied(self, ws, start, C, target_row, stats_start):
        t = self.model.target.ticker
        self._put(ws, start - 1, 1, f"Implied valuation of {t} at peer median multiples", font=HEADER)

        median_r = self._median_row
        ev_ebitda_med = f"{get_column_letter(C['EV / EBITDA'])}{median_r}"
        ev_rev_med = f"{get_column_letter(C['EV / Revenue'])}{median_r}"
        # target LTM figures on the Comps target row (same sheet -> black)
        tgt_ebitda = f"{get_column_letter(C['LTM EBITDA'])}{target_row}"
        tgt_rev = f"{get_column_letter(C['LTM Revenue'])}{target_row}"
        tgt_debt = f"{get_column_letter(C['(+) Debt'])}{target_row}"
        tgt_pref = f"{get_column_letter(C['(+) Pref'])}{target_row}"
        tgt_nci = f"{get_column_letter(C['(+) NCI'])}{target_row}"
        tgt_cash = f"{get_column_letter(C['(-) Cash'])}{target_row}"
        tgt_sti = f"{get_column_letter(C['(-) ST inv'])}{target_row}"
        shares = self.shares_cell[t]

        self._put(ws, start, 1, "Method", font=HEADER)
        self._put(ws, start, 2, "Implied EV", font=HEADER)
        self._put(ws, start, 3, "Implied equity", font=HEADER)
        self._put(ws, start, 4, "Implied price / share", font=HEADER)

        # EV/EBITDA method
        r = start + 1
        self._put(ws, r, 1, "Median EV/EBITDA")
        ev_cell = self._put(ws, r, 2, f"={ev_ebitda_med}*{tgt_ebitda}", font=BLACK, fmt=FMT_MM)
        # reverse the EV bridge: equity = EV - debt - pref - nci + cash + sti
        eqf = (f"={get_column_letter(2)}{r}-{tgt_debt}-{tgt_pref}-{tgt_nci}"
               f"+{tgt_cash}+{tgt_sti}")
        self._put(ws, r, 3, eqf, font=BLACK, fmt=FMT_MM)
        self._put(ws, r, 4, f"=C{r}/{shares}", font=GREEN, fmt=FMT_PRICE)

        # EV/Revenue method
        r += 1
        self._put(ws, r, 1, "Median EV/Revenue")
        self._put(ws, r, 2, f"={ev_rev_med}*{tgt_rev}", font=BLACK, fmt=FMT_MM)
        self._put(ws, r, 3, f"=B{r}-{tgt_debt}-{tgt_pref}-{tgt_nci}+{tgt_cash}+{tgt_sti}",
                  font=BLACK, fmt=FMT_MM)
        self._put(ws, r, 4, f"=C{r}/{shares}", font=GREEN, fmt=FMT_PRICE)


    def _ltm_ref(self, ticker, concept):
        """Comps LTM source: the calendarized cell if calendarization is on
        and available for this concept, else the raw Data cell."""
        if self.calendarize and (ticker, concept) in self.calendar_cell:
            return self.calendar_cell[(ticker, concept)]
        return self.data_cell[(ticker, concept)]

    # -- Calendar sheet (calendarization to a common reference date) ---------
    def _write_calendar(self):
        from datetime import date as _date
        ws = self.wb.create_sheet("Calendar")
        ws.column_dimensions["A"].width = 14
        ws.column_dimensions["B"].width = 16
        for c in "CDEFG":
            ws.column_dimensions[c].width = 15
        DATEFMT = "yyyy-mm-dd"

        self._put(ws, 1, 1, "Calendarization — align LTM flows to a common reference date", font=TITLE)
        self._put(ws, 2, 1, "Reference date", font=HEADER)

        # collect each company's LTM end dates to seed the reference date
        def _ltm_end(peer, concept):
            r = peer.row(concept)
            if r and r.period_end:
                try:
                    return _date.fromisoformat(r.period_end)
                except ValueError:
                    return None
            return None

        all_ends = [e for co in self.model.companies for c in ("revenue", "ebitda", "net_income")
                    if (e := _ltm_end(co, c))]
        ref = max(all_ends) if all_ends else None
        ref_cell = self._put(ws, 2, 2, ref, font=BLUE, fmt=DATEFMT)
        ref_cell.comment = Comment("Every LTM below is rolled to this date at its latest-quarter run-rate.",
                                   "edgarval")
        REF = f"$B$2"

        hdr = ["Company", "Metric", "Raw LTM", "LTM end", "Latest qtr", "Qtr days", "Calendarized"]
        for j, h in enumerate(hdr, start=1):
            self._put(ws, 4, j, h, font=HEADER)

        r = 5
        for co in self.model.companies:
            t = co.ticker
            for concept, label in [("revenue", "Revenue"), ("ebitda", "EBITDA"),
                                   ("net_income", "Net income")]:
                qval, qdays = self._quarter_for(co, concept)
                end = _ltm_end(co, concept)
                self._put(ws, r, 1, t)
                self._put(ws, r, 2, label)
                self._put(ws, r, 3, f"={self.data_cell[(t, concept)]}", font=GREEN, fmt=FMT_MM)
                self._put(ws, r, 4, end, font=BLUE, fmt=DATEFMT)
                qv_cell = self._put(ws, r, 5, qval, font=BLUE, fmt=FMT_MM)
                self._put(ws, r, 6, qdays, font=BLUE, fmt="0")
                if qval is not None and qdays and end is not None:
                    # calendarized = raw + (qtr/qtr_days) * (ref_date - ltm_end)
                    formula = f"=C{r}+(E{r}/F{r})*({REF}-D{r})"
                else:
                    formula = f"=C{r}"          # no quarter run-rate -> unadjusted
                    self._put(ws, r, 7, formula, font=BLACK, fmt=FMT_MM,
                              comment="no standalone quarter available; LTM left unadjusted")
                    self.calendar_cell[(t, concept)] = f"Calendar!G{r}"
                    r += 1
                    continue
                self._put(ws, r, 7, formula, font=BLACK, fmt=FMT_MM)
                self.calendar_cell[(t, concept)] = f"Calendar!G{r}"
                r += 1

    def _quarter_for(self, peer, concept):
        """Return (quarter_value, quarter_days) for a flow concept. EBITDA has
        no direct quarter fact, so it's operating income + D&A for the quarter."""
        if concept == "ebitda":
            qoi = peer.quarters.get("operating_income")
            qda = peer.quarters.get("dep_amort")
            if qoi is None or qda is None:
                return None, None
            return qoi.value + qda.value, qoi.days
        q = peer.quarters.get(concept)
        return (q.value, q.days) if q is not None else (None, None)

    # -- DCF sheet -----------------------------------------------------------
    def _write_dcf(self):
        ws = self.wb.create_sheet("DCF")
        ws.column_dimensions["A"].width = 34
        for j in range(2, 13):
            ws.column_dimensions[get_column_letter(j)].width = 13
        t = self.model.target.ticker
        I = self.dcf_in  # Inputs cell refs

        self._put(ws, 1, 1, f"Discounted cash flow — {t} ($ in millions)", font=TITLE)

        # ---- WACC build (col B) -------------------------------------------
        self._put(ws, 3, 1, "WACC build", font=HEADER)
        self._put(ws, 4, 1, "Risk-free rate")
        self._put(ws, 4, 2, f"={I['rf']}", font=GREEN, fmt=FMT_PCT)
        self._put(ws, 5, 1, "Beta")
        self._put(ws, 5, 2, f"={I['beta']}", font=GREEN, fmt="0.00")
        self._put(ws, 6, 1, "Equity risk premium")
        self._put(ws, 6, 2, f"={I['erp']}", font=GREEN, fmt=FMT_PCT)
        self._put(ws, 7, 1, "Cost of equity  (rf + β·ERP)")
        self._put(ws, 7, 2, "=B4+B5*B6", font=BLACK, fmt=FMT_PCT)
        self._put(ws, 8, 1, "Market value of equity (E)")
        self._put(ws, 8, 2, f"={self.price_cell[t]}*{self.shares_cell[t]}", font=GREEN, fmt=FMT_MM)
        self._put(ws, 9, 1, "Total debt (D)")
        self._put(ws, 9, 2, f"={self.data_cell[(t, 'total_debt')]}", font=GREEN, fmt=FMT_MM)
        self._put(ws, 10, 1, "Weight of equity  E/(D+E)")
        self._put(ws, 10, 2, "=B8/(B8+B9)", font=BLACK, fmt=FMT_PCT)
        self._put(ws, 11, 1, "Weight of debt  D/(D+E)")
        self._put(ws, 11, 2, "=B9/(B8+B9)", font=BLACK, fmt=FMT_PCT)
        self._put(ws, 12, 1, "Pre-tax cost of debt")
        self._put(ws, 12, 2, f"={I['cost_of_debt']}", font=GREEN, fmt=FMT_PCT)
        self._put(ws, 13, 1, "Tax rate")
        self._put(ws, 13, 2, f"={I['tax_rate']}", font=GREEN, fmt=FMT_PCT)
        self._put(ws, 14, 1, "WACC", font=HEADER)
        self._put(ws, 14, 2, "=B10*B7+B11*B12*(1-B13)", font=BLACK, fmt=FMT_PCT)
        WACC = "$B$14"
        # net debt for the EV -> equity bridge (reuses the comps bridge shape)
        d = lambda c: self.data_cell[(t, c)]
        self._put(ws, 15, 1, "Net debt  (debt+pref+NCI−cash−toggle·STI)")
        self._put(ws, 15, 2,
                  f"={d('total_debt')}+{d('preferred_stock')}+{d('noncontrolling_interest')}"
                  f"-{d('cash')}-{self.sti_toggle_cell}*{d('short_term_investments')}",
                  font=GREEN, fmt=FMT_MM)
        NETDEBT = "$B$15"

        # ---- projection ----------------------------------------------------
        yr = 18
        cols = list(range(3, 3 + MAX_YEARS))   # C..L  -> years 1..10
        first, last = cols[0], cols[-1]
        L = get_column_letter
        self._put(ws, yr, 1, "Projection", font=HEADER)
        self._put(ws, yr, 2, "LTM base", font=HEADER)
        for i, c in enumerate(cols, start=1):
            self._put(ws, yr, c, i, font=HEADER, align="center")   # year index 1..10

        rev, ebit, nopat, da, capex, nwc, dnwc, ufcf, df, pv, ebitda = range(19, 30)
        self._put(ws, rev, 1, "Revenue")
        self._put(ws, rev, 2, f"={self.data_cell[(t, 'revenue')]}", font=GREEN, fmt=FMT_MM)
        for c in cols:
            prev = L(c - 1)
            self._put(ws, rev, c, f"={prev}{rev}*(1+{I['growth']})", font=GREEN, fmt=FMT_MM)
        self._put(ws, ebit, 1, "EBIT")
        self._put(ws, nopat, 1, "EBIT × (1 − tax)")
        self._put(ws, da, 1, "(+) D&A")
        self._put(ws, capex, 1, "(−) CapEx")
        self._put(ws, nwc, 1, "Net working capital")
        self._put(ws, nwc, 2, f"={self.data_cell[(t, 'revenue')]}*{I['nwc_pct']}", font=GREEN, fmt=FMT_MM)
        self._put(ws, dnwc, 1, "(−) Δ NWC")
        self._put(ws, ufcf, 1, "Unlevered FCF", font=HEADER)
        self._put(ws, df, 1, "Discount factor")
        self._put(ws, pv, 1, "PV of UFCF")
        self._put(ws, ebitda, 1, "EBITDA")
        for c in cols:
            cl = L(c)
            self._put(ws, ebit, c, f"={cl}{rev}*{I['ebit_margin']}", font=GREEN, fmt=FMT_MM)
            self._put(ws, nopat, c, f"={cl}{ebit}*(1-{I['tax_rate']})", font=GREEN, fmt=FMT_MM)
            self._put(ws, da, c, f"={cl}{rev}*{I['da_pct']}", font=GREEN, fmt=FMT_MM)
            self._put(ws, capex, c, f"={cl}{rev}*{I['capex_pct']}", font=GREEN, fmt=FMT_MM)
            self._put(ws, nwc, c, f"={cl}{rev}*{I['nwc_pct']}", font=GREEN, fmt=FMT_MM)
            self._put(ws, dnwc, c, f"={cl}{nwc}-{L(c - 1)}{nwc}", font=BLACK, fmt=FMT_MM)
            self._put(ws, ufcf, c, f"={cl}{nopat}+{cl}{da}-{cl}{capex}-{cl}{dnwc}", font=BLACK, fmt=FMT_MM)
            self._put(ws, df, c, f"=1/(1+{WACC})^({cl}{yr}-0.5*{I['midyear']})", font=GREEN, fmt="0.000")
            self._put(ws, pv, c, f"={cl}{ufcf}*{cl}{df}", font=BLACK, fmt=FMT_MM)
            self._put(ws, ebitda, c, f"={cl}{ebit}+{cl}{da}", font=BLACK, fmt=FMT_MM)

        # remember key coords for the sensitivity sheet
        self.dcf_ref = {"wacc": "B14", "netdebt": "B15", "ufcf_row": ufcf,
                        "ebitda_row": ebitda, "year_row": yr, "pv_row": pv,
                        "first_col": first}

        # ---- valuation: 3 horizons × 2 terminal methods --------------------
        hr = 32
        heads = ["Horizon (yrs)", "PV explicit", "EV (perpetuity)", "Implied px (perp)",
                 "Implied exit ×", "EV (exit)", "Implied px (exit)", "Implied g (exit)"]
        for j, h in enumerate(heads, start=1):
            self._put(ws, hr, j, h, font=HEADER, align="center")
        g = I["terminal_g"]; xm = I["exit_multiple"]; sh = self.shares_cell[t]
        for k, H in enumerate(HORIZONS):
            r = hr + 1 + k
            hcol = L(2 + H)                      # column of year H
            ufcfH, ebitdaH = f"{hcol}{ufcf}", f"{hcol}{ebitda}"
            tv_p = f"{ufcfH}*(1+{g})/({WACC}-{g})"
            tv_e = f"{ebitdaH}*{xm}"
            self._put(ws, r, 1, H, align="center")
            self._put(ws, r, 2, f"=SUM(C{pv}:{hcol}{pv})", font=BLACK, fmt=FMT_MM)
            self._put(ws, r, 3, f"=B{r}+({tv_p})/(1+{WACC})^{H}", font=GREEN, fmt=FMT_MM)
            self._put(ws, r, 4, f"=(C{r}-{NETDEBT})/{sh}", font=GREEN, fmt=FMT_PRICE)
            self._put(ws, r, 5, f"=({tv_p})/{ebitdaH}", font=BLACK, fmt=FMT_MULT)
            self._put(ws, r, 6, f"=B{r}+({tv_e})/(1+{WACC})^{H}", font=GREEN, fmt=FMT_MM)
            self._put(ws, r, 7, f"=(F{r}-{NETDEBT})/{sh}", font=GREEN, fmt=FMT_PRICE)
            self._put(ws, r, 8, f"=({WACC}*({tv_e})-{ufcfH})/(({tv_e})+{ufcfH})", font=BLACK, fmt=FMT_PCT)

        # implied-price range across all 6 estimates
        last_r = hr + len(HORIZONS)
        rng = f"D{hr + 1}:D{last_r},G{hr + 1}:G{last_r}"
        base = last_r + 2
        for i, (label, fn) in enumerate([("Min implied price", "MIN"),
                                         ("Mean implied price", "AVERAGE"),
                                         ("Max implied price", "MAX")]):
            self._put(ws, base + i, 1, label, font=HEADER)
            self._put(ws, base + i, 2, f"={fn}({rng})", font=BLACK, fmt=FMT_PRICE)

    # -- Sensitivity sheet ---------------------------------------------------
    def _write_sensitivity(self):
        ws = self.wb.create_sheet("Sensitivity")
        ws.column_dimensions["A"].width = 16
        for j in range(2, 8):
            ws.column_dimensions[get_column_letter(j)].width = 13
        t = self.model.target.ticker
        R = self.dcf_ref
        I = self.dcf_in
        L = get_column_letter

        H = SENSITIVITY_HORIZON
        hcol = L(R["first_col"] + H - 1)         # column of year H on DCF
        ufcf_rng = f"DCF!$C${R['ufcf_row']}:${hcol}${R['ufcf_row']}"
        year_rng = f"DCF!$C${R['year_row']}:${hcol}${R['year_row']}"
        ufcfH = f"DCF!${hcol}${R['ufcf_row']}"
        ebitdaH = f"DCF!${hcol}${R['ebitda_row']}"
        NET = f"DCF!${R['netdebt'][0]}${R['netdebt'][1:]}"   # DCF!$B$15
        SH = self.shares_cell[t]
        MID = I["midyear"]
        WACC0 = f"DCF!${R['wacc'][0]}${R['wacc'][1:]}"       # DCF!$B$14

        # PV of the (fixed) UFCF stream at an arbitrary WACC W, as a formula.
        def pv_explicit(W):
            return f"SUMPRODUCT({ufcf_rng},1/((1+{W})^({year_rng}-0.5*{MID})))"

        self._put(ws, 1, 1, f"Sensitivity — implied share price ({H}-yr horizon)", font=TITLE)

        # ---- Grid A: perpetuity growth (rows = g, cols = WACC) ------------
        self._put(ws, 3, 1, "Perpetuity growth", font=HEADER)
        self._put(ws, 4, 1, "g ＼ WACC", font=HEADER, align="center")
        wacc_hdr_row = 4
        for j in range(5):                       # 5 WACC columns, offsets -2..2
            col = 2 + j
            self._put(ws, wacc_hdr_row, col, f"={WACC0}+({j - 2})*{I['wacc_step']}",
                      font=GREEN, fmt=FMT_PCT, align="center")
        for i in range(5):                       # 5 g rows
            row = 5 + i
            gcell = f"$A{row}"
            self._put(ws, row, 1, f"={I['terminal_g']}+({i - 2})*{I['g_step']}", font=GREEN, fmt=FMT_PCT)
            for j in range(5):
                col = 2 + j
                W = f"{L(col)}${wacc_hdr_row}"
                tv = f"{ufcfH}*(1+{gcell})/({W}-{gcell})"
                self._put(ws, row, col,
                          f"=(({pv_explicit(W)})+({tv})/((1+{W})^{H})-{NET})/{SH}",
                          font=GREEN, fmt=FMT_PRICE)

        # ---- Grid B: exit multiple (rows = multiple, cols = WACC) ----------
        base = 12
        self._put(ws, base, 1, "Exit EV/EBITDA multiple", font=HEADER)
        self._put(ws, base + 1, 1, "× ＼ WACC", font=HEADER, align="center")
        wrow = base + 1
        for j in range(5):
            col = 2 + j
            self._put(ws, wrow, col, f"={WACC0}+({j - 2})*{I['wacc_step']}",
                      font=GREEN, fmt=FMT_PCT, align="center")
        for i in range(5):
            row = base + 2 + i
            mcell = f"$A{row}"
            self._put(ws, row, 1, f"={I['exit_multiple']}+({i - 2})*{I['mult_step']}", font=GREEN, fmt=FMT_MULT)
            for j in range(5):
                col = 2 + j
                W = f"{L(col)}${wrow}"
                tv = f"{ebitdaH}*{mcell}"
                self._put(ws, row, col,
                          f"=(({pv_explicit(W)})+({tv})/((1+{W})^{H})-{NET})/{SH}",
                          font=GREEN, fmt=FMT_PRICE)


    # -- Model sheet (linked 3-statement, iterative calc) --------------------
    def _write_model(self):
        ws = self.wb.create_sheet("Model")
        ws.column_dimensions["A"].width = 34
        for j in range(2, 9):
            ws.column_dimensions[get_column_letter(j)].width = 13
        t = self.model.target.ticker
        a = self.three_stmt
        I = self.ts_in
        d = lambda c: self.data_cell[(t, c)]
        L = get_column_letter
        MM = FMT_MM

        self._put(ws, 1, 1, f"Linked 3-statement model — {t} ($mm; iterative calc on)", font=TITLE)
        self._put(ws, 2, 1, "Interest is charged on average debt/cash → circular → Excel iterates to solve.",
                  font=MISSING)

        # row map
        RN = dict(year=3, rev=4, ebit=5, intexp=6, intinc=7, pretax=8, tax=9,
                  ni=10, div=11, da=12, dnwc=13, cfo=14, cfi=15, cashbefore=16,
                  revdraw=17, cff=18, dcash=19, cash=20, sti=21, ar=22, inv=23,
                  otherca=24, ppe=25, ta=26, ap=28, othercl=29, debt=30,
                  revolver=31, otherncl=32, equity=33, tle=34, check=35)

        labels = {
            "year": "Year", "rev": "Revenue", "ebit": "EBIT",
            "intexp": "(−) Interest expense", "intinc": "(+) Interest income",
            "pretax": "Pretax income", "tax": "(−) Taxes", "ni": "Net income",
            "div": "(−) Dividends", "da": "(+) D&A", "dnwc": "(−) Δ NWC",
            "cfo": "Cash from operations", "cfi": "(−) CapEx (CFI)",
            "cashbefore": "Cash before revolver", "revdraw": "Revolver draw/(repay)",
            "cff": "Cash from financing", "dcash": "Net change in cash",
            "cash": "Cash", "sti": "Short-term investments", "ar": "Accounts receivable",
            "inv": "Inventory", "otherca": "Other current assets",
            "ppe": "Non-current assets (PP&E)", "ta": "Total assets",
            "ap": "Accounts payable", "othercl": "Other current liabilities",
            "debt": "Debt (term + revolver)", "revolver": "  — of which revolver",
            "otherncl": "Other non-current liabilities", "equity": "Equity",
            "tle": "Total liabilities + equity", "check": "Balance check (A − L−E)",
        }
        # section banners
        self._put(ws, RN["rev"] - 0, 1, labels["rev"])
        for key, r in RN.items():
            self._put(ws, r, 1, labels[key], font=(HEADER if key in ("ni", "ta", "tle") else None))
        self._put(ws, RN["year"], 2, "Opening", font=HEADER)

        years = a.years
        cols = list(range(3, 3 + years))
        for i, c in enumerate(cols, start=1):
            self._put(ws, RN["year"], c, i, font=HEADER, align="center")

        # ---- opening balance sheet (column B), all linking to Data ----------
        B = 2
        self._put(ws, RN["rev"], B, f"={d('revenue')}", font=GREEN, fmt=MM)
        self._put(ws, RN["cash"], B, f"={d('cash')}", font=GREEN, fmt=MM)
        self._put(ws, RN["sti"], B, f"={d('short_term_investments')}", font=GREEN, fmt=MM)
        self._put(ws, RN["ar"], B, f"={d('accounts_receivable')}", font=GREEN, fmt=MM)
        self._put(ws, RN["inv"], B, f"={d('inventory')}", font=GREEN, fmt=MM)
        self._put(ws, RN["otherca"], B,
                  f"={d('current_assets')}-B{RN['cash']}-B{RN['sti']}-B{RN['ar']}-B{RN['inv']}",
                  font=GREEN, fmt=MM)
        self._put(ws, RN["ppe"], B, f"={d('total_assets')}-{d('current_assets')}", font=GREEN, fmt=MM)
        self._put(ws, RN["ta"], B,
                  f"=B{RN['cash']}+B{RN['sti']}+B{RN['ar']}+B{RN['inv']}+B{RN['otherca']}+B{RN['ppe']}",
                  font=BLACK, fmt=MM)
        self._put(ws, RN["ap"], B, f"={d('accounts_payable')}", font=GREEN, fmt=MM)
        self._put(ws, RN["othercl"], B,
                  f"={d('current_liabilities')}-B{RN['ap']}-{d('current_debt')}", font=GREEN, fmt=MM)
        self._put(ws, RN["debt"], B, f"={d('total_debt')}", font=GREEN, fmt=MM)
        self._put(ws, RN["revolver"], B, 0, font=BLUE, fmt=MM)
        self._put(ws, RN["equity"], B, f"={d('equity')}", font=GREEN, fmt=MM)
        # balancing plug so the opening sheet ties exactly
        self._put(ws, RN["otherncl"], B,
                  f"=B{RN['ta']}-(B{RN['ap']}+B{RN['othercl']}+B{RN['debt']}+B{RN['equity']})",
                  font=BLACK, fmt=MM)
        self._put(ws, RN["tle"], B,
                  f"=B{RN['ap']}+B{RN['othercl']}+B{RN['debt']}+B{RN['otherncl']}+B{RN['equity']}",
                  font=BLACK, fmt=MM)
        self._put(ws, RN["check"], B, f"=B{RN['ta']}-B{RN['tle']}", font=BLACK, fmt=MM)

        # ---- projection columns (the circular block) ------------------------
        for c in cols:
            cur, prev = L(c), L(c - 1)

            def put(key, formula, font=GREEN, fmt=MM):
                self._put(ws, RN[key], c, formula, font=font, fmt=fmt)

            # income statement
            put("rev", f"={prev}{RN['rev']}*(1+{I['ts_growth']})")
            put("ebit", f"={cur}{RN['rev']}*{I['ts_ebit_margin']}")
            put("intexp", f"={I['ts_cost_of_debt']}*({prev}{RN['debt']}+{cur}{RN['debt']})/2")
            put("intinc", f"={I['ts_cash_yield']}*({prev}{RN['cash']}+{cur}{RN['cash']})/2")
            put("pretax", f"={cur}{RN['ebit']}-{cur}{RN['intexp']}+{cur}{RN['intinc']}", font=BLACK)
            put("tax", f"={I['ts_tax_rate']}*{cur}{RN['pretax']}")
            put("ni", f"={cur}{RN['pretax']}-{cur}{RN['tax']}", font=BLACK)
            put("div", f"={I['ts_payout']}*MAX({cur}{RN['ni']},0)")
            # cash flow
            put("da", f"={cur}{RN['rev']}*{I['ts_da_pct']}")
            put("dnwc", f"=({cur}{RN['ar']}-{prev}{RN['ar']})+({cur}{RN['inv']}-{prev}{RN['inv']})"
                        f"-({cur}{RN['ap']}-{prev}{RN['ap']})", font=BLACK)
            put("cfo", f"={cur}{RN['ni']}+{cur}{RN['da']}-{cur}{RN['dnwc']}", font=BLACK)
            put("cfi", f"=-{cur}{RN['rev']}*{I['ts_capex_pct']}")
            put("cashbefore", f"={prev}{RN['cash']}+{cur}{RN['cfo']}+{cur}{RN['cfi']}-{cur}{RN['div']}", font=BLACK)
            put("revdraw", f"=IF({cur}{RN['cashbefore']}<{I['ts_min_cash']},"
                           f"{I['ts_min_cash']}-{cur}{RN['cashbefore']},"
                           f"-MIN({prev}{RN['revolver']},{cur}{RN['cashbefore']}-{I['ts_min_cash']}))")
            put("cff", f"=-{cur}{RN['div']}+{cur}{RN['revdraw']}", font=BLACK)
            put("dcash", f"={cur}{RN['cfo']}+{cur}{RN['cfi']}+{cur}{RN['cff']}", font=BLACK)
            # balance sheet
            put("cash", f"={prev}{RN['cash']}+{cur}{RN['dcash']}", font=BLACK)
            put("sti", f"=$B${RN['sti']}", font=BLACK)
            put("ar", f"={cur}{RN['rev']}*{I['ts_ar_pct']}")
            put("inv", f"={cur}{RN['rev']}*{I['ts_inv_pct']}")
            put("otherca", f"=$B${RN['otherca']}", font=BLACK)
            put("ppe", f"={prev}{RN['ppe']}-{cur}{RN['cfi']}-{cur}{RN['da']}", font=BLACK)
            put("ta", f"={cur}{RN['cash']}+{cur}{RN['sti']}+{cur}{RN['ar']}+{cur}{RN['inv']}"
                      f"+{cur}{RN['otherca']}+{cur}{RN['ppe']}", font=BLACK)
            put("ap", f"={cur}{RN['rev']}*{I['ts_ap_pct']}")
            put("othercl", f"=$B${RN['othercl']}", font=BLACK)
            put("revolver", f"={prev}{RN['revolver']}+{cur}{RN['revdraw']}", font=BLACK)
            put("debt", f"=$B${RN['debt']}+{cur}{RN['revolver']}", font=BLACK)
            put("otherncl", f"=$B${RN['otherncl']}", font=BLACK)
            put("equity", f"={prev}{RN['equity']}+{cur}{RN['ni']}-{cur}{RN['div']}", font=BLACK)
            put("tle", f"={cur}{RN['ap']}+{cur}{RN['othercl']}+{cur}{RN['debt']}"
                       f"+{cur}{RN['otherncl']}+{cur}{RN['equity']}", font=BLACK)
            put("check", f"={cur}{RN['ta']}-{cur}{RN['tle']}", font=BLACK)


def write_comps_workbook(model: CompsModel, path, dcf=None, three_stmt=None,
                         calendarize=False) -> None:
    CompsWorkbook(model, dcf=dcf, three_stmt=three_stmt, calendarize=calendarize).save(path)
