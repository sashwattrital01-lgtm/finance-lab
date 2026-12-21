"""Receipt review, matched-item price index and BLS food-at-home comparison."""

import hashlib
import io
import re
import shutil
import subprocess
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import requests
from PIL import Image, ImageOps

SERIES = "CUUR0000SAF11"
TESS_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata"
TESS_HASH = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
TESS_DIR = Path(".cache")
EXCLUDE = re.compile(
    r"^(?:(?:sub\s*)?total|sales tax|tax|cash|change|visa|mastercard|credit|balance|amount due|debit|discount|coupon|savings?|payment|tip|tender)\b",
    re.IGNORECASE,
)
PRICE = r"\$?(\d{1,6}[.]\d{2})"
ITEM = re.compile(
    r"^(.+?)\s+(?:(\d{1,4}(?:\.\d{1,3})?)\s*(X{1,2}|@|×)\s*)?"
    + PRICE
    + r"(?:\s+"
    + PRICE
    + r")?(?:\s+[TFNX])?$",
    re.IGNORECASE,
)


def install_english():
    data = requests.get(TESS_URL, timeout=45)
    data.raise_for_status()
    if hashlib.sha256(data.content).hexdigest() != TESS_HASH:
        raise ValueError("Unexpected Tesseract dictionary. Verify the source before updating.")
    TESS_DIR.mkdir(exist_ok=True)
    (TESS_DIR / "eng.traineddata").write_bytes(data.content)


def scan(image: bytes) -> str:
    """Process one local receipt image in memory. Do not transmit it or cache it globally."""
    try:
        with Image.open(io.BytesIO(image)) as im:
            if im.width * im.height > 16_000_000:
                raise ValueError("Use an image under 16 megapixels.")
            gray = ImageOps.autocontrast(ImageOps.exif_transpose(im).convert("L"))
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError(
            "Choose a readable receipt image under 16 megapixels, or enter the items manually."
        ) from exc
    if gray.width < 900:
        gray = gray.resize((gray.width * 2, gray.height * 2))
    if (TESS_DIR / "eng.traineddata").is_file():
        from tesserocr import PSM, PyTessBaseAPI

        with PyTessBaseAPI(path=str(TESS_DIR.resolve()), lang="eng", psm=PSM.SINGLE_BLOCK) as api:
            api.SetImage(gray)
            return api.GetUTF8Text()
    if exe := shutil.which("tesseract"):
        buf = io.BytesIO()
        gray.save(buf, format="PNG")
        return subprocess.run(
            [exe, "stdin", "stdout", "-l", "eng", "--psm", "6"],
            input=buf.getvalue(),
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout.decode("utf8")
    raise ValueError("Set up OCR with the ocr extra and run python -m finance_lab.cli setup-ocr.")


def parse(text: str):
    """Parse USD lines. Leave ambiguous totals, coupons and bad multiplications for review."""
    if len(text) > 50000:
        raise ValueError("Limit each receipt to 50,000 characters.")
    items = defaultdict(lambda: [Decimal(0), Decimal(0)])
    skipped = []
    for raw in text.splitlines():
        line = " ".join(raw.upper().split())
        if not line:
            continue
        m = ITEM.fullmatch(line) if len(line) < 220 else None
        if not m or EXCLUDE.match(line):
            skipped.append(line)
            continue
        label, quantity, _, price, total = m.groups()
        # Tesseract often reads the O of OZ as zero in compact package labels.
        label = re.sub(r"(?<=\d)0Z\b", "OZ", label)
        q, p = Decimal(quantity or 1), Decimal(price)
        if (
            not re.search("[A-Z]", label)
            or q <= 0
            or p <= 0
            or label.endswith(("-", "@", "$"))
            or (total and (not quantity or abs(q * p - Decimal(total)) > Decimal(".005")))
        ):
            skipped.append(line)
            continue
        items[label][0] += q
        items[label][1] += q * p
    return dict(items), skipped


def levels(payload):
    if payload.get("status") != "REQUEST_SUCCEEDED":
        raise ValueError("BLS could not supply the requested series.")
    data = next((s for s in payload["Results"]["series"] if s["seriesID"] == SERIES), None)
    if not data:
        raise ValueError("Missing food-at-home series.")
    return {
        r["year"] + "-" + r["period"][1:]: float(r["value"])
        for r in data["data"]
        if re.fullmatch("M(0[1-9]|1[0-2])", r["period"]) and r["value"] != "-"
    }


def fetch_cpi(first: int, last: int):
    if first > last or last - first > 9:
        raise ValueError("Select up to ten calendar years.")
    r = requests.get(
        f"https://api.bls.gov/publicAPI/v2/timeseries/data/{SERIES}",
        params={"startyear": first, "endyear": last},
        timeout=25,
    )
    r.raise_for_status()
    return levels(r.json())


PACKAGE = re.compile(r"^(.+?)\s+(\d{1,5}(?:\.\d{1,3})?)\s*(KG|G|ML|L|OZ|LB|CT)$")
# Keep US dry weights separate from metric weights and fluid measurements.
SCALES = {
    "KG": ("g", 1000),
    "G": ("g", 1),
    "L": ("ml", 1000),
    "ML": ("ml", 1),
    "LB": ("oz", 16),
    "OZ": ("oz", 1),
    "CT": ("ct", 1),
}


def _packages(items):
    groups = defaultdict(list)
    for label in items:
        match = PACKAGE.fullmatch(label)
        if match:
            product, size, unit = match.groups()
            dimension, scale = SCALES[unit]
            if Decimal(size) > 0:
                groups[product, dimension].append((label, Decimal(size) * scale))
    return groups


def _matches(first, second, adjust_sizes):
    # A second size in either basket makes conversion ambiguous even when one size matches.
    matches = {k: (k, Decimal(1)) for k in first.keys() & second.keys()}
    if adjust_sizes:
        left, right = _packages(first), _packages(second)
        for group in left.keys() & right.keys():
            if len(left[group]) == len(right[group]) == 1:
                old, a = left[group][0]
                new, b = right[group][0]
                matches[old] = (new, a / b)
    return matches


def compare(base, new, start, end, cpi, *, adjust_sizes=False):
    if any(not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", m) for m in (start, end)):
        raise ValueError("Use YYYY-MM for both months.")
    if start >= end:
        raise ValueError("Use a later month for the second receipt.")
    first, skip1 = parse(base)
    second, skip2 = parse(new)
    matches = _matches(first, second, adjust_sizes)
    names = sorted(matches)
    if not names:
        raise ValueError("No matching items. Review names, quantities and package sizes.")
    old = sum(first[k][1] for k in names)
    cost = Decimal(0)
    rows = []
    for name in names:
        amount, spend = first[name]
        p0 = spend / amount
        later, factor = matches[name]
        shelf_price = second[later][1] / second[later][0]
        p1 = shelf_price * factor
        cost += amount * p1
        delta = amount * (p1 - p0)
        rows.append(
            dict(
                item=name,
                later_item=later,
                shelf_price=float(shelf_price),
                size_factor=float(factor),
                quantity=float(amount),
                base_price=float(p0),
                new_price=float(p1),
                change_pct=float(100 * (p1 / p0 - 1)),
                impact_pp=float(100 * delta / old),
                extra_cost=float(delta),
            )
        )
    official = 100 * (cpi[end] / cpi[start] - 1) if cpi.get(start) and cpi.get(end) else None
    return dict(
        start=start,
        end=end,
        rate=float(100 * (cost / old - 1)),
        cpi=official,
        coverage=float(old / sum(v[1] for v in first.values())),
        cost_before=float(old),
        cost_after=float(cost),
        adjust_sizes=adjust_sizes,
        missing=sorted(first.keys() - matches.keys()),
        added=sorted(second.keys() - {label for label, _ in matches.values()}),
        skipped=[skip1, skip2],
        items=sorted(rows, key=lambda r: -abs(r["impact_pp"])),
    )
