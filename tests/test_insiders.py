import json
from datetime import date
from io import BytesIO
from zipfile import ZipFile

import pytest

from finance_lab import insiders as ins
from finance_lab import sample

XML = b"""<ownershipDocument><documentType>4</documentType>
<issuer><issuerCik>21</issuerCik><issuerName>Example</issuerName><issuerTradingSymbol>EX</issuerTradingSymbol></issuer>
<reportingOwner><reportingOwnerId><rptOwnerCik>10</rptOwnerCik></reportingOwnerId>
<reportingOwnerRelationship><isOfficer>1</isOfficer></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable><nonDerivativeTransaction>
<securityTitle><value>Common Stock</value></securityTitle><transactionDate><value>2025-01-02</value></transactionDate>
<transactionCoding><transactionCode>P</transactionCode></transactionCoding>
<transactionAmounts><transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
<transactionShares><value>1542</value></transactionShares>
<transactionPricePerShare><value>48.9587</value></transactionPricePerShare></transactionAmounts>
</nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>"""


def purchase(i, owner, day, trade="2025-01-01", cik="01"):
    return dict(
        row=str(i),
        accession="acc" + str(i),
        issuer=cik,
        owner=owner,
        company="Example",
        role="Officer",
        symbol="EX",
        filed=f"2025-01-{day:02}",
        trade=trade,
        usd=100.00,
    )


def test_cluster_has_no_lookahead_or_double_count():
    data = [
        purchase(1, "A", 1),
        purchase(2, "B", 3),
        purchase(3, "A", 3),
        purchase(4, "C", 7),
        purchase(5, "D", 8),
    ]
    assert ins.radar(data, "2025-01-06") == []
    alerts = ins.radar(data * 2, "2025-01-10")
    assert len(alerts) == 1
    assert (alerts[0]["usd"], alerts[0]["buyers"], alerts[0]["disclosed"]) == (400, 3, "2025-01-07")
    assert all(t["filed"] <= alerts[0]["disclosed"] for t in alerts[0]["trades"])


def test_exact_time_boundary_and_issuer_identity():
    data = [purchase(1, "A", 1), purchase(2, "B", 2), purchase(3, "C", 4)]
    assert not ins.radar(data, "2025-01-04", days=3)
    assert ins.radar(data, "2025-01-04", days=4, dollars=300)
    assert not ins.radar(data, "2025-01-04", days=4, dollars=301)
    data[-1]["role"] = "Director"
    assert not ins.radar(data, "2025-01-04", officers_only=True)
    data[-1]["issuer"] = "02"
    assert not ins.radar(data, "2025-01-04")


def test_archived_screen_and_persistence(tmp_path):
    rows = sample("purchases.json")
    assert len(rows) == 2447
    assert len({r["issuer"] for r in rows}) == 642
    alerts = ins.radar(rows, "2026-09-30")
    assert len(alerts) == 110
    assert all(len({t["owner"] for t in a["trades"]}) == a["buyers"] for a in alerts)
    assert all(
        (date.fromisoformat(a["disclosed"]) - date.fromisoformat(t["trade"])).days < 14
        for a in alerts
        for t in a["trades"]
    )
    db = tmp_path / "alerts.sqlite"
    assert len(ins.save_new(alerts, db)) == 110
    assert not ins.save_new(alerts, db)
    assert ins.link(rows[0]).endswith(rows[0]["accession"] + "-index.html")


def test_live_original_form_uses_full_precision(monkeypatch):
    ledger = {
        "filings": {
            "recent": {
                "form": ["4", "4/A", "4"],
                "filingDate": ["2025-01-03", "2025-01-04", "2025-01-05"],
                "accessionNumber": ["0000000010-25-000001", "amendment", "future"],
                "primaryDocument": ["xslF345X06/report.xml", "", ""],
            }
        }
    }
    urls = []

    def get(url):
        urls.append(url)
        return json.dumps(ledger).encode() if url.endswith(".json") else XML

    monkeypatch.setattr(ins, "sec_get", get)
    result = ins.recent("21", "2025-01-04")
    assert len(result) == 1 and result[0]["usd"] == 75494.32
    assert len(urls) == 2 and urls[-1].endswith("000000001025000001/report.xml")


@pytest.mark.parametrize(
    "before,after",
    [
        (b">4<", b">4/A<"),
        (b">P<", b">S<"),
        (b"Common Stock", b"Stock Options"),
        (b"<isOfficer>1", b"<isOfficer>0"),
        (b"<reportingOwner>", b"<reportingOwner/><reportingOwner>"),
    ],
)
def test_avoid_non_purchases(before, after):
    assert not ins.form4(XML.replace(before, after), "x", "2025-01-04", "0000000021")


def test_extract_filters_noneligible_records():
    blob = BytesIO()
    with ZipFile(blob, "w") as zipfile:
        zipfile.writestr(
            "SUBMISSION.tsv",
            "ACCESSION_NUMBER\tFILING_DATE\tDOCUMENT_TYPE\tISSUERCIK\tISSUERNAME\tISSUERTRADINGSYMBOL\nx\t02-JAN-2025\t4\t01\tExample\tEX\n",
        )
        zipfile.writestr(
            "REPORTINGOWNER.tsv",
            "ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNER_RELATIONSHIP\nx\t123\tOfficer\n",
        )
        zipfile.writestr(
            "NONDERIV_TRANS.tsv",
            "ACCESSION_NUMBER\tNONDERIV_TRANS_SK\tTRANS_DATE\tTRANS_CODE\tTRANS_SHARES\tTRANS_PRICEPERSHARE\tTRANS_ACQUIRED_DISP_CD\tEQUITY_SWAP_INVOLVED\tSECURITY_TITLE\n"
            + "".join(
                f"x\t{i}\t01-JAN-2025\t{code}\t100\t5.0\tA\t0\tCommon Stock\n"
                for i, code in enumerate(["P", "A", "S"])
            ),
        )
    rows = ins.extract(blob.getvalue())
    assert len(rows) == 1 and rows[0]["usd"] == 500
