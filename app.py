"""Finance Lab. Run from the repository root with streamlit run app.py."""

import streamlit as st

st.set_page_config(page_icon=":material/finance_mode:", layout="wide")

st.logo("assets/finance-lab.svg", size="large", icon_image="assets/mark.svg")

page = st.navigation(
    {
        "": [
            st.Page(
                "app_pages/overview.py",
                title="Research overview",
                icon=":material/space_dashboard:",
                default=True,
            )
        ],
        "Company research": [
            st.Page("app_pages/debate.py", title="Bull vs. bear", icon=":material/balance:"),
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
    st.markdown(":material/offline_bolt: **Offline examples**")
    st.caption("Live data and model requests run only when you choose them.")
    st.caption("Research use only. Verify the original documents before acting.")
page.run()
