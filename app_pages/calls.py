import hashlib
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from finance_lab.calls import acoustic, event_prices, score, sentiment, study, transcribe
from finance_lab.ui import GREEN, ORANGE, download, failure, fixture, header, metrics

header(
    "Company research   /   Speech and returns",
    "Earnings-call delivery",
    "Compare an executive’s prepared remarks with their answers. Test whether a change in delivery coincided with a weaker next session relative to SPY.",
)
st.caption(
    "The score combines pitch, pitch variation and pauses. It cannot diagnose stress or reveal a speaker’s intentions. The research sample includes executives whose exact roles were withheld."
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
    threshold = st.slider(
        "Flag a score above",
        0,
        100,
        50,
        help="The original hypothesis predicts underperformance above 50 and outperformance otherwise. Changing it is exploratory.",
    )
    results = study(records, threshold)
    metrics(
        ("Usable events", f"{results['n']} of {len(records)}", "Same-session price pairs"),
        ("Flagged calls", str(results["flagged"]), f"Score above {threshold}"),
        (
            "Directional matches",
            f"{results['correct']} / {results['n']}",
            f"Always outperform · {results['always_over']:.1%}",
        ),
    )
    if threshold == 50:
        st.info(
            "Only one event exceeds 50. The rule gets one more direction right than always predicting outperformance. The sample is too small to establish predictive value."
        )
    else:
        st.caption("This threshold was chosen after seeing the data. It has no independent validation.")
    plotted = pd.DataFrame([r for r in records if "excess_pct" in r])[
        ["ticker", "date", "score", "excess_pct"]
    ]
    chart = alt.Chart(plotted, mark=alt.MarkDef(type="circle", size=125, opacity=0.86)).encode(
        x=alt.X("score:Q", title="Delivery score", scale=alt.Scale(domain=[0, 100])),
        y=alt.Y("excess_pct:Q", title="Return minus SPY (pp)"),
        color=alt.condition(alt.datum.score > threshold, alt.value(ORANGE), alt.value(GREEN)),
        tooltip=[
            "ticker:N",
            "date:N",
            alt.Tooltip("score:Q", title="Score"),
            alt.Tooltip("excess_pct:Q", title="Difference (pp)", format="+.2f"),
        ],
    )
    vertical = alt.Chart(
        pd.DataFrame({"cut": [threshold]}),
        mark=alt.MarkDef(type="rule", color="#687F8F", strokeDash=[4, 4]),
    ).encode(x="cut:Q")
    zero = alt.Chart(
        pd.DataFrame({"level": [0]}), mark=alt.MarkDef(type="rule", color="#687F8F")
    ).encode(y="level:Q")
    st.altair_chart(
        (vertical + zero + chart).properties(height=260),
        alt="Matched calls plotted by delivery score and next-session return relative to SPY.",
    )
    st.caption(
        "Adjusted close on the call date to the next trading close, minus the same change in SPY. Timing varies within the day. This is an event comparison with no assumed trade. AES has no matched price pair."
    )
    st.subheader("Inspect a call", anchor=False)
    selected = st.selectbox(
        "Event",
        range(len(records)),
        index=6,
        format_func=lambda i: (
            records[i]["ticker"] + " · " + records[i]["date"] + " · " + records[i]["item_id"]
        ),
    )
    event = records[selected]
    detail(event)
    st.markdown(
        f"[Call date source]({event['source']})   ·   [EarningsCallVoice sample](https://huggingface.co/datasets/gmarti/EarningsCallVoice)   ·   FinCall-Surprise ID {event['call_id']}"
    )
    download(
        "Export event study",
        "delivery-events",
        {"threshold": threshold, "summary": results, "events": records},
    )
else:
    st.caption(
        "Use recordings you have permission to analyze. Select 3–90 seconds of clear speech by the same person in each clip. No other voices or music."
    )
    a, b = st.columns(2)
    prep = a.file_uploader("Prepared remarks", type=["wav", "flac"], max_upload_size=16)
    answer = b.file_uploader("Q&A answer", type=["wav", "flac"], max_upload_size=16)
    if prep and answer:
        x, y = prep.getvalue(), answer.getvalue()
        token = hashlib.sha256(x + y).hexdigest()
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
