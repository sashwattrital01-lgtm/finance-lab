"""The desk always shows the bundled examples, independent of private uploads or active filters."""

import streamlit as st

from finance_lab.calls import study
from finance_lab.debate import fundamentals
from finance_lab.inflation import compare
from finance_lab.insiders import radar
from finance_lab.rings import detect, network
from finance_lab.ui import change_bars, fixture, header


@st.cache_data(max_entries=1)
def examples():
    purchases = fixture("purchases.json")
    alerts = radar(purchases, max(row["filed"] for row in purchases))
    calls = study(fixture("calls.json"))
    receipt = fixture("receipts.json")
    basket = compare(
        receipt["before"], receipt["after"], receipt["start"], receipt["end"], fixture("cpi.json")
    )
    ledger = network(fixture("transfers.json"))
    paths = detect(ledger)
    return [
        (
            "Insider radar",
            "radar",
            "insiders",
            f"{len(alerts)} alerts",
            f"SEC Form 4 · 2026 Q3 · {len(purchases):,} purchases",
            "Find companies where at least three people bought shares within 14 days.",
        ),
        (
            "Earnings calls",
            "graphic_eq",
            "calls",
            f"{calls['correct']} of {calls['n']} correct",
            f"2019 calls · {calls['missing']} missing price pair",
            "Move the delivery threshold and see which predictions change.",
        ),
        (
            "Personal inflation",
            "receipt_long",
            "inflation",
            f"{basket['rate']:+.2f}% basket cost",
            f"Example receipts · {basket['start']} to {basket['end']}",
            "Check which price changes matter most for the same grocery basket.",
        ),
        (
            "Transfer rings",
            "hub",
            "rings",
            f"{len(paths)} closed paths",
            f"Synthetic ledger · {ledger.number_of_edges()} transfers · {len(ledger)} accounts",
            "Follow each payment and reconcile the amount that returns to the sender.",
        ),
    ]


header(
    "Finance Lab   /   Saved examples",
    "Research overview",
    "Compare four annual filings or open a study below. Each example works offline.",
)

records = fixture("filings.json")
left, right = st.columns([1.55, 1], gap="medium")
with left.container(border=True, height="stretch"):
    st.subheader("Year-over-year growth", anchor=False)
    field = st.segmented_control(
        "Financial measure",
        ["Revenue", "Operating income", "Net income"],
        default="Revenue",
        required=True,
        key="growth",
        persist_state="session",
        label_visibility="collapsed",
    )
    figures = {
        symbol: next((f for f in r["facts"].values() if f["metric"] == field), None)
        for symbol, r in records.items()
    }
    changes = [(k, v["pct"]) for k, v in figures.items() if v and v["pct"] is not None]
    changes.sort(key=lambda item: item[1], reverse=True)
    if changes:
        change_bars(
            changes,
            f"{field} growth (%)",
            "%",
            alt=f"{field} growth by issuer. " + ", ".join(f"{k} {v:+.2f}%" for k, v in changes),
        )
    if len(changes) < len(records):
        st.caption("Only issuers with comparable growth rates are included.")
    st.caption("Each issuer’s last two fiscal years in its saved 10-K. The year-end dates vary.")
with right.container(border=True, height="stretch"):
    st.subheader("Inspect a filing", anchor=False)
    choice = st.segmented_control(
        "Company",
        list(records),
        default="AAPL",
        required=True,
        key="overview_ticker",
        persist_state="session",
        label_visibility="collapsed",
    )
    record = records[choice]
    fact = figures[choice]
    rate = fact["pct"] if fact else None
    st.metric(
        field,
        f"${fact['after'] / 1e9:,.2f}B" if fact else "Unavailable",
        f"{rate:+.2f}%" if rate is not None else None,
        delta_description="year over year" if rate is not None else None,
    )
    if margin := fundamentals(record).get("Operating margin"):
        st.write(f"Operating margin **{margin['after']:.2f}%** · {margin['change']:+.2f} pp")
    st.caption(f"{record['company']} · Year ended {record['current']}")
    st.page_link(
        "app_pages/debate.py",
        label=f"Read the {choice} debate",
        icon=":material/arrow_forward:",
        icon_position="right",
        query_params={"ticker": choice},
    )

st.subheader("More studies", anchor=False)
with st.grid(2, min_column_width=300, gap="medium"):
    for title, icon, page, value, context, prompt in examples():
        with st.container(border=True, height="stretch", gap="xsmall"):
            st.metric(title, value, icon=f":material/{icon}:")
            st.caption(context)
            st.write(prompt)
            st.page_link(
                f"app_pages/{page}.py",
                label=f"Open {title.lower()}",
                icon=":material/arrow_forward:",
                icon_position="right",
            )
