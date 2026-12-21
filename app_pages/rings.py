import pandas as pd
import streamlit as st

from finance_lab.rings import detect, graphviz, network, rank, read_upload
from finance_lab.ui import download, failure, fixture, header, metrics

header(
    "Prices and payments   /   Transaction networks",
    "Money mule ring detector",
    "Trace a payment through several accounts and check whether most of the money returns to its origin. These patterns are leads for review. Legitimate transfers can also form loops.",
)
with st.expander("Use your own transfer ledger"):
    st.caption(
        "Upload pseudonymous USD transfers as a JSON array. Include a unique id, source, target, time with UTC offset and usd with at most two decimals. Limit 10,000 rows."
    )
    download("Download example ledger", "transfers", fixture("transfers.json"))
    file = st.file_uploader("Transfer ledger", type=["json"], max_upload_size=2)
st.caption(
    "Uploaded ledger · session only"
    if file
    else "Synthetic ledger · includes two planted loops and timing and amount controls"
)
a, b, c = st.columns(3)
hours = a.slider("Maximum duration (hours)", 1, 72, 24)
keep = b.slider("Minimum returned (%)", 50, 100, 85)
hops = c.slider("Maximum transfers", 3, 7, 5)
try:
    g = read_upload(file.getvalue()) if file else network(fixture("transfers.json"))
    found = detect(g, hours, keep / 100, hops)
except (ValueError, TypeError, RecursionError) as exc:
    failure(exc)
    st.stop()
metrics(
    ("Closed paths", f"{len(found):,}", "At least three transfers"),
    ("Accounts on paths", str(len({n for r in found for n in r["accounts"]})), f"{len(g):,} in ledger"),
    (
        "Transfers to review",
        str(len({n for r in found for n in r["ids"]})),
        f"{g.number_of_edges():,} in ledger",
    ),
)


def describe(i):
    r = found[i]
    return " → ".join(r["accounts"] + [r["accounts"][0]]) + f"   ·   USD {r['returned']:,.2f} returned"


chosen = None
if found:
    idx = st.selectbox("Trace a loop", range(min(200, len(found))), format_func=describe)
    chosen = found[idx]
    st.write(
        f"**{chosen['retained']:.1%} returned** in {chosen['hours']:.2f} hours. The first transfer was USD {chosen['sent']:,.2f}."
    )
    if len(found) > 200:
        st.caption("Showing the largest 200 paths. Export for the full set.")
else:
    st.info("No time-ordered loops pass all filters.")
whole = st.toggle("Show every transfer", disabled=g.number_of_edges() > 120, value=False)
if chosen or g.number_of_edges() <= 120:
    with st.container(border=True):
        st.graphviz_chart(
            graphviz(g, None if whole else chosen),
            width="stretch",
            alt="Directed transfer paths with individual dollar amounts. Numbered edges follow the money in time order.",
        )
ledger = [
    {
        "ID": d["id"],
        "From": a,
        "To": b,
        "Time (UTC)": d["when"].strftime("%Y-%m-%d %H:%M:%S"),
        "USD": d["cents"] / 100,
    }
    for a, b, d in g.edges(data=True)
    if whole or not chosen or d["id"] in chosen["ids"]
]
st.dataframe(
    pd.DataFrame(ledger).sort_values("Time (UTC)"),
    hide_index=True,
    alt="Selected transactions in chronological order.",
)
st.caption(
    "Every hop must occur later, send no more than the previous hop and avoid revisiting an intermediate account. Paths can overlap. Do not sum their balances."
)
with st.expander("Compare the GraphSAGE model"):
    st.write(
        "A separate model ranks accounts using cash-flow balance, turnover and neighbouring accounts. It learned from simulated networks. A high score may flag a relay that never closes a loop."
    )
    scores = rank(g)
    members = {n for r in found for n in r["accounts"]}
    ranking = pd.DataFrame(
        [
            {"Account": k, "Model score": round(v, 3), "On a matching loop": k in members}
            for k, v in scores.items()
        ]
    ).sort_values("Model score", ascending=False)
    st.dataframe(
        ranking,
        hide_index=True,
        alt="Account rankings from a GraphSAGE model trained entirely on synthetic data.",
    )
    st.caption("Model scores are experimental. They are not calibrated fraud probabilities.")
download(
    "Export paths and evidence",
    "transfer-review",
    {"hours": hours, "retained_pct": keep, "max_hops": hops, "paths": found, "account_scores": scores},
)
