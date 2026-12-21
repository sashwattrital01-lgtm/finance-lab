import os
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from finance_lab.debate import debate, fetch_filing
from finance_lab.sources import market_prices
from finance_lab.ui import download, failure, fixture, header, metrics

header(
    "Company research   /   SEC Form 10-K",
    "Bull vs. bear",
    "Two advocates read the same financial statements. A third model call weighs their arguments. Check the cited figures before accepting the verdict.",
)
records = fixture("filings.json")
choice = st.segmented_control("Annual filing", [*records, "Live EDGAR"], default="AAPL", required=True)
live = choice == "Live EDGAR"
if live:
    with st.form("filing"):
        a, b = st.columns(2)
        symbol = a.text_input("US ticker", value="AMD", max_chars=10)
        cutoff = b.date_input("Filed by", date.today(), max_value=date.today())
        if st.form_submit_button("Fetch 10-K facts", type="primary"):
            st.session_state.pop("live_doc", None)
            try:
                st.session_state.live_doc = fetch_filing(symbol, cutoff.isoformat())
            except Exception as exc:
                failure(exc)
    if "live_doc" not in st.session_state:
        st.caption("Set SEC_USER_AGENT for live requests. The four saved filings work offline.")
        st.stop()
    record = st.session_state.live_doc
else:
    record = records[choice]
facts = record["facts"]
ticker = record["ticker"]
ref = record["accession"]
st.subheader(f"{record['company']} · {record['current'][:4]}", anchor=False)
st.caption(
    f"Fiscal years ending {record['previous']} and {record['current']} · [10-K filed {record['filed']}]({record['source']})"
)
primary = [
    f for f in facts.values() if f["metric"] in ("Revenue", "Operating income", "Cash from operations")
]


def change(f):
    return f"{f['pct']:+.2f}%" if f["pct"] is not None else "No comparable rate"


metrics(
    *[
        (f["metric"], f"${f['after'] / 1e9:,.2f}B", change(f) + " year over year")
        for f in (primary or list(facts.values())[:3])
    ]
)

with st.expander("Run a new debate", expanded=live):
    backend = st.segmented_control(
        "Inference provider", ["Local Ollama", "Claude API"], default="Local Ollama", required=True
    )
    is_local = backend == "Local Ollama"
    model = st.text_input(
        "Model name",
        value="gemma4:12b" if is_local else os.getenv("ANTHROPIC_MODEL", ""),
        key="model_" + backend,
    )
    st.caption(
        "Runs two advocates and a judge through Ollama on this machine."
        if is_local
        else "Sends only public filing facts and model responses to Claude. API charges may apply. Requires ANTHROPIC_API_KEY."
    )
    if st.button("Run three agents", disabled=not model.strip(), type="primary"):
        try:
            with st.spinner("Reading the filing and evaluating both cases…"):
                st.session_state["result_" + ref] = debate(
                    record, "ollama" if is_local else "claude", model
                )
        except Exception as exc:
            failure(exc)
saved = not live and "result_" + ref not in st.session_state
result = fixture(ticker + ".json") if saved else st.session_state.get("result_" + ref)
if result and result["accession"] == ref:
    st.caption(
        ("SAVED DEBATE" if saved else "SESSION DEBATE")
        + "   /   "
        + result["model"]
        + "   /   "
        + result["provider"]
    )
    for col, (side, case) in zip(st.columns(2), result["arguments"].items(), strict=True):
        with col.container(border=True, height="stretch"):
            st.subheader(side + " case", anchor=False)
            st.write(case["argument"])
            for label, key in [("Support", "support"), ("Counterpoint", "counterpoint")]:
                code = case[key]
                st.caption(f"{label} · {code}   {facts[code]['metric']}   {change(facts[code])}")
    judge = result["judge"]
    with st.container(border=True):
        st.caption(
            "JUDGE   /   " + judge["decisive_fact"] + "   " + facts[judge["decisive_fact"]]["metric"]
        )
        st.subheader(
            "Evenly matched" if judge["winner"] == "Tie" else judge["winner"] + " case wins",
            anchor=False,
        )
        st.write(judge["reason"])
        st.caption(
            "The judge scores the argument. No share price target is implied. Citations are checked for valid IDs, but interpretations may be wrong."
        )
    download("Export debate and evidence", ticker + "-debate", {"filing": record, "debate": result})
    if not saved and not live and st.button("Restore saved debate"):
        st.session_state.pop("result_" + ref)
        st.rerun()
st.subheader("Check the evidence", anchor=False)
rows = [
    {
        "ID": k,
        "Metric": v["metric"],
        "Prior · $B": round(v["before"] / 1e9, 3),
        "Current · $B": round(v["after"] / 1e9, 3),
        "Change": change(v),
        "SEC concept": v["concept"],
    }
    for k, v in facts.items()
]
st.dataframe(
    pd.DataFrame(rows),
    hide_index=True,
    alt="Annual financial facts and year-over-year changes from the same filing.",
)
with st.expander("Market context"):
    st.caption(
        "Optional adjusted closing prices for the 90 calendar days ending on the filing date. These are excluded from the debate."
    )
    if st.button("Fetch prices from Yahoo Finance"):
        try:
            day = date.fromisoformat(record["filed"])
            prices = market_prices(ticker, day - timedelta(days=90), day)
            st.line_chart(
                pd.Series(prices, name="Adjusted close (USD)"),
                alt="Adjusted daily closes through the filing date.",
            )
        except Exception as exc:
            failure(exc)
