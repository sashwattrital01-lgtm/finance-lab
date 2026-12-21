import json
import math

import pytest

from finance_lab import sample
from finance_lab.calls import acoustic, outcome, study
from finance_lab.cli import parser, run
from finance_lab.debate import fundamentals
from finance_lab.inflation import compare, scan
from finance_lab.insiders import buyer_totals, radar, screen
from finance_lab.rings import detect, network, read_upload, trace


def command(*args):
    return run(parser().parse_args(list(args)))


@pytest.mark.parametrize(
    "reader, hint", [(scan, "receipt image"), (acoustic, "WAV or FLAC"), (read_upload, "JSON file")]
)
def test_unreadable_uploads_have_actionable_errors(reader, hint):
    with pytest.raises(ValueError, match=hint):
        reader(b"unreadable")


def test_mixed_exact_and_converted_prices_reconcile(tmp_path):
    early, late = tmp_path / "early.txt", tmp_path / "late.txt"
    early.write_text("COFFEE 12OZ 2 x 8.00\nMILK 1L 4.00\nAPPLES 2.00", encoding="utf8")
    late.write_text("COFFEE 10OZ 8.00\nMILK 1L 3.50\nBREAD 4.50", encoding="utf8")
    answer = command(
        "inflation",
        "--before",
        str(early),
        "--after",
        str(late),
        "--start",
        "2024-09",
        "--end",
        "2025-09",
        "--adjust-sizes",
    )
    assert answer["cost_before"] == 20 and answer["cost_after"] == 22.7
    assert answer["coverage"] == pytest.approx(20 / 22)
    assert answer["rate"] == pytest.approx(13.5)
    assert sum(i["impact_pp"] for i in answer["items"]) == pytest.approx(13.5)
    assert answer["missing"] == ["APPLES"] and answer["added"] == ["BREAD"]


def test_margin_is_a_point_change_and_missing_facts_are_never_zero():
    filing = sample("filings.json")["AAPL"]
    values = fundamentals(filing)
    op = values["Operating margin"]
    facts = filing["facts"]
    profit, revenue = [facts[key] for key in op["sources"]]
    assert op["change"] == pytest.approx(
        100 * (profit["after"] / revenue["after"] - profit["before"] / revenue["before"])
    )
    cash = values["Free cash flow"]
    assert cash["after"] == facts["F5"]["after"] - facts["F7"]["after"]
    assert "Free cash flow" not in command("debate", "NVDA")["fundamentals"]
    revenue["before"] = 0
    assert list(fundamentals(filing)) == ["Free cash flow"]


@pytest.mark.parametrize(
    "earlier,later,rate",
    [
        ("12OZ", "10OZ", 20),
        ("1 KG", "500G", 100),
        ("500 ML", "1L", -50),
        ("1LB", "16 OZ", 0),
        ("12CT", "8 CT", 50),
    ],
)
def test_optionally_reprice_same_product_at_earlier_size(earlier, later, rate):
    args = (f"PRODUCT {earlier} 2 x 4.00", f"PRODUCT {later} 7 x 4.00", "2024-01", "2025-01", {})
    with pytest.raises(ValueError, match="No matching"):
        compare(*args)
    out = compare(*args, adjust_sizes=True)
    assert out["rate"] == pytest.approx(rate)
    assert out["cost_before"] == 8
    assert out["coverage"] == 1 and not out["added"] and not out["missing"]
    assert out["items"][0]["impact_pp"] == pytest.approx(rate)
    assert out["items"][0]["shelf_price"] == 4
    assert out["items"][0]["later_item"] == f"PRODUCT {later}"


def test_no_guessing_between_ambiguous_sizes_unrelated_products_or_dimensions():
    result = compare(
        "MILK 1L 2.00\nMILK 2L 3.50\nFLOUR 1KG 1.00\nJUICE 2L 4.00\nOATS 0G 2.00\nRICE 1.00",
        "MILK 500ML 1.50\nFLOUR 1L 3.50\nJUICE RED 1L 2.00\nOATS 5G 1.00\nRICE 1.00",
        "2024-09",
        "2025-09",
        {},
        adjust_sizes=True,
    )
    assert len(result["items"]) == 1 and result["items"][0]["item"] == "RICE"
    assert len(result["added"]) == 4 and len(result["missing"]) == 5


def test_search_and_rank_keep_frozen_trades_and_concentration():
    alerts = radar(sample("purchases.json"), "2026-09-30")
    assert screen(alerts, "  fuller H B ") == screen(alerts, "39368")
    for key, column in [("value", "usd"), ("buyers", "buyers"), ("recent", "disclosed")]:
        ordered = screen(alerts, order=key)
        assert [r[column] for r in ordered] == sorted([r[column] for r in alerts], reverse=True)
    ful = command("insiders", "--search", "ful", "--sort", "buyers")["alerts"][0]
    owners = buyer_totals(ful)
    assert len(owners) == ful["buyers"]
    assert sum(r["transactions"] for r in owners) == len(ful["trades"])
    assert sum(r["share"] for r in owners) == pytest.approx(1)
    assert max(r["last_filed"] for r in owners) == ful["disclosed"]


def test_trace_reconciles_parallel_edges_and_elapsed_time():
    rows = sample("transfers.json")
    rows.append({**rows[0], "id": "other", "usd": 9800})
    graph = network(rows)
    for ring in detect(graph):
        legs = trace(graph, ring)
        assert [leg["id"] for leg in legs] == ring["ids"]
        assert legs[0]["source"] == legs[-1]["target"]
        assert sum(x["difference_usd"] for x in legs) == pytest.approx(ring["sent"] - ring["returned"])
        assert legs[-1]["elapsed_minutes"] == pytest.approx(ring["hours"] * 60)
        assert legs[-1]["retained"] == ring["retained"]
    assert command("rings", "--account", "K13")["largest_path_trace"] == []
    assert command("rings", "--account", "B32")["largest_path_trace"][0]["usd"] == 9600


def test_threshold_groups_cover_ties_equality_missing_and_constant_baseline():
    rows = [{"score": n, "excess_pct": e} for n, e in [(50, 2), (51, -2), (50, 0), (95, None)]]
    result = study(rows, 50)
    assert result["groups"]["Outperform"] == {
        "n": 2,
        "under": 0,
        "over": 1,
        "ties": 1,
        "mean_excess": 1,
    }
    assert result["flagged"] == 1 and result["missing"] == 1
    assert result["extra_matches"] == 1 and result["correct"] == 2
    assert outcome(rows[2], 50)["match"] is False
    assert outcome(rows[-1], 50)["match"] is None
    assert study(rows, 100)["groups"]["Underperform"]["mean_excess"] is None
    assert study(rows, 0)["extra_matches"] == 0
    assert json.dumps(study(rows, 100), allow_nan=False)


@pytest.mark.parametrize("value", [-1, 101, math.nan, math.inf])
def test_invalid_cutoffs_are_rejected(value):
    with pytest.raises(ValueError, match="threshold"):
        study(sample("calls.json"), value)
