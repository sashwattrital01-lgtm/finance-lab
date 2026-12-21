from datetime import date

import pandas as pd
import streamlit as st

from finance_lab import DATA
from finance_lab.inflation import SERIES, compare, fetch_cpi, scan
from finance_lab.ui import change_bars, download, failure, fixture, header, metrics, reset

header(
    "Prices and payments   /   US groceries",
    "Personal inflation",
    "Reprice the earlier basket at later prices. Quantities stay fixed so changes in shopping habits do not affect the result.",
)
r = fixture("receipts.json")
summary = st.container()
with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
    adjust = st.toggle(
        "Adjust for package size",
        key="adjust_sizes",
        persist_state="session",
        help="Only match one size per product in each receipt. Supported pairs include kg and g, L and ml, lb and oz, or counts (CT).",
    )
    st.button(
        "Restore example receipts",
        icon=":material/restart_alt:",
        on_click=reset,
        args=(
            "before",
            "after",
            "start",
            "end",
            "ocr_before",
            "ocr_after",
            "updated_cpi",
            "adjust_sizes",
        ),
    )
if adjust:
    st.caption(
        "For example, a 10 oz bag at USD 5 costs USD 6 per 12 oz. Use matching names and check the conversions below."
    )
with st.expander("Edit receipts or scan images", icon=":material/receipt_long:"):
    st.caption(
        "Enter one item per line with a USD price before tax. Use a quantity for multiples, such as APPLES LB 3 x 1.89."
    )
    for col, part, key, title in zip(
        st.columns(2),
        ["before", "after"],
        ["start", "end"],
        ["Earlier basket", "Later basket"],
        strict=True,
    ):
        with col:
            st.subheader(title, anchor=False)
            st.date_input(
                "Receipt month",
                date.fromisoformat(r[key] + "-01"),
                key=key,
                format="YYYY-MM-DD",
                max_value=date.today(),
                persist_state="session",
            )
            with st.popover("Scan a receipt image", icon=":material/document_scanner:"):
                image = st.file_uploader(
                    "PNG or JPEG", type=["png", "jpg", "jpeg"], key="ocr_" + part, max_upload_size=8
                )
                st.download_button(
                    "Download sample image",
                    (DATA / (part + ".png")).read_bytes(),
                    file_name=part + ".png",
                    mime="image/png",
                    key="png_" + part,
                    on_click="ignore",
                )
                if (
                    st.button("Read image locally", key="read_" + part, disabled=image is None)
                    and image is not None
                ):
                    try:
                        with st.spinner("Reading receipt…"):
                            st.session_state[part] = scan(image.getvalue())
                    except Exception as exc:
                        failure(exc)
                st.caption("Review the text after scanning. Images stay local to the app process.")
            st.session_state.setdefault(part, r[part])
            st.text_area("Review items and prices", key=part, height=205, persist_state="session")

start = st.session_state.start.strftime("%Y-%m")
end = st.session_state.end.strftime("%Y-%m")
cpi = fixture("cpi.json")
with st.expander("US grocery benchmark", icon=":material/account_balance:"):
    st.caption(
        f"[BLS CPI-U · {SERIES}](https://data.bls.gov/timeseries/{SERIES}) · US city average, food at home, unadjusted. The national basket uses different products and weights."
    )
    if st.button("Refresh official index from BLS", disabled=start >= end):
        try:
            st.session_state.updated_cpi = fetch_cpi(int(start[:4]), int(end[:4]))
        except Exception as exc:
            failure(exc)
    cpi.update(st.session_state.get("updated_cpi", {}))
    st.caption(f"Available months · {min(cpi)} to {max(cpi)} · {len(cpi)} index values")
try:
    result = compare(
        st.session_state.before, st.session_state.after, start, end, cpi, adjust_sizes=adjust
    )
except ValueError as exc:
    summary.info(f"{exc} Open ‘Edit receipts or scan images’ to correct the inputs.")
    st.stop()

official = result["cpi"]
items = result["items"]
adjusted = [item for item in items if item["item"] != item["later_item"]]
example = all(st.session_state[k] == r[k] for k in ("before", "after")) and (start, end) == (
    r["start"],
    r["end"],
)
with summary:
    st.caption(
        f"{'Fictional example' if example else 'Session receipts'} · {start} to {end} · USD before tax"
    )
    metrics(
        (
            "Basket change",
            f"{result['rate']:+.2f}%",
            f"USD {result['cost_before']:.2f} → {result['cost_after']:.2f}",
        ),
        (
            "US food at home",
            f"{official:+.2f}%" if official is not None else "Unavailable",
            "BLS grocery index",
        ),
        (
            "Gap to index",
            f"{result['rate'] - official:+.2f} pp" if official is not None else "—",
            "Basket minus US rate",
        ),
        (
            "Base spend covered",
            f"{result['coverage']:.1%}",
            f"{len(items)} matched · {len(adjusted)} converted",
        ),
    )
    if official is None:
        st.info("One or both months are missing. Refresh the US grocery benchmark or change the dates.")

if adjusted:
    with st.container(border=True):
        st.subheader("Check the size adjustments", anchor=False)
        for item in adjusted:
            st.text(
                f"{item['later_item']} at USD {item['shelf_price']:.2f} × {item['size_factor']:.4g}"
                f" → USD {item['new_price']:.2f} per {item['item']}"
            )
        st.caption("If any products are different, turn off the adjustment or edit their names.")
missing, added = result["missing"], result["added"]
skipped = sum(map(len, result["skipped"]))
if missing or added or skipped:
    with st.expander(
        f"Check exclusions · {len(missing)} earlier only, {len(added)} later only, {skipped} skipped lines",
        expanded=bool(skipped or result["coverage"] < 0.8),
        icon=":material/rule:",
    ):
        for name, values in [
            ("Earlier only", missing),
            ("Later only", added),
            ("Earlier lines skipped", result["skipped"][0]),
            ("Later lines skipped", result["skipped"][1]),
        ]:
            if values:
                st.markdown("**" + name + "**")
                st.text(" · ".join(values))
        st.caption(
            "Only matched products affect the rate. Coverage uses the spend on all parsed earlier items. Fix unrecognized lines in the receipt editor."
        )

with st.container(border=True):
    st.subheader("What moved the basket?", anchor=False)
    view = st.segmented_control(
        "Show contributions in",
        ["Percentage points", "Dollars"],
        default="Percentage points",
        required=True,
        key="contribution_view",
    )
    points = view == "Percentage points"
    column = "impact_pp" if points else "extra_cost"
    unit = " pp" if points else " USD"
    bars = [(v["item"], round(v[column], 2)) for v in items[:10]]
    change_bars(
        bars,
        view,
        unit,
        cost=True,
        alt=f"Largest absolute price impact comes from {bars[0][0]} at {bars[0][1]:+.2f}{unit}.",
    )
    st.caption(
        "Largest ten contributions by magnitude. Positive values raise the cost of the basket."
        if len(items) > 10
        else "Positive values raise the cost of the basket. Negative values lower it."
    )

frame = pd.DataFrame(items)[
    ["item", "quantity", "base_price", "new_price", "change_pct", "extra_cost", "impact_pp"]
]
frame.columns = [
    "Product",
    "Base quantity",
    "Earlier USD",
    "Later USD per base size",
    "Change %",
    "Extra USD",
    "Impact (pp)",
]
st.dataframe(
    frame.round(3),
    hide_index=True,
    alt="Earlier and equivalent later prices at fixed quantities for every matched product.",
)
download("Export matched basket", "grocery-index", {k: v for k, v in result.items() if k != "skipped"})
