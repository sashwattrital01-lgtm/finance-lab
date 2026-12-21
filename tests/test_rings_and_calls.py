import io
import json
from datetime import date, timedelta

import numpy as np
import pytest
import soundfile as sf

from finance_lab import sample
from finance_lab.calls import acoustic, returns, score, study
from finance_lab.rings import detect, graphviz, network, rank, read_upload


def test_only_chronological_loops_are_found():
    g = network(sample("transfers.json"))
    loops = detect(g)
    assert [r["ids"] for r in loops] == [["X101", "X102", "X103"], ["X104", "X105", "X106", "X107"]]
    assert len(detect(g, max_hops=3)) == 1
    assert len(detect(g, hours=1.5)) == 1
    assert detect(g, hours=1) == []
    assert detect(g, retention=0.98) == []
    assert "A18" in graphviz(g, loops[0]) and "M12" not in graphviz(g, loops[0])
    # The three K accounts have a directed cycle but no chronological return.
    assert not any("K11" in r["accounts"] for r in detect(g, retention=0.4, hours=72))


def test_no_cross_time_or_parallel_edge_deduplication():
    rows = [r for r in sample("transfers.json") if r["id"] in {"X101", "X102", "X103"}]
    rows[0]["time"] = "2025-03-04T09:00:00+02:00"
    rows.append({**rows[0], "id": "parallel"})
    assert len(detect(network(rows))) == 2
    rows[1]["time"] = rows[0]["time"]
    assert not detect(network(rows))


@pytest.mark.parametrize(
    "correction",
    [
        {"target": "A18"},
        {"time": "2024-01-02T03:21:10"},
        {"usd": -4},
        {"source": "a -> b"},
        {"usd": float("nan")},
        {"usd": 0.001},
        {"id": None},
    ],
)
def test_malformed_transfer_is_rejected(correction):
    x = sample("transfers.json")[0]
    with pytest.raises(ValueError):
        network([{**x, **correction}])


def test_repeat_transfer_and_input_length():
    x = sample("transfers.json")[0]
    with pytest.raises(ValueError):
        read_upload(json.dumps([x, x]).encode())
    with pytest.raises(ValueError):
        read_upload(b"x" * 2000001)


def test_exported_graph_weights_are_id_independent():
    rows = sample("transfers.json")
    base = rank(network(rows))
    renamed = [dict(r, source="z" + r["source"], target="z" + r["target"]) for r in reversed(rows)]
    other = rank(network(renamed))
    assert all(
        0 <= value <= 1 and value == pytest.approx(other["z" + k], abs=1e-6)
        for k, value in base.items()
    )
    assert len(base) == 20


def wav(freq, seconds=4):
    buf = io.BytesIO()
    ts = np.arange(int(16000 * seconds)) / 16000
    sf.write(buf, 0.6 * np.sin(2 * np.pi * ts * freq), 16000, format="WAV")
    return buf.getvalue()


def test_pitch_change_and_equal_baseline():
    low = acoustic(wav(160))
    high = acoustic(wav(240))
    assert low["median_hz"] == pytest.approx(160, abs=2)
    assert score(low, low)["score"] == 50
    assert score(low, high)["pitch_st"] == pytest.approx(7.02, abs=0.15)
    assert score(high, low)["score"] < 50


def test_silence_and_short_recordings():
    with pytest.raises(ValueError):
        acoustic(wav(0))
    with pytest.raises(ValueError):
        acoustic(wav(180, seconds=1))


def test_market_sessions_do_not_shift_when_stock_has_a_gap():
    friday = date(2025, 1, 3)
    dates = [(friday + timedelta(days=i)).isoformat() for i in [0, 3, 4]]
    stock = dict(zip(dates, [100, 105, 90], strict=True))
    spy = dict(zip(dates, [200, 202, 201], strict=True))
    result = returns(dates[0], stock, spy)
    assert result["excess_pct"] == 4 and result["next_session"] == dates[1]
    del stock[dates[1]]
    with pytest.raises(ValueError):
        returns(dates[0], stock, spy)


def test_price_information_cannot_enter_delivery_features():
    rows = sample("calls.json")
    assert len(rows) == 15
    for r in rows:
        assert r["score"] == score(r["reference"], r["answer"])["score"]
        assert sum(r["finbert"].values()) == pytest.approx(1, abs=0.00002)
        if r.get("next_session"):
            assert r["date"] < r["next_session"]
            assert r["stock_pct"] - r["spy_pct"] == pytest.approx(r["excess_pct"], abs=0.00011)
    baseline = study(rows)
    assert (baseline["n"], baseline["missing"], baseline["flagged"], baseline["correct"]) == (
        14,
        1,
        1,
        9,
    )
    assert study(rows, 100)["mean_flagged"] is None
    assert study(rows, 0)["flagged"] == 14
    with pytest.raises(ValueError):
        study([{"score": 42}])
