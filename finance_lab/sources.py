"""Explicit public data requests. No network calls on import or when reading examples."""

import math
import os
import re
import time
from datetime import date, timedelta
from threading import Lock

import requests

_lock = Lock()
_last_sec = 0.0


def sec_get(url: str) -> bytes:
    global _last_sec
    ua = os.getenv("SEC_USER_AGENT", "").strip()
    if "@" not in ua:
        raise ValueError(
            "Set SEC_USER_AGENT to your research name and contact email for EDGAR requests."
        )
    if not url.startswith(("https://www.sec.gov/", "https://data.sec.gov/")):
        raise ValueError("Only SEC hosts are supported.")
    with _lock:
        time.sleep(max(0, 0.3 - (time.monotonic() - _last_sec)))
        _last_sec = time.monotonic()
        response = requests.get(url, headers={"User-Agent": ua}, timeout=45)
    response.raise_for_status()
    return response.content


def market_prices(symbol: str, start: date, end: date) -> dict[str, float]:
    """Daily adjusted closes by exchange session. End is inclusive."""
    import yfinance as yf

    symbol = symbol.upper().strip()
    if not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", symbol) or start > end:
        raise ValueError("Enter a valid equity symbol and inclusive date interval.")
    prices = yf.Ticker(symbol).history(
        start=start.isoformat(),
        end=(end + timedelta(days=1)).isoformat(),
        auto_adjust=True,
        actions=False,
        raise_errors=True,
        timeout=15,
    )
    result = {
        dt.date().isoformat(): float(v)
        for dt, v in prices["Close"].items()
        if math.isfinite(v) and v > 0
    }
    if not result:
        raise ValueError(f"No adjusted closes returned for {symbol}.")
    return result
