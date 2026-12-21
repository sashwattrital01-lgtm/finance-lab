"""Finance Lab. Run from the repository root with streamlit run app.py."""

import streamlit as st

st.set_page_config(page_icon=":material/finance_mode:", layout="wide")

with st.sidebar:
    st.header("Finance Lab", anchor=False)
    st.caption("Five tools for financial research")

page = st.navigation(
    {
        "Company research": [
            st.Page(
                "app_pages/debate.py", title="Bull vs. bear", icon=":material/balance:", default=True
            ),
            st.Page("app_pages/insiders.py", title="Insider radar", icon=":material/radar:"),
            st.Page("app_pages/calls.py", title="Earnings calls", icon=":material/graphic_eq:"),
        ],
        "Prices and payments": [
            st.Page(
                "app_pages/inflation.py", title="Personal inflation", icon=":material/receipt_long:"
            ),
            st.Page("app_pages/rings.py", title="Transfer rings", icon=":material/hub:"),
        ],
    }
)

with st.sidebar:
    st.divider()
    st.caption("Examples run offline. Live lookups and model downloads require an explicit action.")
    st.caption("For research only. Verify source documents before drawing conclusions.")
page.run()
