import json
from pathlib import Path

from adapter import build


FIXTURE = Path(__file__).resolve().parent / "tests/fixtures/companyfacts_synthetic.json"


class FakeClient:
    def company_tickers(self):
        return {"0": {"cik_str": 1234567, "ticker": "TGT", "title": "Fixture Co"}}

    def submissions(self, cik10):
        return {"sic": "3571", "name": "Fixture Co"}

    def company_facts(self, cik10):
        return json.loads(FIXTURE.read_text())


def test_valid_complete_package(tmp_path):
    r = build("tgt", str(tmp_path), price=50, client=FakeClient())
    assert r["ok"] is True
    assert r["ticker"] == "TGT"
    assert r["view"]["dcf"]["wacc"] is not None
    assert len(r["view"]["three_statement"]["years"]) == 5
    assert Path(tmp_path, r["workbook"]).is_file()
    assert all(abs(y["balance_error"]) < 0.01 for y in r["view"]["three_statement"]["years"])


def test_invalid_and_unknown_block(tmp_path):
    for ticker in ("", "../../../etc/passwd", "NOPE"):
        assert build(ticker, str(tmp_path), price=50, client=FakeClient())["ok"] is False
    assert not list(tmp_path.glob("*.xlsx"))


def test_negative_price_blocks(tmp_path):
    assert build("TGT", str(tmp_path), price=-1, client=FakeClient())["ok"] is False
    assert build("TGT", str(tmp_path), price=float("nan"), client=FakeClient())["ok"] is False


def test_missing_industry_blocks(tmp_path):
    class MissingSic(FakeClient):
        def submissions(self, cik10):
            return {}
    assert build("TGT", str(tmp_path), price=50, client=MissingSic())["ok"] is False
