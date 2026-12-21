"""Shared native Streamlit presentation helpers."""

import json

import streamlit as st

from . import sample

GREEN = "#087B68"
ORANGE = "#C75239"


@st.cache_data(max_entries=16)
def fixture(name):
    return sample(name)


def header(kicker, title, intro):
    st.caption(kicker.upper())
    st.title(title, anchor=False)
    st.write(intro)


def metrics(*items):
    for col, (label, value, context) in zip(st.columns(len(items)), items, strict=True):
        with col.container(border=True):
            st.metric(label, value)
            st.caption(context)


def download(label, filename, payload):
    st.download_button(
        label,
        json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False).encode("utf8"),
        file_name=filename + ".json",
        mime="application/json",
        icon=":material/download:",
        on_click="ignore",
    )


def failure(error):
    if isinstance(error, ImportError):
        st.error(
            "This feature needs an optional dependency. See the installation options in the README."
        )
    elif isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError):
        st.error(str(error)[:220])
    else:
        st.error(
            f"The operation failed ({type(error).__name__}). Check the input, provider settings and connectivity."
        )
