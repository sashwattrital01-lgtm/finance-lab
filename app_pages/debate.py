import os
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from finance_lab.debate import debate, fetch_filing, fundamentals
from finance_lab.sources import market_prices
from finance_lab.ui import change_bars, download, failure, fixture, header, metrics


def change(fact):
    return f"{fact['pct']:+.2f}%" if fact["pct"] is not None else "No comparable rate"


def amount(value):
    return f"${value / 1e9:,.2f}B"


header(
    "Company research   /   SEC Form 10-K",
    "Bull vs. bear",
    "Compare two readings of the same annual report. Follow each citation back to the filing.",
)
records = fixture("filings.json")
choice = st.segmented_control(
    "Annual filing",
    [*records, "Live EDGAR"],
    default="AAPL",
    required=True,
    key="ticker",
    bind="query-params",
)
live = choice == "Live EDGAR"
if live:
    with st.form("filing"):
        a, b = st.columns(2)
        symbol = a.text_input("US ticker", value="AMD", max_chars=10)
        cutoff = b.date_input("Filed by", date.today(), max_value=date.today())
        if st.form_submit_button("Fetch 10-K facts", type="primary"):
            st.session_state.pop("live_doc", None)
            try:
                with st.spinner("Reading annual filings from EDGAR…"):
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
checks = fundamentals(record)
ticker = record["ticker"]
ref = record["accession"]
st.subheader(f"{record['company']} · {ticker}", anchor=False)
st.caption(
    f"Years ended {record['previous']} and {record['current']} · [Open 10-K filed {record['filed']}]({record['source']})"
)
primary = [
    f for f in facts.values() if f["metric"] in ("Revenue", "Operating income", "Cash from operations")
]
metrics(
    *[
        (f["metric"], amount(f["after"]), change(f) + " year over year")
        for f in (primary or list(facts.values())[:3])
    ]
)

with st.expander("Run a new debate", expanded=live, icon=":material/forum:"):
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
        else "Sends public filing facts and model responses to Claude. API charges may apply. Requires ANTHROPIC_API_KEY."
    )
    if st.button("Run three agents", disabled=not model.strip(), type="primary"):
        try:
            with st.spinner("Reading the filing and evaluating both cases…"):
                st.session_state["result_" + ref] = debate(
                    record, "ollama" if is_local else "claude", model.strip()
                )
        except Exception as exc:
            failure(exc)

saved = not live and "result_" + ref not in st.session_state
result = fixture(ticker + ".json") if saved else st.session_state.get("result_" + ref)
if result and result["accession"] != ref:
    st.warning("The saved debate belongs to another filing. Run a new debate to review this one.")
    result = None

arguments, analysis, evidence = st.tabs(
    ["Debate", "Financial checks", "Source facts"], default="Debate" if result else "Financial checks"
)
with arguments:
    if result:
        judge = result["judge"]
        code = judge["decisive_fact"]
        winner = judge["winner"]
        st.caption(
            f"{'Saved' if saved else 'Session'} debate · {result['model']} via {result['provider']}"
        )
        with st.container(border=True):
            st.badge(
                "Evenly matched" if winner == "Tie" else f"{winner} case wins",
                icon=":material/balance:",
                color="green" if winner == "Bull" else "orange" if winner == "Bear" else "gray",
            )
            st.write(judge["reason"])
            st.caption(f"Decisive fact · {code} · {facts[code]['metric']} · {change(facts[code])}")
        with st.grid(2, min_column_width=290):
            for side, case in result["arguments"].items():
                with st.container(border=True, height="stretch"):
                    st.subheader(side + " case", anchor=False)
                    st.write(case["argument"])
                    for label, key in [("Support", "support"), ("Counterpoint", "counterpoint")]:
                        code = case[key]
                        st.caption(
                            f"{label} · {code} · {facts[code]['metric']} · {change(facts[code])}"
                        )
        st.caption("The judge weighs the arguments. The model can misinterpret a valid citation.")
        if not saved and not live and st.button("Restore saved debate"):
            st.session_state.pop("result_" + ref)
            st.rerun()
    else:
        st.info("Use ‘Run a new debate’ above to generate both arguments from these facts.")

with analysis:
    margins = [(k, round(v["change"], 2)) for k, v in checks.items() if v["unit"] == "%"]
    if margins:
        st.subheader("Margin changes", anchor=False)
        change_bars(
            margins,
            "Change (percentage points)",
            " pp",
            alt="Margin changes in percentage points. "
            + ", ".join(f"{k} {v:+.2f}" for k, v in margins),
        )
    if checks:
        table = []
        for name, item in checks.items():
            margin = item["unit"] == "%"
            table.append(
                {
                    "Measure": name,
                    record["previous"]: f"{item['before']:.2f}%" if margin else amount(item["before"]),
                    record["current"]: f"{item['after']:.2f}%" if margin else amount(item["after"]),
                    "Change": f"{item['change']:+.2f} pp"
                    if margin
                    else f"{item['change'] / 1e9:+,.2f}B USD",
                    "Calculation": (" ÷ " if margin else " − ").join(item["sources"]),
                }
            )
        st.dataframe(
            pd.DataFrame(table),
            hide_index=True,
            alt=f"{ticker} margins and available cash flow with source fact IDs for both years.",
        )
    st.caption(
        "Margins divide the corresponding profit by revenue. Free cash flow uses operating cash flow less capital spending. Only measures with comparable inputs are shown."
    )
    if "Free cash flow" not in checks:
        st.caption(
            "This filing snapshot lacks a comparable operating cash flow or capital spending figure."
        )
with evidence:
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
        alt=f"{ticker} annual financial facts with the SEC concept for each citation.",
    )
    st.caption(f"Source accession · {ref} · USD billions")

download(
    "Export filing and analysis",
    ticker + "-debate",
    {"filing": record, "fundamentals": checks, "debate": result},
)
with st.expander("Market context", icon=":material/show_chart:"):
    st.caption("Adjusted closes over the 90 days up to filing. Prices are excluded from the debate.")
    prices_key = "prices_" + ref
    if st.button("Fetch prices from Yahoo Finance"):
        st.session_state.pop(prices_key, None)
        try:
            day = date.fromisoformat(record["filed"])
            st.session_state[prices_key] = market_prices(ticker, day - timedelta(days=90), day)
        except Exception as exc:
            failure(exc)
    if prices := st.session_state.get(prices_key):
        frame = pd.DataFrame(sorted(prices.items()), columns=["Date", "Adjusted close (USD)"])
        st.echarts_chart(
            {
                "dataset": {"source": frame},
                "tooltip": {"trigger": "axis"},
                "xAxis": {"type": "category"},
                "yAxis": {"type": "value", "scale": True},
                "series": [{"type": "line", "showSymbol": False}],
            },
            height=230,
            alt=f"{ticker} adjusted closes through the filing date, from USD {frame.iloc[0, 1]:.2f} to {frame.iloc[-1, 1]:.2f}.",
        )
