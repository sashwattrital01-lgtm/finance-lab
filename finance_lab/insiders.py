"""A filing-date replay of single-owner Form 4 purchases with idempotent alerts."""

import json
import math
import re
import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import TypedDict
from zipfile import ZipFile

import pandas as pd
from defusedxml.ElementTree import fromstring

from .sources import sec_get

INDEX = "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets"
COMMON = r"\b(?:common|ordinary|com)\b"
OTHER = "preferred|warrant|option|unit"


def form4(xml, accession, filed, expected_cik):
    """Use one reporting owner to avoid attributing the same trade to every joint filer."""
    root = fromstring(xml)
    issuer = root.findtext("issuer/issuerCik", "").zfill(10)
    owners = root.findall("reportingOwner")
    if root.findtext("documentType") != "4" or issuer != expected_cik or len(owners) != 1:
        return []
    owner = owners[0]

    def flag(name):
        return owner.findtext("reportingOwnerRelationship/" + name, "").lower() in {"1", "true"}

    owner_cik = owner.findtext("reportingOwnerId/rptOwnerCik")
    if not owner_cik or not (flag("isOfficer") or flag("isDirector")):
        return []
    rows = []
    for index, transaction in enumerate(root.findall("nonDerivativeTable/nonDerivativeTransaction")):
        get = transaction.findtext
        title = get("securityTitle/value", "")
        trade = get("transactionDate/value", "")
        if (
            get("transactionCoding/transactionCode") != "P"
            or get("transactionAmounts/transactionAcquiredDisposedCode/value") != "A"
            or get("transactionCoding/equitySwapInvolved", "0").lower() in {"1", "true"}
            or not re.search(COMMON, title, re.I)
            or re.search(OTHER, title, re.I)
            or not trade
            or trade > filed
        ):
            continue
        qty = Decimal(get("transactionAmounts/transactionShares/value") or "0")
        price = Decimal(get("transactionAmounts/transactionPricePerShare/value") or "0")
        if qty <= 0 or price <= 0:
            continue
        rows.append(
            {
                "issuer": issuer,
                "company": root.findtext("issuer/issuerName", ""),
                "symbol": root.findtext("issuer/issuerTradingSymbol", ""),
                "owner": owner_cik.zfill(10),
                "role": "Officer" if flag("isOfficer") else "Director",
                "trade": trade,
                "filed": filed,
                "accession": accession,
                "row": str(index),
                "shares": float(qty),
                "price": float(price),
                "usd": round(float(qty * price), 2),
            }
        )
    return rows


def recent(cik: str, as_of: str, days: int = 30):
    """Fetch original Form 4 disclosures from the SEC's recent submissions array."""
    if not re.fullmatch(r"[0-9]{1,10}", cik) or not 1 <= days <= 90:
        raise ValueError("Use a numeric SEC issuer CIK and a window of up to 90 days.")
    cik = cik.zfill(10)
    start = (date.fromisoformat(as_of) - timedelta(days=days - 1)).isoformat()
    filings = json.loads(sec_get(f"https://data.sec.gov/submissions/CIK{cik}.json"))["filings"]
    block = filings["recent"]
    if filings.get("files") and (not block["filingDate"] or min(block["filingDate"]) > start):
        raise ValueError("This interval is outside the recent SEC feed. Load the quarterly archive.")
    docs = [
        (day, acc, path.rsplit("/", 1)[-1])
        for form, day, acc, path in zip(
            *(block[k] for k in ("form", "filingDate", "accessionNumber", "primaryDocument")),
            strict=True,
        )
        if form == "4" and start <= day <= as_of
    ]
    if len(docs) > 50:
        raise ValueError(
            "More than 50 disclosures in this window. Use a shorter period or quarterly data."
        )
    out = []
    for day, acc, name in docs:
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc) or not re.fullmatch(
            r"[\w.\-]+\.xml", name, re.I
        ):
            raise ValueError("Unsupported SEC document name. Use the quarterly archive.")
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{name}"
        out.extend(form4(sec_get(url), acc, day, cik))
    return out


def download(quarter: str) -> bytes:
    if not re.fullmatch(r"20\d{2}q[1-4]", quarter):
        raise ValueError("Use a quarter such as 2026q3.")
    index = sec_get(INDEX).decode()
    match = re.search(r'href="(/files/[^"]*/' + quarter + r'_form345\.zip)"', index)
    if not match:
        raise ValueError("Quarter not found in the SEC release index.")
    return sec_get("https://www.sec.gov" + match[1])


def extract(blob: bytes):
    """Project only necessary fields before joining. Avoid assigns from multi-owner filings."""
    accession = "ACCESSION_NUMBER"
    with ZipFile(BytesIO(blob)) as z:

        def read(table, cols):
            with z.open(table + ".tsv") as f:
                return pd.read_csv(
                    f,
                    sep="\t",
                    usecols=[accession, *cols.split()],
                    dtype=str,
                    na_filter=False,
                    quoting=3,
                    encoding="utf-8",
                )

        own = read("REPORTINGOWNER", "RPTOWNERCIK RPTOWNER_RELATIONSHIP")
        sub = read("SUBMISSION", "FILING_DATE DOCUMENT_TYPE ISSUERCIK ISSUERNAME ISSUERTRADINGSYMBOL")
        buys = read(
            "NONDERIV_TRANS",
            "NONDERIV_TRANS_SK TRANS_DATE TRANS_CODE TRANS_SHARES TRANS_PRICEPERSHARE TRANS_ACQUIRED_DISP_CD EQUITY_SWAP_INVOLVED SECURITY_TITLE",
        )
    own = own[
        ~own.duplicated(accession, keep=False)
        & own.RPTOWNERCIK.ne("")
        & own.RPTOWNER_RELATIONSHIP.str.contains("Officer|Director", case=False)
    ]
    sub = sub[sub.DOCUMENT_TYPE.eq("4") & sub.ISSUERCIK.ne("")]
    buys = buys[
        buys.TRANS_CODE.eq("P")
        & buys.TRANS_ACQUIRED_DISP_CD.eq("A")
        & buys.EQUITY_SWAP_INVOLVED.eq("0")
        & buys.SECURITY_TITLE.str.contains(COMMON, case=False)
        & ~buys.SECURITY_TITLE.str.contains(OTHER, case=False)
    ]
    joined = buys.merge(own, on=accession, validate="m:1").merge(sub, on=accession, validate="m:1")
    joined = joined.drop_duplicates([accession, "NONDERIV_TRANS_SK"])
    for col in ["FILING_DATE", "TRANS_DATE"]:
        joined[col] = pd.to_datetime(joined[col], format="%d-%b-%Y", errors="coerce").dt.strftime(
            "%Y-%m-%d"
        )
    out = []
    for r in joined.dropna().itertuples(index=False):
        if not r.TRANS_SHARES or not r.TRANS_PRICEPERSHARE or r.TRANS_DATE > r.FILING_DATE:
            continue
        qty, price = Decimal(r.TRANS_SHARES), Decimal(r.TRANS_PRICEPERSHARE)
        if qty <= 0 or price <= 0:
            continue
        out.append(
            dict(
                issuer=r.ISSUERCIK,
                company=r.ISSUERNAME,
                symbol=r.ISSUERTRADINGSYMBOL,
                owner=r.RPTOWNERCIK,
                role="Officer" if "officer" in r.RPTOWNER_RELATIONSHIP.lower() else "Director",
                trade=r.TRANS_DATE,
                filed=r.FILING_DATE,
                accession=r.ACCESSION_NUMBER,
                row=r.NONDERIV_TRANS_SK,
                shares=float(qty),
                price=float(price),
                usd=round(float(qty * price), 2),
            )
        )
    return sorted(out, key=lambda r: (r["filed"], r["issuer"], r["row"]))


def link(row):
    a = row["accession"]
    return f"https://www.sec.gov/Archives/edgar/data/{int(row['issuer'])}/{a.replace('-', '')}/{a}-index.html"


def radar(rows, as_of: str, days=14, minimum=3, dollars=0, officers_only=False):
    """Use an inclusive trading window ending on each disclosure date, restricted to known filings."""
    if not 1 <= days <= 90 or minimum < 2 or dollars < 0 or not math.isfinite(dollars):
        raise ValueError("Invalid cluster thresholds.")
    cutoff = date.fromisoformat(as_of)
    groups = defaultdict(dict)
    for row in rows:
        if officers_only and row["role"] != "Officer":
            continue
        if row["trade"] <= row["filed"] <= cutoff.isoformat():
            groups[row["issuer"]][(row["accession"], row["row"])] = row
    results = []
    for cik, unique in groups.items():
        entries = list(unique.values())
        if len({r["owner"] for r in entries}) < minimum:
            continue
        last_signal = None
        for day in sorted({r["filed"] for r in entries}):
            start = (date.fromisoformat(day) - timedelta(days=days - 1)).isoformat()
            known = [r for r in entries if start <= r["trade"] <= r["filed"] <= day]
            new = [r for r in known if r["filed"] == day]
            owners = len({r["owner"] for r in known})
            amount = round(sum(r["usd"] for r in known), 2)
            if not new or owners < minimum or amount < dollars:
                continue
            # One alert per active episode. The first alert always retains its original evidence.
            if last_signal is not None and (date.fromisoformat(day) - last_signal).days < days:
                continue
            last_signal = date.fromisoformat(day)
            results.append(
                dict(
                    alert_id=f"{cik}/{day}/{days}/{minimum}/{dollars:.2f}/{int(officers_only)}",
                    company=new[0]["company"],
                    symbol=new[0]["symbol"],
                    issuer=cik,
                    disclosed=day,
                    buyers=owners,
                    usd=amount,
                    transactions=len(known),
                    trades=sorted(known, key=lambda r: r["trade"]),
                )
            )
    return sorted(results, key=lambda r: (r["disclosed"], r["usd"]), reverse=True)


def screen(alerts, query="", order="recent"):
    """Filter frozen alerts, never the trades that qualified the issuer."""
    keys = {
        "recent": ("disclosed", "usd"),
        "value": ("usd", "disclosed"),
        "buyers": ("buyers", "usd"),
    }
    if order not in keys:
        raise ValueError("Sort by recent, value or buyers.")
    term = query.strip().casefold()
    matches = [
        a
        for a in alerts
        if not term
        or term in a["company"].casefold()
        or term in a["symbol"].casefold()
        or (term.isascii() and term.isdecimal() and term.zfill(10) == a["issuer"].zfill(10))
    ]
    return sorted(matches, key=lambda a: tuple(a[k] for k in keys[order]), reverse=True)


class BuyerTotal(TypedDict):
    owner: str
    transactions: int
    usd: float
    share: float | None
    last_filed: str


def buyer_totals(alert):
    """Aggregate each owner's trades within the frozen alert, ordered by disclosed value."""
    by_owner = defaultdict(list)
    for trade in alert["trades"]:
        by_owner[trade["owner"]].append(trade)
    totals: list[BuyerTotal] = []
    for owner, trades in by_owner.items():
        amount = round(sum(t["usd"] for t in trades), 2)
        totals.append(
            {
                "owner": owner,
                "transactions": len(trades),
                "usd": amount,
                "share": amount / alert["usd"] if alert["usd"] else None,
                "last_filed": max(t["filed"] for t in trades),
            }
        )
    return sorted(totals, key=lambda r: (-r["usd"], r["owner"]))


def save_new(alerts, database=".local/alerts.sqlite", dsn=None):
    """Return only newly persisted alerts, even across overlapping quarter imports."""
    if dsn is not None:
        if not dsn.strip():
            raise ValueError("Set DATABASE_URL to use PostgreSQL.")
        import psycopg

        conn = psycopg.connect(dsn, connect_timeout=8)
        values = "(%s,%s)"
    else:
        Path(database).parent.mkdir(exist_ok=True, parents=True)
        conn = sqlite3.connect(database)
        values = "(?,?)"
    try:
        with conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS radar_alerts (alert_id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
            )
            added = []
            for alert in alerts:
                cur = conn.execute(
                    "INSERT INTO radar_alerts(alert_id,payload) VALUES "
                    + values
                    + " ON CONFLICT(alert_id) DO NOTHING",
                    (alert["alert_id"], json.dumps(alert)),
                )
                if cur.rowcount:
                    added.append(alert)
        return added
    finally:
        conn.close()
