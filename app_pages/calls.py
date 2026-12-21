import hashlib
from datetime import date

import pandas as pd
import streamlit as st

from finance_lab.calls import acoustic, event_prices, outcome, score, sentiment, study, transcribe
from finance_lab.ui import GREEN, ORANGE, download, failure, fixture, header, metrics, reset

header(
    "Company research   /   Speech and returns",
    "Earnings calls",
    "Compare prepared remarks with Q&A, then test whether a shift in delivery coincided with a weaker next session relative to SPY.",
)
st.caption(
    "The score measures pitch and pauses. It cannot diagnose stress or reveal intentions. The sample does not identify executive roles."
)


def detail(row):
    metrics(
        ("Delivery score", f"{row['score']:.1f} / 100", "50 means no net change"),
        ("Median pitch", f"{row['pitch_st']:+.2f} st", "Change in semitones"),
        ("Pause share", f"{row['pause_pp']:+.2f} pp", "Change in percentage points"),
    )
    frame = pd.DataFrame([row["reference"], row["answer"]], index=["Prepared", "Answer"]).rename(
        columns={
            "median_hz": "Pitch (Hz)",
            "seconds": "Length (s)",
            "range_st": "Pitch spread (st)",
            "pause_pct": "Pauses (%)",
        }
    )
    st.dataframe(frame, alt="Voice features by clip from the same speaker.")
    if row.get("finbert"):
        st.caption(
            "Answer sentiment from FinBERT   /   "
            + "   ·   ".join(f"{k} {v:.1%}" for k, v in row["finbert"].items())
        )
    if row.get("next_session"):
        st.write(
            f"{row['ticker']} · {row['date']} → {row['next_session']}   ·   Stock {row['stock_pct']:+.2f}%   ·   SPY {row['spy_pct']:+.2f}%   ·   **Difference {row['excess_pct']:+.2f} pp**"
        )


mode = st.segmented_control(
    "Analysis", ["Historical study", "Compare two clips"], default="Historical study", required=True
)
if mode == "Historical study":
    records = fixture("calls.json")
    a, b = st.columns([4, 1], vertical_alignment="bottom")
    threshold = a.slider(
        "Flag a score above",
        0,
        100,
        50,
        key="threshold",
        persist_state="session",
        help="The original hypothesis uses 50. Higher scores predict underperformance. Scores equal to the cutoff predict outperformance.",
    )
    b.button(
        "Reset to 50",
        key="reset_threshold",
        icon=":material/restart_alt:",
        on_click=reset,
        args=("threshold",),
    )
    results = study(records, threshold)
    events = [dict(r, **outcome(r, threshold)) for r in records]
    n = results["n"]
    metrics(
        ("Usable events", f"{n} of {len(events)}", f"{results['missing']} without paired prices"),
        ("Flagged calls", str(results["flagged"]), f"Score above {threshold} with prices"),
        (
            "Directional matches",
            f"{results['correct']} / {n}",
            f"{results['accuracy']:.1%} of usable events",
        ),
        (
            "Baseline matches",
            f"{results['best_constant']} / {n}",
            "Always predict outperformance"
            if results["always_over"] >= results["always_under"]
            else "Always predict underperformance",
        ),
    )
    diff = results["extra_matches"]
    comparison = (
        "matched the baseline"
        if not diff
        else f"got {abs(diff)} {'more' if diff > 0 else 'fewer'} direction{'s' if abs(diff) != 1 else ''} right than the baseline"
    )
    st.write(f"At a cutoff of **{threshold}**, the rule {comparison}.")
    st.caption(
        "The baseline uses the better of the two constant predictions in hindsight. This small sample cannot establish predictive value."
        + ("" if threshold == 50 else " You changed the original cutoff after seeing the sample.")
    )
    plot, counts = st.columns([1.35, 1], gap="medium")
    with plot.container(border=True, height="stretch"):
        st.subheader("Next-session return minus SPY", anchor=False)
        plotted = pd.DataFrame(
            [
                {
                    "Score": r["score"],
                    "Difference (pp)": round(r["excess_pct"], 3),
                    "Ticker": r["ticker"],
                    "Date": r["date"],
                    "Prediction": r["prediction"],
                }
                for r in events
                if r["match"] is not None
            ]
        )
        st.echarts_chart(
            {
                "dataset": {"source": plotted},
                "grid": {"left": 46, "top": 16, "bottom": 46, "right": 16},
                "tooltip": {"trigger": "item"},
                "xAxis": {
                    "type": "value",
                    "min": 0,
                    "max": 100,
                    "name": "Delivery score",
                    "nameLocation": "middle",
                    "nameGap": 28,
                },
                "yAxis": {"type": "value", "axisLabel": {"formatter": "{value} pp"}},
                "visualMap": {
                    "show": False,
                    "dimension": 0,
                    "type": "piecewise",
                    "pieces": [{"lte": threshold, "color": GREEN}, {"gt": threshold, "color": ORANGE}],
                },
                "series": [
                    {
                        "type": "scatter",
                        "symbolSize": 13,
                        "encode": {"x": 0, "y": 1, "tooltip": [2, 3, 0, 1, 4]},
                        "markLine": {
                            "silent": True,
                            "symbol": "none",
                            "label": {"show": False},
                            "data": [
                                {"xAxis": threshold},
                                {"yAxis": 0, "lineStyle": {"type": "solid"}},
                            ],
                        },
                    }
                ],
            },
            height=255,
            alt=f"Of {n} priced calls, {results['flagged']} have a score above {threshold}. Negative excess returns underperformed SPY.",
        )
        st.caption("The dashed line marks the cutoff. A score to its right predicts underperformance.")
    with counts.container(border=True, height="stretch"):
        st.subheader("How the predictions split", anchor=False)
        groups = results["groups"]
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Prediction": direction,
                        "Beat SPY": row["over"],
                        "Trailed SPY": row["under"],
                        "Tied": row["ties"],
                    }
                    for direction, row in groups.items()
                ]
            ),
            hide_index=True,
            alt="Counts of observed returns above, below or equal to SPY for each predicted direction.",
        )
        for direction, row in groups.items():
            mean = row["mean_excess"]
            label = f"Score > {threshold}" if direction == "Underperform" else f"Score ≤ {threshold}"
            st.write(f"**{label}** · {row['n']} priced")
            st.caption(
                f"Mean difference {mean:+.2f} pp"
                if mean is not None
                else "No observations in this group"
            )
        st.caption("Ties count as misses. Calls without paired prices are excluded.")
    st.caption(
        "Each return runs from the call-day adjusted close to the next trading close. Call times vary within the day. No trade is assumed."
    )

    st.subheader("Inspect a call", anchor=False)
    a, b = st.columns([1.25, 1], vertical_alignment="bottom")
    segment = a.segmented_control(
        "Which events?",
        ["All", "Flagged", "Misses", "Missing prices"],
        default="All",
        required=True,
        key="call_filter",
    )
    visible = {
        r["item_id"]: r
        for r in events
        if segment == "All"
        or (segment == "Flagged" and r["match"] is not None and r["score"] > threshold)
        or (segment == "Misses" and r["match"] is False)
        or (segment == "Missing prices" and r["match"] is None)
    }
    if visible:
        if st.session_state.get("event") not in visible:
            reset("event")
        default = max(visible, key=lambda item: visible[item]["score"])
        selected = b.selectbox(
            "Event",
            list(visible),
            index=list(visible).index(default),
            required=True,
            key="event",
            format_func=lambda item: f"{visible[item]['ticker']} · {visible[item]['date']} · {item}",
        )
        event = visible[selected]
        if event["match"] is None:
            st.info(
                f"{event['ticker']} has no matched price pair. Its speech features remain available."
            )
        else:
            label = "Match" if event["match"] else "Miss"
            st.write(
                f"**{label}** · Predicted {event['prediction'].lower()} · Observed {event['observed'].lower()}"
            )
        detail(event)
        st.markdown(
            f"[Call date source]({event['source']})   ·   [EarningsCallVoice sample](https://huggingface.co/datasets/gmarti/EarningsCallVoice)   ·   FinCall-Surprise ID {event['call_id']}"
        )
    else:
        st.info("No calls in this group at the selected cutoff. Choose All to see the full sample.")
    download(
        "Export event study",
        "delivery-events",
        {"threshold": threshold, "summary": results, "events": events},
    )
else:
    st.caption(
        "Use recordings you have permission to analyze. Select 3–90 seconds of clear speech by the same person in each clip. No other voices or music."
    )
    a, b = st.columns(2)
    prep = a.file_uploader(
        "Prepared remarks", type=["wav", "flac"], max_upload_size=16, on_change=reset, args=("pair",)
    )
    answer = b.file_uploader(
        "Q&A answer", type=["wav", "flac"], max_upload_size=16, on_change=reset, args=("pair",)
    )
    if prep and answer:
        x, y = prep.getvalue(), answer.getvalue()
        token = hashlib.sha256(len(x).to_bytes(8, "big") + x + y).hexdigest()
        if st.button("Compare delivery", type="primary"):
            try:
                with st.spinner("Measuring both clips locally…"):
                    one, two = acoustic(x), acoustic(y)
                    st.session_state.pair = (token, dict(reference=one, answer=two, **score(one, two)))
            except Exception as exc:
                failure(exc)
        if st.session_state.get("pair", (None,))[0] == token:
            row = st.session_state.pair[1]
            detail_panel = st.container()
            with st.expander("Check language and market response"):
                st.caption(
                    "Whisper and FinBERT run locally with the models extra. Weights download on first use. Only the issuer and dates are sent for a price lookup."
                )
                if st.button("Transcribe answer with Whisper"):
                    try:
                        st.session_state["words_" + token] = transcribe(y)
                        row.pop("finbert", None)
                    except Exception as exc:
                        failure(exc)
                text = st.text_area("Review or paste answer transcript", key="words_" + token)
                if row.get("transcript") != text:
                    row.pop("finbert", None)
                    row.pop("transcript", None)
                if st.button("Analyze language with FinBERT", disabled=not text.strip()):
                    try:
                        row["finbert"] = sentiment(text)
                        row["transcript"] = text
                        st.rerun()
                    except Exception as exc:
                        failure(exc)
                with st.form("prices"):
                    ticker = st.text_input("US ticker", max_chars=12)
                    day = st.date_input("Call day", max_value=date.today())
                    if st.form_submit_button("Look up adjusted closes"):
                        for field in (
                            "ticker",
                            "date",
                            "next_session",
                            "stock_pct",
                            "spy_pct",
                            "excess_pct",
                        ):
                            row.pop(field, None)
                        try:
                            changes = event_prices(ticker, day.isoformat())
                            row.update(changes, ticker=ticker.upper(), date=day.isoformat())
                            st.rerun()
                        except Exception as exc:
                            failure(exc)
            with detail_panel:
                detail(row)
            download("Export clip comparison", "clip-comparison", row)
with st.expander("How the score works"):
    st.write(
        "Subtract the prepared baseline from the answer. Divide median pitch change by four semitones, pitch spread change by four semitones and interior pause change by fifteen percentage points. Clip each component to ±1. The score is 50 plus 50 times their average."
    )
    st.caption(
        "FinBERT measures the language separately. Neither sentiment nor share prices enter the score. Recording conditions, clip length and conversational style can affect all three acoustic measures."
    )
