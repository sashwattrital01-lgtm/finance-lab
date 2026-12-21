import pandas as pd
import streamlit as st

from finance_lab.rings import detect, graphviz, network, rank, read_upload, trace
from finance_lab.ui import download, failure, fixture, header, metrics, reset

header(
    "Prices and payments   /   Transaction networks",
    "Transfer rings",
    "Follow money back to its origin. A closed path is a lead for review, and legitimate transfers can also form loops.",
)
filters = (
    "ring_hours",
    "ring_keep",
    "ring_hops",
    "focus_account",
    "whole_ledger",
    "path_page",
    "path_choice",
)
with st.expander("Use your own transfer ledger", icon=":material/upload_file:"):
    st.caption(
        "Upload up to 10,000 pseudonymous transfers as a JSON array. Each needs a unique id, source, target, time with UTC offset and usd with at most two decimals."
    )
    download("Download example ledger", "transfers", fixture("transfers.json"))
    file = st.file_uploader(
        "Transfer ledger",
        type=["json"],
        max_upload_size=2,
        key="transfer_file",
        on_change=reset,
        args=filters[3:],
    )
try:
    g = read_upload(file.getvalue()) if file else network(fixture("transfers.json"))
except (ValueError, TypeError, RecursionError) as exc:
    failure(exc)
    st.stop()

st.caption(
    "Uploaded ledger · session only"
    if file
    else "Synthetic ledger · two planted loops plus timing and amount controls"
)
with st.container(border=True):
    a, b, c = st.columns(3)
    hours = a.slider("Maximum duration (hours)", 1, 72, 24, key="ring_hours", persist_state="session")
    keep = b.slider("Minimum returned (%)", 50, 100, 85, key="ring_keep", persist_state="session")
    hops = c.slider("Maximum transfers", 3, 7, 5, key="ring_hops", persist_state="session")
    a, b = st.columns([3, 1], vertical_alignment="bottom")
    account = a.selectbox(
        "Account on path", sorted(g), index=None, placeholder="All accounts", key="focus_account"
    )
    b.button(
        "Reset filters", icon=":material/restart_alt:", key="reset_rings", on_click=reset, args=filters
    )
try:
    candidates = detect(g, hours, keep / 100, hops)
except ValueError as exc:
    failure(exc)
    st.stop()
found = [r for r in candidates if not account or account in r["accounts"]]
members = {n for r in found for n in r["accounts"]}
metrics(
    ("Closed paths", f"{len(found):,}", f"{len(candidates):,} before account filter"),
    ("Accounts on paths", str(len(members)), f"{len(g):,} in ledger"),
    (
        "Transfers to review",
        str(len({n for r in found for n in r["ids"]})),
        f"{g.number_of_edges():,} in ledger",
    ),
)
scores = rank(g)
chosen = None
steps = []
if found:
    per_page = 50
    pages = (len(found) + per_page - 1) // per_page
    if st.session_state.get("path_page", 1) > pages:
        reset("path_page")
    page = (
        st.number_input("Page of paths", min_value=1, max_value=pages, key="path_page")
        if pages > 1
        else 1
    )
    start = (page - 1) * per_page
    visible = {"/".join(path["ids"]): path for path in found[start : start + per_page]}

    def describe(key):
        r = visible[key]
        route = " → ".join([*r["accounts"], r["accounts"][0]])
        return f"{route} · USD {r['returned']:,.2f} returned · {' / '.join(r['ids'])}"

    if st.session_state.get("path_choice") not in visible:
        reset("path_choice")
    idx = st.selectbox(
        "Trace a loop", list(visible), format_func=describe, required=True, key="path_choice"
    )
    chosen = visible[idx]
    steps = trace(g, chosen)
    with st.container(border=True):
        st.subheader(f"{chosen['retained']:.1%} returned in {chosen['hours']:.2f} hours", anchor=False)
        st.write(
            f"**USD {chosen['sent']:,.2f}** sent · **USD {chosen['returned']:,.2f}** returned · USD {chosen['sent'] - chosen['returned']:,.2f} difference"
        )
        st.graphviz_chart(
            graphviz(g, chosen),
            width="stretch",
            alt="Chronological return path. "
            + ", ".join(
                f"{leg['source']} to {leg['target']} for USD {leg['usd']:,.2f}" for leg in steps
            ),
        )
        frame = pd.DataFrame(
            [
                {
                    "Step": leg["step"],
                    "ID": leg["id"],
                    "From": leg["source"],
                    "To": leg["target"],
                    "USD": leg["usd"],
                    "Drop (USD)": leg["difference_usd"],
                    "Retained %": 100 * leg["retained"],
                    "Elapsed min": leg["elapsed_minutes"],
                    "Time (UTC)": leg["time"],
                }
                for leg in steps
            ]
        )
        st.dataframe(
            frame.round(2),
            hide_index=True,
            alt="Each step shows the amount change from the preceding transfer and the percentage of the original sum remaining.",
        )
        st.caption(
            "Drop is the difference from the preceding payment. The ledger cannot explain where that difference went."
        )
else:
    st.info(
        f"No matching path includes {account}. Check the account activity below or reset the filters."
        if account
        else "No time-ordered loops pass all filters. Try a longer duration or a lower return percentage."
    )

if account:
    activity = [(a, b, d) for a, b, d in g.edges(data=True) if account in (a, b)]
    sent = sum(d["cents"] for a, b, d in activity if a == account) / 100
    received = sum(d["cents"] for a, b, d in activity if b == account) / 100
    st.subheader(f"Account activity · {account}", anchor=False)
    st.write(f"{len(activity)} transfers · USD {received:,.2f} received · USD {sent:,.2f} sent")
else:
    activity = list(g.edges(data=True))

with st.expander(
    "Account transactions" if account else "Full ledger",
    expanded=not found,
    icon=":material/table_rows:",
):
    if (
        not account
        and g.number_of_edges() <= 120
        and st.toggle("Show every transfer", key="whole_ledger")
    ):
        st.graphviz_chart(
            graphviz(g),
            width="stretch",
            alt=f"All {g.number_of_edges()} transfers between {len(g)} accounts. Amounts are listed in the ledger.",
        )
    ledger = [
        {
            "ID": d["id"],
            "From": a,
            "To": b,
            "Time (UTC)": d["when"].isoformat(),
            "USD": d["cents"] / 100,
        }
        for a, b, d in activity
    ]
    st.dataframe(
        pd.DataFrame(ledger).sort_values("Time (UTC)"),
        hide_index=True,
        alt="Ledger entries in chronological order, including payments outside matched paths.",
    )
with st.expander("Compare the GraphSAGE model", icon=":material/hub:"):
    st.write(
        "The model ranks accounts using cash-flow balance, turnover and neighbouring accounts. It learned from simulations. A high score can flag a relay that never closes a loop."
    )
    eligible = {node for path in candidates for node in path["accounts"]}
    ranking = pd.DataFrame(
        [
            {"Account": k, "Model score": round(v, 3), "On a qualifying loop": k in eligible}
            for k, v in scores.items()
        ]
    ).sort_values("Model score", ascending=False)
    st.dataframe(
        ranking,
        hide_index=True,
        column_config={
            "Model score": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.3f")
        },
        alt="Model scores for all ledger accounts alongside the deterministic path test before account filtering.",
    )
    st.caption(
        "All accounts, before the account filter. Experimental scores are not calibrated fraud probabilities."
    )
st.caption(
    "Transfers must occur in increasing time order, with non-increasing amounts and no repeated intermediate accounts. Paths can overlap. Do not sum their balances."
)
download(
    "Export paths and evidence",
    "transfer-review",
    {
        "hours": hours,
        "retained_pct": keep,
        "max_hops": hops,
        "account": account,
        "paths": found,
        "selected_trace": steps,
        "account_scores": scores,
    },
)
