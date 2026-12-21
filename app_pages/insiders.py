from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from finance_lab.insiders import INDEX, extract, link, radar, recent
from finance_lab.insiders import download as fetch_zip
from finance_lab.ui import GREEN, download, failure, fixture, header, metrics

header(
    "Company research   /   SEC Form 4",
    "Insider cluster-buy radar",
    "Find companies where distinct officers or directors reported purchases within the same window. Each alert freezes the evidence available on the disclosure date.",
)
with st.expander("Choose SEC data"):
    st.caption(
        "Check one issuer directly for new disclosures. This fetches up to 50 original filings. Set SEC_USER_AGENT before making a live request."
    )
    left, mid, right = st.columns(3)
    cik = left.text_input("Issuer CIK", value="0000039368", max_chars=10)
    through = mid.date_input("Check through", date.today(), max_value=date.today())
    lookback = right.slider("Disclosure lookback", 1, 90, 30)
    if st.button("Check recent Form 4 filings"):
        try:
            with st.spinner("Reading the issuer’s SEC submissions…"):
                fresh = recent(cik, through.isoformat(), lookback)
            st.session_state.quarters = (f"CIK {cik} · {lookback} days through {through}", fresh)
        except Exception as exc:
            failure(exc)
    st.divider()
    st.caption(
        "The example covers 2026 Q3 disclosures. Use two adjacent quarters to avoid losing purchases near a boundary. Live requests require SEC_USER_AGENT."
    )
    quarters = st.text_input("Quarter codes separated by commas", value="2026q2,2026q3")
    if st.button("Load from SEC"):
        try:
            codes = list(dict.fromkeys(q.strip().lower() for q in quarters.split(",")))
            if len(codes) > 2:
                raise ValueError("Use one or two quarters.")
            with st.spinner("Reading SEC reporting owner and purchase tables…"):
                purchases = [r for q in codes for r in extract(fetch_zip(q))]
            if not purchases:
                raise ValueError("No qualifying purchases in this selection.")
            st.session_state.quarters = (", ".join(codes), purchases)
        except Exception as exc:
            failure(exc)
    if "quarters" in st.session_state and st.button("Return to 2026 Q3"):
        del st.session_state.quarters
        st.rerun()
label, rows = st.session_state.get("quarters", ("2026 Q3", fixture("purchases.json")))
if not rows:
    st.info(f"No qualifying single-owner purchases found for {label}.")
    st.stop()
first, last = [date.fromisoformat(fn(r["filed"] for r in rows)) for fn in (min, max)]
st.caption(
    f"[SEC quarterly data]({INDEX}) · {label}  /  {len(rows):,} qualifying purchases  /  {first} through {last}"
)
with st.container(border=True):
    a, b, c, d = st.columns(4)
    day = a.date_input(
        "Disclosures through", last, min_value=first, max_value=last, key="asof_" + label
    )
    days = b.slider("Calendar days", 1, 60, 14)
    buyers = c.slider("Minimum buyers", 2, 10, 3)
    amount = d.number_input("Minimum total USD", min_value=0, value=0, step=50000)
    officers = st.toggle("Officers only", value=False)
alerts = radar(rows, day.isoformat(), days, buyers, amount, officers)
metrics(
    ("Cluster alerts", str(len(alerts)), "Historical replay"),
    ("Issuers", str(len({r["issuer"] for r in alerts})), "Distinct SEC identifiers"),
    ("Most buyers", str(max([r["buyers"] for r in alerts], default=0)), f"In a {days}-day window"),
)
st.caption(
    "Includes code P acquisitions of common or ordinary shares from single-owner, original Form 4 filings. Purchases can be private. The screen suppresses repeat alerts for one window. Quarterly exports can round unit prices more than the original XML."
)
if not alerts:
    st.info("No clusters meet these conditions. Try fewer buyers or a longer window.")
    st.stop()
frame = pd.DataFrame([{k: v for k, v in a.items() if k not in ("alert_id", "trades")} for a in alerts])
dates = frame.groupby("disclosed", as_index=False).agg(count=("issuer", "size"))
chart = (
    alt.Chart(dates, mark=alt.MarkDef(type="bar", color=GREEN))
    .encode(
        x=alt.X("disclosed:T", title="Filing date"),
        y=alt.Y("count:Q", title="New clusters"),
        tooltip=[alt.Tooltip("disclosed:T", title="Date"), alt.Tooltip("count:Q", title="Alerts")],
    )
    .properties(height=160)
)
st.altair_chart(chart, alt="New clusters per public filing date.")
st.subheader("Review an alert", anchor=False)


def describe(i):
    a = alerts[i]
    return f"{a['symbol']} · {a['company']} · {a['disclosed']} · {a['buyers']} buyers"


idx = st.selectbox("Issuer and disclosure date", range(len(alerts)), format_func=describe)
alert = alerts[idx]
st.write(
    f"**USD {alert['usd']:,.2f}** across {alert['transactions']} reported purchases. Check the filing footnotes for ownership and transaction terms."
)
table = pd.DataFrame(
    [
        {
            "Owner CIK": r["owner"],
            "Role": r["role"],
            "Traded": r["trade"],
            "Filed": r["filed"],
            "Shares": r["shares"],
            "Unit USD": r["price"],
            "Value USD": r["usd"],
            "Document": link(r),
        }
        for r in alert["trades"]
    ]
)
st.dataframe(
    table,
    hide_index=True,
    column_config={"Document": st.column_config.LinkColumn(display_text="Form 4")},
    alt="Transactions that triggered this alert with links to the original filings.",
)
with st.expander("All matching alerts"):
    st.dataframe(
        frame.rename(columns=str.title),
        hide_index=True,
        alt="Full historical list of matching cluster alerts.",
    )
download("Export alerts and trades", "insider-alerts", alerts)
