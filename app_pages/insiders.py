from datetime import date

import pandas as pd
import streamlit as st

from finance_lab.insiders import INDEX, buyer_totals, extract, link, radar, recent, screen
from finance_lab.insiders import download as fetch_zip
from finance_lab.ui import GREEN, download, failure, fixture, header, metrics, reset

header(
    "Company research   /   SEC Form 4",
    "Insider radar",
    "Find officers and directors buying the same stock. Each alert uses only the filings available on its disclosure date.",
)
with st.expander("Choose SEC data", icon=":material/cloud_download:"):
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
label, rows = (
    st.session_state.quarters
    if "quarters" in st.session_state
    else ("2026 Q3", fixture("purchases.json"))
)
if not rows:
    st.info(f"No qualifying single-owner purchases found for {label}.")
    st.stop()
first, last = [date.fromisoformat(fn(r["filed"] for r in rows)) for fn in (min, max)]

st.caption(f"[SEC Form 4 data]({INDEX}) · {label} · {len(rows):,} purchases · {first} through {last}")
orders = {"Most recent": "recent", "Largest value": "value", "Most buyers": "buyers"}
controls = (
    "asof_" + label,
    "radar_days",
    "buyers",
    "minimum_usd",
    "officers",
    "issuer_search",
    "alert_order",
    "alert",
)
with st.container(border=True):
    a, b, c, d = st.columns(4)
    day = a.date_input(
        "Disclosures through",
        last,
        min_value=first,
        max_value=last,
        key=controls[0],
        persist_state="session",
    )
    days = b.slider("Calendar days", 1, 60, 14, key="radar_days", persist_state="session")
    buyers = c.slider("Minimum buyers", 2, 10, 3, key="buyers", persist_state="session")
    amount = d.number_input(
        "Minimum total USD",
        min_value=0,
        value=0,
        step=50000,
        key="minimum_usd",
        persist_state="session",
    )
    a, b, c = st.columns([2, 1.3, 1], vertical_alignment="bottom")
    query = a.text_input(
        "Find an issuer",
        placeholder="Company, ticker or CIK",
        icon=":material/search:",
        key="issuer_search",
        persist_state="session",
        max_chars=100,
    )
    order = b.selectbox("Sort alerts", list(orders), key="alert_order", persist_state="session")
    officers = c.toggle("Officers only", key="officers", persist_state="session")
    st.button(
        "Reset filters",
        icon=":material/restart_alt:",
        on_click=reset,
        args=controls,
        type="tertiary",
        key="reset_radar",
    )
qualified = radar(rows, day.isoformat(), days, buyers, amount, officers)
alerts = screen(qualified, query, orders[order])
metrics(
    ("Cluster alerts", f"{len(alerts):,}", f"Of {len(qualified):,} before search"),
    ("Issuers", f"{len({r['issuer'] for r in alerts}):,}", "Distinct SEC identifiers"),
    ("Most buyers", str(max((r["buyers"] for r in alerts), default=0)), f"Within {days} calendar days"),
)
if not alerts:
    st.info(
        "No alerts match this issuer. Clear the search or reset the filters."
        if qualified
        else "No clusters meet these conditions. Try fewer buyers or a longer window."
    )
    st.stop()

by_id = {a["alert_id"]: a for a in alerts}


def describe(key):
    item = by_id[key]
    return f"{item['symbol']} · {item['company']} · {item['disclosed']} · {item['buyers']} buyers · USD {item['usd']:,.0f}"


review, overview = st.tabs(["Review an alert", "All matching alerts"])
with review:
    if st.session_state.get("alert") not in by_id:
        reset("alert")
    selected = st.selectbox(
        "Issuer and disclosure date",
        list(by_id),
        format_func=describe,
        key="alert",
        required=True,
        persist_state="session",
    )
    alert = by_id[selected]
    owners = buyer_totals(alert)
    largest = owners[0]["share"]
    with st.container(border=True):
        st.subheader(f"{alert['company']} · {alert['symbol']}", anchor=False)
        st.caption(f"CIK {alert['issuer']} · First alert in this window on {alert['disclosed']}")
        st.write(
            f"**USD {alert['usd']:,.2f}** across {alert['transactions']} purchases by {alert['buyers']} buyers."
        )
        if largest is not None:
            st.write(f"The largest buyer accounted for **{largest:.1%}** of the value.")
        owners_table = pd.DataFrame(
            [
                {
                    "Owner CIK": u["owner"],
                    "Purchases": u["transactions"],
                    "Total USD": u["usd"],
                    "Share %": u["share"] * 100 if u["share"] is not None else None,
                    "Last filed": u["last_filed"],
                }
                for u in owners
            ]
        )
        st.dataframe(
            owners_table,
            hide_index=True,
            column_config={
                "Share %": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f%%"),
                "Total USD": st.column_config.NumberColumn(format="dollar"),
            },
            alt="Buyers ranked by disclosed purchase value, with their share of this alert.",
        )
    st.subheader("Original purchases", anchor=False)
    st.caption(
        "Open the filing to check the footnotes. These purchases can be private, and quarterly data can round prices."
    )
    table = pd.DataFrame(
        [
            {
                "Owner CIK": t["owner"],
                "Role": t["role"],
                "Traded": t["trade"],
                "Filed": t["filed"],
                "Shares": t["shares"],
                "Unit USD": t["price"],
                "Value USD": t["usd"],
                "Document": link(t),
            }
            for t in alert["trades"]
        ]
    )
    st.dataframe(
        table,
        hide_index=True,
        column_config={"Document": st.column_config.LinkColumn(display_text="Form 4")},
        alt="Transaction dates and public filing dates for each purchase, linked to the original Form 4.",
    )
    download(
        "Export selected alert",
        f"{alert['issuer']}-{alert['disclosed']}",
        {"alert": alert, "buyers": owners},
    )
with overview:
    frame = pd.DataFrame(
        [{k: v for k, v in a.items() if k not in ("alert_id", "trades")} for a in alerts]
    )
    dates = frame.groupby("disclosed", as_index=False).agg(count=("issuer", "size"))
    if len(dates) > 1:
        st.subheader("Alerts by disclosure date", anchor=False)
        st.echarts_chart(
            {
                "dataset": {"source": dates},
                "grid": {"top": 12, "bottom": 30, "right": 18, "left": 35},
                "tooltip": {"trigger": "axis"},
                "xAxis": {
                    "type": "time",
                    "splitNumber": 4,
                    "axisLabel": {"formatter": "{MMM} {d}", "hideOverlap": True},
                },
                "yAxis": {"type": "value", "minInterval": 1},
                "series": [
                    {
                        "type": "bar",
                        "encode": {"x": "disclosed", "y": "count"},
                        "barMaxWidth": 22,
                        "itemStyle": {"color": GREEN, "borderRadius": [4, 4, 0, 0]},
                    }
                ],
            },
            height=180,
            alt=f"{dates['count'].max()} alerts on the busiest disclosure date, {dates.loc[dates['count'].idxmax(), 'disclosed']}.",
        )
    st.dataframe(
        frame.rename(columns=str.title),
        hide_index=True,
        alt=f"{len(alerts)} matching alerts ordered by {order.lower()}, with buyer count and disclosed value.",
    )
    download("Export matching alerts and trades", "insider-alerts", alerts)
st.caption(
    "The screen uses code P common or ordinary share purchases from single-owner original Form 4 filings. It suppresses repeat alerts for one window."
)
