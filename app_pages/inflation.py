from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from finance_lab import DATA
from finance_lab.inflation import SERIES, compare, fetch_cpi, scan
from finance_lab.ui import GREEN, ORANGE, download, failure, fixture, header, metrics

header(
    "Prices and payments   /   US groceries",
    "Personal inflation",
    "How much would the earlier basket cost at today’s prices? Compare the same products in the same package sizes while keeping the earlier quantities fixed.",
)
r = fixture("receipts.json")
if st.button("Restore example receipts", icon=":material/restart_alt:"):
    for k in ("before", "after", "start", "end", "ocr_before", "ocr_after", "updated_cpi"):
        st.session_state.pop(k, None)
    st.rerun()
st.caption(
    "The example receipts are fictional. Use USD prices before tax. Keep product names and units consistent, such as APPLES LB  3 x 1.89."
)
for col, part, key, title in zip(
    st.columns(2),
    ["before", "after"],
    ["start", "end"],
    ["Earlier basket", "Later basket"],
    strict=True,
):
    with col.container(border=True):
        st.subheader(title, anchor=False)
        chosen = st.date_input(
            "Receipt month",
            date.fromisoformat(r[key] + "-01"),
            key=key,
            format="YYYY-MM-DD",
            max_value=date.today(),
        )
        with st.expander("Scan a receipt image"):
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
                    st.session_state[part] = scan(image.getvalue())
                except Exception as exc:
                    failure(exc)
            st.caption("Review the text after OCR. The app does not save your uploaded image.")
        st.text_area(
            "Review items and prices",
            value=r[part] if part not in st.session_state else None,
            key=part,
            height=215,
        )
start = st.session_state.start.strftime("%Y-%m")
end = st.session_state.end.strftime("%Y-%m")
cpi = fixture("cpi.json")
if st.button("Refresh official index from BLS"):
    try:
        st.session_state.updated_cpi = fetch_cpi(int(start[:4]), int(end[:4]))
    except Exception as exc:
        failure(exc)
cpi.update(st.session_state.get("updated_cpi", {}))
try:
    result = compare(st.session_state.before, st.session_state.after, start, end, cpi)
except ValueError as exc:
    st.info(str(exc))
    st.stop()

official = result["cpi"]
metrics(
    (
        "Basket change",
        f"{result['rate']:+.2f}%",
        f"USD {result['cost_before']:.2f} → {result['cost_after']:.2f}",
    ),
    (
        "US food at home",
        f"{official:+.2f}%" if official is not None else "Unavailable",
        f"{start} to {end}",
    ),
    ("Base spend covered", f"{result['coverage']:.1%}", f"{len(result['items'])} matched products"),
)
if official is not None:
    gap = result["rate"] - official
    st.write(
        f"Your fixed basket changed by {gap:+.2f} percentage points relative to the US grocery index."
    )
else:
    st.info(
        "One or both months are missing in the BLS snapshot. Try refreshing the index or selecting another month."
    )
st.caption(
    f"[BLS CPI-U · {SERIES}](https://data.bls.gov/timeseries/{SERIES}) · US city average, food at home, unadjusted. The national basket uses different products and weights."
)
st.subheader("What moved the basket?", anchor=False)
df = pd.DataFrame(result["items"])
chart = (
    alt.Chart(df, mark=alt.MarkDef(type="bar", cornerRadius=3))
    .encode(
        x=alt.X("impact_pp:Q", title="Contribution to basket change (percentage points)"),
        y=alt.Y("item:N", sort="-x", title=None),
        color=alt.condition(alt.datum.impact_pp > 0, alt.value(ORANGE), alt.value(GREEN)),
        tooltip=[
            alt.Tooltip("item:N", title="Product"),
            alt.Tooltip("impact_pp:Q", title="Contribution", format="+.2f"),
            alt.Tooltip("extra_cost:Q", title="Added USD", format=".2f"),
        ],
    )
    .properties(height=max(140, min(500, 34 * len(df))))
)
st.altair_chart(chart, alt="Product contributions to the basket price change in percentage points.")
st.dataframe(
    df.round(3).rename(
        columns={
            "item": "Product",
            "quantity": "Base units",
            "base_price": "Earlier USD",
            "new_price": "Later USD",
            "change_pct": "Change %",
            "impact_pp": "Impact (pp)",
            "extra_cost": "Extra USD",
        }
    ),
    hide_index=True,
    alt="Matched products with unit costs, quantities and contributions.",
)
if result["added"] or result["missing"]:
    st.caption(
        "Excluded from the comparison · earlier only — "
        + (", ".join(result["missing"]) or "none")
        + " · later only — "
        + (", ".join(result["added"]) or "none")
    )
if any(result["skipped"]):
    st.warning("Some lines were left out. Check for missing items, discounts and incorrect totals.")
    for i, ls in enumerate(result["skipped"]):
        if ls:
            st.text(("Earlier" if i == 0 else "Later") + " receipt\n" + "\n".join(ls))
download("Export matched basket", "grocery-index", {k: v for k, v in result.items() if k != "skipped"})
