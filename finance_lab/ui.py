"""Shared native Streamlit presentation helpers."""

import json

import pandas as pd
import streamlit as st

from . import sample

GREEN = "#087263"
ORANGE = "#B5482B"


@st.cache_data(max_entries=16)
def fixture(name):
    return sample(name)


def header(kicker, title, intro):
    with st.container(gap="xxsmall"):
        st.caption(kicker)
        st.title(title, anchor=False)
        st.write(intro)


def metrics(*items):
    with st.grid(len(items), min_column_width=185):
        for label, value, context in items:
            with st.container(border=True, height="stretch", gap="xxsmall"):
                st.metric(label, value)
                st.caption(context)


def reset(*keys):
    """Forget a page's controls before the widgets are rendered again."""
    for key in keys:
        st.session_state.pop(key, None)


def change_bars(values, measure, suffix, *, alt, cost=False):
    """Display signed values around zero, with an explicit unit and readable category labels."""
    frame = pd.DataFrame(values, columns=["Item", measure])
    st.echarts_chart(
        {
            "dataset": {"source": frame},
            "grid": {"top": 10, "bottom": 26, "left": 8, "right": 68},
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "xAxis": {
                "type": "value",
                "splitNumber": 3,
                "axisLabel": {"formatter": "{value}" + suffix, "hideOverlap": True},
            },
            "yAxis": {
                "type": "category",
                "inverse": True,
                "axisLabel": {"width": 105, "overflow": "truncate", "interval": 0},
                "axisLine": {"onZero": False, "show": False},
                "axisTick": {"show": False},
            },
            "visualMap": {
                "show": False,
                "dimension": 1,
                "type": "piecewise",
                "pieces": [
                    {"lt": 0, "color": GREEN if cost else ORANGE},
                    {"gte": 0, "color": ORANGE if cost else GREEN},
                ],
            },
            "series": [
                {
                    "type": "bar",
                    "barMaxWidth": 23,
                    "itemStyle": {"borderRadius": 4},
                    "encode": {"x": 1, "y": 0},
                    "label": {"show": True, "position": "right", "formatter": "{@[1]}" + suffix},
                }
            ],
        },
        height=max(160, 44 * len(frame) + 40),
        alt=alt,
    )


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
    if isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)):
        st.error("The response could not be read. Check the data source and try again.")
    elif isinstance(error, ImportError):
        st.error(
            "This feature needs an optional dependency. See the installation options in the README."
        )
    elif isinstance(error, ValueError):
        st.error(str(error)[:220])
    else:
        st.error(
            f"The operation failed ({type(error).__name__}). Check the input, provider settings and connectivity."
        )
