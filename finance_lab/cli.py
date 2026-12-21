"""Run each project independently. Each command prints machine-readable JSON."""

import argparse
import json
import os
from datetime import date
from pathlib import Path

from . import sample


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="tool", required=True)
    d = commands.add_parser("debate", help="Compare 10-K arguments and the judge's decision")
    d.add_argument("ticker", nargs="?", default="AAPL")
    d.add_argument("--provider", choices=["saved", "ollama", "claude"], default="saved")
    d.add_argument("--model")
    d.add_argument(
        "--edgar", action="store_true", help="Fetch filings instead of using the four snapshots"
    )
    d.add_argument("--as-of", default=date.today().isoformat())
    commands.add_parser("setup-ocr", help="Download and verify the English Tesseract language file")
    m = commands.add_parser("inflation", help="Compare two USD receipt images or text files")
    m.add_argument("--before", type=Path)
    m.add_argument("--after", type=Path)
    m.add_argument("--start", help="Earlier YYYY-MM")
    m.add_argument("--end", help="Later YYYY-MM")
    m.add_argument("--bls", action="store_true")
    m.add_argument("--adjust-sizes", action="store_true", help="Reprice unambiguous package changes")
    i = commands.add_parser("insiders", help="Replay Form 4 purchases or emit only new alerts")
    source = i.add_mutually_exclusive_group()
    source.add_argument(
        "--cik", help="Check an issuer's recent disclosures directly using its numeric SEC CIK"
    )
    source.add_argument(
        "--quarter",
        action="append",
        help="Download SEC quarter such as 2026q3. Repeat for prior quarters.",
    )
    i.add_argument("--as-of")
    i.add_argument("--days", type=int, default=14)
    i.add_argument("--buyers", type=int, default=3)
    i.add_argument("--usd", type=float, default=0)
    i.add_argument("--officers", action="store_true")
    i.add_argument("--search", default="", help="Filter by issuer name, ticker or numeric CIK")
    i.add_argument("--sort", choices=["recent", "value", "buyers"], default="recent")
    i.add_argument(
        "--new", choices=["sqlite", "postgres"], help="Persist alerts and return first sightings only"
    )
    g = commands.add_parser("rings", help="Review chronological loops and synthetic-model rankings")
    g.add_argument("--input", type=Path)
    g.add_argument("--hours", type=float, default=24)
    g.add_argument("--retention", type=float, default=0.85)
    g.add_argument("--max-hops", type=int, default=5)
    g.add_argument("--account", help="Only show paths containing this account ID")
    g.add_argument("--neo4j-case", help="Explicitly write the case to the configured Neo4j graph")
    c = commands.add_parser("calls", help="Study historical calls or analyze a pair of clips")
    c.add_argument("--prepared", type=Path)
    c.add_argument("--answer", type=Path)
    c.add_argument("--transcribe", action="store_true", help="Use Whisper and FinBERT on the answer")
    c.add_argument("--ticker")
    c.add_argument("--date")
    c.add_argument("--threshold", type=float, default=50)
    return p


def run(a):
    if a.tool == "debate":
        from .debate import debate, fetch_filing, fundamentals

        symbol = a.ticker.upper()
        if a.edgar and a.provider == "saved":
            raise ValueError("Live filings require a live debate provider.")
        if not a.edgar and symbol not in sample("filings.json"):
            raise ValueError("Use AAPL, MSFT, NVDA or TSLA, or pass --edgar and --provider.")
        record = fetch_filing(symbol, a.as_of) if a.edgar else sample("filings.json")[symbol]
        if a.provider == "saved":
            result = sample(symbol + ".json")
        else:
            model = a.model or (
                "gemma4:12b" if a.provider == "ollama" else os.environ["ANTHROPIC_MODEL"]
            )
            result = debate(record, a.provider, model)
        return {"filing": record, "fundamentals": fundamentals(record), "debate": result}
    if a.tool == "setup-ocr":
        from .inflation import install_english

        install_english()
        return {"ocr": "English language data verified"}
    if a.tool == "inflation":
        from .inflation import compare, fetch_cpi, scan

        r = sample("receipts.json")
        if any([a.before, a.after, a.start, a.end]):
            if not all([a.before, a.after, a.start, a.end]):
                raise ValueError("Provide both receipt files and both months.")
            for field, path in [("before", a.before), ("after", a.after)]:
                r[field] = (
                    path.read_text(encoding="utf8")
                    if path.suffix == ".txt"
                    else scan(path.read_bytes())
                )
            r.update(start=a.start, end=a.end)
        cpi = fetch_cpi(int(r["start"][:4]), int(r["end"][:4])) if a.bls else sample("cpi.json")
        return compare(r["before"], r["after"], r["start"], r["end"], cpi, adjust_sizes=a.adjust_sizes)
    if a.tool == "insiders":
        from .insiders import download, extract, radar, recent, save_new, screen

        if a.cik:
            rows = recent(a.cik, a.as_of or date.today().isoformat(), a.days)
        elif a.quarter:
            rows = [r for q in a.quarter for r in extract(download(q))]
        else:
            rows = sample("purchases.json")
        results = (
            radar(rows, a.as_of or max(r["filed"] for r in rows), a.days, a.buyers, a.usd, a.officers)
            if rows
            else []
        )
        results = screen(results, a.search, a.sort)
        if a.new:
            results = save_new(results, dsn=os.environ["DATABASE_URL"] if a.new == "postgres" else None)
        return {"count": len(results), "alerts": results}
    if a.tool == "rings":
        from .rings import detect, network, rank, read_upload, to_neo4j, trace

        graph = read_upload(a.input.read_bytes()) if a.input else network(sample("transfers.json"))
        paths = detect(graph, a.hours, a.retention, a.max_hops)
        if a.account:
            paths = [path for path in paths if a.account in path["accounts"]]
        result = {
            "loops": paths,
            "largest_path_trace": trace(graph, paths[0]) if paths else [],
            "synthetic_model_scores": rank(graph),
        }
        if a.neo4j_case:
            result["neo4j_rows"] = to_neo4j(
                graph,
                os.environ["NEO4J_URI"],
                os.environ["NEO4J_USER"],
                os.environ["NEO4J_PASSWORD"],
                a.neo4j_case,
            )
        return result
    from .calls import acoustic, event_prices, score, sentiment, study, transcribe

    if not any([a.prepared, a.answer, a.ticker, a.date, a.transcribe]):
        return study(sample("calls.json"), a.threshold)
    if not (a.prepared and a.answer) or bool(a.ticker) != bool(a.date):
        raise ValueError("Supply both clips. To measure a return include both --date and --ticker.")
    clip = a.answer.read_bytes()
    result = score(acoustic(a.prepared.read_bytes()), acoustic(clip))
    if a.transcribe:
        result["transcript"] = transcribe(clip)
        result["finbert"] = sentiment(result["transcript"])
    if a.ticker:
        result.update(event_prices(a.ticker, a.date), ticker=a.ticker.upper(), date=a.date)
    return result


def main():
    p = parser()
    try:
        print(json.dumps(run(p.parse_args()), indent=2, allow_nan=False))
    except (ValueError, FileNotFoundError, KeyError, ImportError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
