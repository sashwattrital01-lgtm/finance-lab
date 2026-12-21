import json
from pathlib import Path

import pytest

from finance_lab import DATA, sample
from finance_lab.debate import TICKERS, debate, filing
from finance_lab.inflation import SERIES, compare, levels, parse, scan
from finance_lab.sources import sec_get


@pytest.mark.parametrize("symbol", TICKERS)
def test_real_debate_replay(symbol):
    record = sample("filings.json")[symbol]
    transcript = sample(symbol + ".json")
    assert transcript["accession"] == record["accession"]
    assert record["previous"] < record["current"] <= record["filed"]
    assert record["accession"] in record["source"]
    assert len(record["facts"]) >= 6
    for fact in record["facts"].values():
        assert fact["pct"] == pytest.approx((fact["after"] / fact["before"] - 1) * 100, abs=0.00501)
    replies = iter(
        [transcript["arguments"]["Bull"], transcript["arguments"]["Bear"], transcript["judge"]]
    )
    prompts = []

    def agent(_provider, _model, prompt, _schema):
        prompts.append(prompt)
        return next(replies)

    assert debate(record, ask=agent) == transcript
    assert len(prompts) == 3
    assert json.dumps(transcript["arguments"]) in prompts[-1]


@pytest.mark.parametrize("support,other", [("F1", "F1"), ("BAD", "F2"), ("F1", "missing")])
def test_rejects_invalid_evidence(support, other):
    def provider(*args):
        return {"support": support, "counterpoint": other, "argument": "Ground this claim."}

    with pytest.raises(ValueError):
        debate(sample("filings.json")["AAPL"], ask=provider)


def test_as_of_never_mixes_restatements_or_quarters():
    def row(year, amount, acc="old", filed="2024-02-02", month=1):
        return {
            "form": "10-K",
            "filed": filed,
            "start": f"{year}-{month:02}-01",
            "end": f"{year}-12-31",
            "accn": acc,
            "val": amount,
        }

    items = [
        row(2022, 100),
        row(2023, 110),
        row(2023, 400, month=10),
        row(2023, 200, "later", "2025-01-10"),
        row(2024, 220, "later", "2025-01-10"),
    ]
    data = {
        "entityName": "Example",
        "cik": 2,
        "facts": {
            "us-gaap": {
                k: {"units": {"USD": items}}
                for k in ["NetIncomeLoss", "Revenues", "OperatingIncomeLoss"]
            }
        },
    }
    old = filing(data, "EX", "2024-02-02")
    assert old["accession"] == "old" and old["facts"]["F1"]["after"] == 110
    assert filing(data, "EX", "2025-02-02")["facts"]["F1"]["before"] == 200
    with pytest.raises(ValueError):
        filing(data, "EX", "2024-01-01")


def test_live_sec_requires_contact(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(ValueError, match="SEC_USER_AGENT"):
        sec_get("https://www.sec.gov/files/company_tickers.json")


def test_laspeyres_uses_base_quantities_and_exact_units():
    result = compare(
        "PEARS  2 x 2.00\nMILK 1L  1.00\nOATS 1LB 5.00",
        "PEARS 9 x 3.00\nMILK 1L 1.00\nOATS 2LB 5.00",
        "2025-01",
        "2026-01",
        {"2025-01": 200, "2026-01": 210},
    )
    assert result["coverage"] == 0.5
    assert result["rate"] == 40
    assert result["cpi"] == pytest.approx(5)
    assert result["missing"] == ["OATS 1LB"] and result["added"] == ["OATS 2LB"]
    assert sum(r["impact_pp"] for r in result["items"]) == pytest.approx(result["rate"])


def test_receipt_totals_duplicates_and_conflicts():
    items, skipped = parse(
        "BREAD 2 @ 1.50 3.00\nBread 1.20 T\nTAX $0.33\nTOTAL 4.53\nMILK 2 x 2.00 7.00\nDiscount -0.20"
    )
    assert list(items) == ["BREAD"]
    assert items["BREAD"][0] == 3 and float(items["BREAD"][1]) == 4.2
    assert len(skipped) == 4


def test_units_ocr_and_missing_index():
    r = compare("COFFEE 120Z 2 xX 1.99", "COFFEE 12OZ 1.99", "2025-09", "2025-10", {})
    assert r["cpi"] is None and r["rate"] == 0


@pytest.mark.parametrize(
    "start,end", [("2025-01", "2024-01"), ("2024-02", "2024-02"), ("2024-00", "2025-01")]
)
def test_invalid_period(start, end):
    with pytest.raises(ValueError):
        compare("A 1.00", "A 1.00", start, end, {})


def test_unmatched_baskets_and_annual_means():
    with pytest.raises(ValueError, match="matching"):
        compare("BREAD 2.00", "EGGS 2.00", "2025-01", "2025-02", {})
    data = [{"year": "2025", "period": period, "value": "200"} for period in ["M01", "M13"]]
    assert levels(
        {"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"seriesID": SERIES, "data": data}]}}
    ) == {"2025-01": 200.0}


@pytest.mark.parametrize("side", ["before", "after"])
def test_receipt_scan_when_installed(side):
    if not Path(".cache/eng.traineddata").is_file():
        pytest.skip("optional Tesseract dictionary")
    pytest.importorskip("tesserocr")
    assert parse(scan((DATA / (side + ".png")).read_bytes())) == parse(sample("receipts.json")[side])
