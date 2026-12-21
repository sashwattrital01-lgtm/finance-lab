"""Refresh individual public datasets without silently mixing old debates and new filings."""

import json
from argparse import ArgumentParser
from pathlib import Path

from finance_lab import DATA
from finance_lab.debate import TICKERS, debate, fetch_filing
from finance_lab.inflation import fetch_cpi
from finance_lab.insiders import download, extract


def save(folder, name, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(
        json.dumps(
            data,
            indent=None if name == "purchases.json" else 2,
            separators=(",", ":") if name == "purchases.json" else None,
            sort_keys=name == "cpi.json",
        )
        + "\n",
        encoding="utf-8",
    )


def main():
    p = ArgumentParser()
    p.add_argument("dataset", choices=["filings", "cpi", "purchases"])
    p.add_argument("--output", type=Path, default=Path(".local/refresh"))
    p.add_argument("--quarter", default="2026q3")
    p.add_argument("--as-of", default="2026-12-18")
    p.add_argument("--model", default="gemma4:12b")
    args = p.parse_args()
    if args.dataset == "filings":
        records = {t: fetch_filing(t, args.as_of) for t in TICKERS}
        for ticker, doc in records.items():
            save(args.output, ticker + ".json", debate(doc, model=args.model))
        save(args.output, "filings.json", records)
    elif args.dataset == "purchases":
        save(args.output, "purchases.json", extract(download(args.quarter)))
    else:
        save(args.output, "cpi.json", fetch_cpi(2023, 2026))
    print("Review the resulting snapshot before copying it to", DATA)


if __name__ == "__main__":
    main()
