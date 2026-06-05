"""Crop Stage Predictor — Streamlit UI.

Estimate a crop's current phenological stage from an NDVI time series: smooth the
curve, detect phases from its shape, map to crop sub-stages, and show the current
stage with a labeled chart and a tip. Business logic lives in ``services/``.
"""
from __future__ import annotations

import os

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from services.crop_stages import SUPPORTED_CROPS, stage_for
from services.ndvi_pipeline import (
    confidence_label,
    current_stage,
    phase_bands,
    run_pipeline,
)
from utils.config import get_agro_api_key, live_mode_enabled

st.set_page_config(page_title="Crop Stage Predictor", page_icon="🌱", layout="wide")

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
SAMPLES = {
    "Wheat — full season": "wheat_season_sample.csv",
    "Maize — mid/late season": "maize_season_sample.csv",
    "Rice — early season": "rice_season_sample.csv",
}
PHASE_COLORS = {
    "emergence": "#d9f0a3",
    "vegetative": "#78c679",
    "peak": "#238443",
    "senescence": "#fec44f",
}

st.title("🌱 Crop Stage Predictor")
st.caption(
    "Estimate a crop's current growth stage from its NDVI time series — "
    "smoothing, phase detection, and crop-specific stage mapping."
)


@st.cache_data(show_spinner=False)
def load_sample(filename: str) -> pd.DataFrame:
    """Load a bundled sample NDVI CSV."""
    return pd.read_csv(os.path.join(DATA_DIR, filename))


def make_chart(df: pd.DataFrame, crop: str):
    """Build the NDVI line chart with shaded phase bands."""
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(df["date"], df["ndvi"], "o", color="#888", ms=4, alpha=0.6, label="Raw NDVI")
    ax.plot(df["date"], df["ndvi_smooth"], "-", color="#08519c", lw=2, label="Smoothed")

    seen = set()
    for band in phase_bands(df):
        name, _ = stage_for(crop, band.phase)
        ax.axvspan(
            band.start, band.end, color=PHASE_COLORS.get(band.phase, "#eee"),
            alpha=0.35, label=name if band.phase not in seen else None,
        )
        seen.add(band.phase)

    ax.set_ylabel("NDVI")
    ax.set_ylim(0, 1)
    ax.set_xlabel("Date")
    ax.legend(loc="upper left", fontsize=8, framealpha=0.9)
    fig.autofmt_xdate()
    fig.tight_layout()
    return fig


# ------------------------------- Sidebar ------------------------------------
with st.sidebar:
    st.header("Inputs")
    crop = st.selectbox("Crop", options=SUPPORTED_CROPS, index=0)

    source_options = ["Sample season", "Upload CSV"]
    if live_mode_enabled():
        source_options.append("Live (AgroMonitoring)")
    source = st.radio("NDVI source", options=source_options)

    raw_df: pd.DataFrame | None = None
    if source == "Sample season":
        choice = st.selectbox("Sample", options=list(SAMPLES.keys()))
        raw_df = load_sample(SAMPLES[choice])
    elif source == "Upload CSV":
        up = st.file_uploader("CSV with columns: date, ndvi", type=["csv"])
        if up is not None:
            raw_df = pd.read_csv(up)
        else:
            st.info("Upload a CSV, or switch to a sample season.")
    else:  # Live mode (only shown when AGRO_API_KEY is set)
        st.caption("Fetch a recent NDVI series for a point.")
        lat = st.number_input("Latitude", value=28.61, format="%.4f")
        lon = st.number_input("Longitude", value=77.21, format="%.4f")
        if st.button("Fetch NDVI"):
            from services.agro_live import fetch_ndvi_series

            try:
                with st.spinner("Querying AgroMonitoring…"):
                    raw_df = fetch_ndvi_series(get_agro_api_key(), lat, lon)
                st.session_state["live_df"] = raw_df
            except RuntimeError as exc:
                st.error(str(exc))
        raw_df = st.session_state.get("live_df", raw_df)

# ------------------------------- Main area ----------------------------------
if raw_df is None:
    st.info("Pick a sample season or upload an NDVI CSV from the sidebar to begin.")
    st.stop()

try:
    processed = run_pipeline(raw_df)
except ValueError as exc:
    st.error(f"Could not process this series: {exc}")
    st.stop()

phase, conf = current_stage(processed)
stage_name, tip = stage_for(crop, phase)
badge = confidence_label(conf)

left, right = st.columns([1, 2])
with left:
    st.subheader("Current stage")
    st.metric(label=f"{crop} — {phase.title()}", value=stage_name)
    st.write(f"**Confidence:** {badge}  ·  {conf:.0%} of recent points agree")
    st.info(f"💡 {tip}")
    st.caption(
        f"Series: {len(processed)} points · "
        f"{processed['date'].min():%d %b %Y} → {processed['date'].max():%d %b %Y}"
    )

with right:
    st.subheader("NDVI curve & phases")
    st.pyplot(make_chart(processed, crop))

# ------------------------------ How it works --------------------------------
with st.expander("ℹ️ How it works"):
    st.markdown(
        """
        **Pipeline:** parse → smooth → detect phases → map to crop stage

        1. **Parse & sort** the `date, ndvi` series; drop invalid/duplicate rows.
        2. **Smooth** with a **Savitzky-Golay** filter (scipy) — the window is
           auto-clamped to the series length so short seasons still work.
        3. **Detect phases** from the smoothed curve using **per-day slope + NDVI
           level** (thresholds live in `utils/config.py`):
           - *Emergence* — low NDVI, rising from bare soil
           - *Vegetative* — steep, sustained rise
           - *Peak / Reproductive* — plateau near the season maximum
           - *Senescence* — sustained decline after the peak
        4. **Map to crop sub-stages** — a small per-crop dictionary translates each
           generic phase into a named agronomy stage (e.g. wheat peak → *Heading/
           Anthesis*) with a stage-specific tip.
        5. **Output** — the current stage (latest point), a confidence badge (how
           cleanly recent points share that phase), and a shaded-band chart.

        Slopes are computed per *day* (not per sample), so irregular sampling
        intervals don't distort the detection.
        """
    )
