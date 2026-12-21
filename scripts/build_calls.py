"""Rebuild the small matched-executive experiment. Keep raw voice data out of Git."""

import argparse
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import requests

from finance_lab import sample
from finance_lab.calls import acoustic, returns, score, sentiment
from finance_lab.sources import market_prices

BASE = "https://huggingface.co/datasets/gmarti/EarningsCallVoice/resolve/60ac0e1227b8124529439bac982e0779b5af4806/"
CACHE = Path(".cache")


def pull(name, sha=None):
    target = CACHE / Path(name).name
    if not target.exists():
        response = requests.get(BASE + name, timeout=60)
        response.raise_for_status()
        if sha and hashlib.sha256(response.content).hexdigest() != sha:
            raise ValueError(f"Unexpected file {name}")
        target.write_bytes(response.content)
    data = target.read_bytes()
    if sha and hashlib.sha256(data).hexdigest() != sha:
        raise ValueError(f"Integrity failure for {name}")
    return data


def main(language):
    CACHE.mkdir(exist_ok=True)
    items = [json.loads(line) for line in pull("metadata.jsonl").decode().splitlines()]
    metadata = {r["item_id"]: r for r in items}
    cache = CACHE / "prices.json"
    prices = json.loads(cache.read_text()) if cache.exists() else {}
    results = []
    for row in sample("calendar.json"):
        info = metadata[row["item_id"]]
        assert info["same_speaker_within_item"] and info["authentic_audio"]
        for part in ["reference", "answer"]:
            clip = pull(info[part + "_audio"], info[part + "_audio_sha256"])
            row[part] = acoustic(clip)
        row["call_id"] = info["call_id"]
        row.update(score(row["reference"], row["answer"]))
        if language:
            row["finbert"] = sentiment(info["answer_text"])
        try:
            d = date.fromisoformat(row["date"])
            for sym in [row["ticker"], "SPY"]:
                if sym not in prices:
                    prices[sym] = market_prices(
                        sym,
                        date(2019, 1, 10) if sym == "SPY" else d,
                        date(2019, 5, 20) if sym == "SPY" else d + timedelta(days=9),
                    )
                    cache.write_text(json.dumps(prices))
            row.update(returns(row["date"], prices[row["ticker"]], prices["SPY"]))
        except Exception as e:
            print("Price pair unavailable", row["ticker"], type(e).__name__)
        print(row["ticker"], row["score"], row.get("excess_pct"), flush=True)
        results.append(row)
    out = Path(".local/refresh")
    out.mkdir(parents=True, exist_ok=True)
    (out / "calls.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print("Review coverage and sentiment before replacing the bundled snapshot.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--finbert", action="store_true")
    main(parser.parse_args().finbert)
