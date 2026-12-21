"""Matched-speaker speech features and an explicitly descriptive event study."""

import io
import math
from datetime import date, timedelta
from functools import lru_cache
from typing import TypedDict

import numpy as np
import soundfile as sf

from .sources import market_prices


def acoustic(wav: bytes) -> dict:
    """Summarize a short, single-speaker recording without identifying the speaker."""
    try:
        recording = sf.SoundFile(io.BytesIO(wav))
    except sf.LibsndfileError as exc:
        raise ValueError("The recording could not be read. Choose a valid WAV or FLAC clip.") from exc
    with recording as audio:
        seconds = audio.frames / audio.samplerate
        if (
            audio.format not in {"WAV", "WAVEX", "FLAC"}
            or audio.channels > 2
            or not 8000 <= audio.samplerate <= 96000
            or not 3 <= seconds <= 90
        ):
            raise ValueError("Provide a 3–90 second mono or stereo WAV/FLAC clip sampled at 8–96 kHz.")
        y = audio.read(dtype="float32", always_2d=True).mean(axis=1)
        rate = audio.samplerate
    if not np.all(np.isfinite(y)) or np.max(np.abs(y)) < 1e-5:
        raise ValueError("No usable audio. Select a clip with clear speech.")
    import librosa

    y = librosa.resample(y, orig_sr=rate, target_sr=16000)
    y -= np.mean(y)
    energy = librosa.feature.rms(y=y, frame_length=512, hop_length=160)[0]
    ref = np.percentile(energy, 95)
    if ref < 1e-5:
        raise ValueError("Too little speech to measure.")
    active = energy > ref * 10 ** (-28 / 20)
    if np.sum(active) < 150:
        raise ValueError("Too little active audio for a comparison.")
    # Exclude leading/trailing silence. Count only interior pauses >= 200 ms.
    span = active[np.flatnonzero(active)[0] : np.flatnonzero(active)[-1] + 1]
    changes = np.diff(span.astype(int))
    lengths = np.where(changes == 1)[0] - np.where(changes == -1)[0]
    pause = 100 * lengths[lengths >= 20].sum() / len(span)
    f0 = librosa.yin(y, sr=16000, fmin=65, fmax=400, frame_length=1024, hop_length=160)
    mask = (energy > ref * 0.20) & (f0 > 67) & (f0 < 395) & np.isfinite(f0)
    if np.sum(mask) < 45:
        raise ValueError("No reliable pitch range. Try a cleaner recording.")
    pitch = f0[mask]
    return dict(
        seconds=round(seconds, 2),
        median_hz=round(float(np.median(pitch)), 2),
        range_st=round(float(12 * np.log2(np.quantile(pitch, 0.75) / np.quantile(pitch, 0.25))), 2),
        pause_pct=round(float(pause), 2),
    )


def score(reference, answer):
    """Direction of change, not an emotion probability. Reference point is 50."""
    pitch = 12 * math.log2(answer["median_hz"] / reference["median_hz"])
    spread = answer["range_st"] - reference["range_st"]
    pauses = answer["pause_pct"] - reference["pause_pct"]
    # Three equal-weight, clipped changes so one faulty channel cannot dominate.
    value = 50 + 50 * float(np.clip([pitch / 4, spread / 4, pauses / 15], -1, 1).mean())
    return dict(
        score=round(value, 2),
        pitch_st=round(pitch, 2),
        range_st=round(spread, 2),
        pause_pp=round(pauses, 2),
    )


def returns(call_day, stock, benchmark):
    """Use the same next market session for both series. Never roll over a missing ticker price."""
    day = date.fromisoformat(call_day)
    following = next((d for d in sorted(benchmark) if d > call_day), None)
    if following is None or (date.fromisoformat(following) - day).days > 5:
        raise ValueError("Missing next market session.")

    def move(prices):
        for d in (call_day, following):
            if d not in prices or not math.isfinite(prices[d]) or prices[d] <= 0:
                raise ValueError("Both series need valid call-day and next-session closes.")
        return 100 * (prices[following] / prices[call_day] - 1)

    equity, market = move(stock), move(benchmark)
    return dict(
        next_session=following,
        stock_pct=round(equity, 4),
        spy_pct=round(market, 4),
        excess_pct=round(equity - market, 4),
    )


def event_prices(ticker, call_day):
    d = date.fromisoformat(call_day)
    return returns(
        call_day,
        market_prices(ticker, d, d + timedelta(days=7)),
        market_prices("SPY", d, d + timedelta(days=7)),
    )


def outcome(row, threshold):
    """Apply a strict cutoff. A tie is a miss for either directional prediction."""
    value = row.get("excess_pct")
    flagged = row["score"] > threshold
    predicted = "Underperform" if flagged else "Outperform"
    if value is None:
        return {"prediction": predicted, "observed": "No price pair", "match": None}
    if not math.isfinite(value):
        raise ValueError("Returns must be finite or missing.")
    actual = "Underperform" if value < 0 else "Outperform" if value > 0 else "Tie"
    return {"prediction": predicted, "observed": actual, "match": actual == predicted}


class DirectionGroup(TypedDict):
    n: int
    under: int
    over: int
    ties: int
    mean_excess: float | None


def study(records, threshold=50):
    """Fixed directional hypothesis. Count ties as misses. Never fill in a missing outcome."""
    if not 0 <= threshold <= 100 or any(not 0 <= r["score"] <= 100 for r in records):
        raise ValueError("Scores and the threshold must be between 0 and 100.")
    rows = [r for r in records if r.get("excess_pct") is not None]
    if not rows:
        raise ValueError("No observations with matched price data.")
    groups: dict[str, DirectionGroup] = {}
    for direction in ("Underperform", "Outperform"):
        group = [r for r in rows if (r["score"] > threshold) == (direction == "Underperform")]
        observed = [outcome(r, threshold)["observed"] for r in group]
        groups[direction] = {
            "n": len(group),
            "under": observed.count("Underperform"),
            "over": observed.count("Outperform"),
            "ties": observed.count("Tie"),
            "mean_excess": float(np.mean([r["excess_pct"] for r in group])) if group else None,
        }
    under = sum(g["under"] for g in groups.values())
    over = sum(g["over"] for g in groups.values())
    correct = groups["Underperform"]["under"] + groups["Outperform"]["over"]
    return dict(
        threshold=threshold,
        n=len(rows),
        missing=len(records) - len(rows),
        flagged=groups["Underperform"]["n"],
        correct=correct,
        accuracy=correct / len(rows),
        always_under=under / len(rows),
        always_over=over / len(rows),
        mean_flagged=groups["Underperform"]["mean_excess"],
        groups=groups,
        best_constant=max(under, over),
        extra_matches=correct - max(under, over),
    )


@lru_cache(maxsize=1)
def _whisper():
    from faster_whisper import WhisperModel

    return WhisperModel("tiny.en", device="cpu", compute_type="int8", cpu_threads=4)


def transcribe(wav):
    acoustic(wav)  # enforce the same length and format checks before decoding
    segments, _ = _whisper().transcribe(io.BytesIO(wav), language="en", beam_size=3)
    return " ".join(s.text.strip() for s in segments).strip()


@lru_cache(maxsize=1)
def _finbert():
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.set_num_threads(min(4, torch.get_num_threads()))
    name = "ProsusAI/finbert"
    return AutoTokenizer.from_pretrained(name), AutoModelForSequenceClassification.from_pretrained(
        name
    ).eval()


def sentiment(text: str):
    import torch

    if not text.strip():
        raise ValueError("Enter a transcript before scoring language.")
    tokenizer, model = _finbert()
    inputs = tokenizer(text, return_tensors="pt", truncation=False, verbose=False)
    if inputs["input_ids"].shape[1] > 512:
        raise ValueError("Use a shorter excerpt of at most 512 FinBERT tokens.")
    with torch.inference_mode():
        probs = torch.softmax(model(**inputs).logits, dim=1)[0]
    return {model.config.id2label[i].lower(): round(float(p), 5) for i, p in enumerate(probs)}
