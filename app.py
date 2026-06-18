"""Crop Stage Predictor — Streamlit UI.

Two views: a multi-year satellite **phenology engine** (multi-index fusion, growth-
cycle detection, season/farm-type, predicted stage windows) and a lightweight
**single-season NDVI** check. Business logic lives in ``services/``.
"""
from __future__ import annotations

import os

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from services.crop_stages import SUPPORTED_CROPS, engine_stage_info, stage_for
from services.ndvi_pipeline import confidence_label, current_stage, phase_bands, run_pipeline
from services.vegetation_engine import VegetationIntelligenceEngine
from utils.config import get_agro_api_key

st.set_page_config(page_title="Crop Stage Predictor", page_icon="🌱", layout="wide")

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
SAMPLES = {
    "Wheat — full season": "wheat_season_sample.csv",
    "Maize — mid/late season": "maize_season_sample.csv",
    "Rice — early season": "rice_season_sample.csv",
}
SATELLITE_SAMPLE = "sample_satellite_timeseries.csv"
PHASE_COLORS = {"emergence": "#d9f0a3", "vegetative": "#78c679", "peak": "#238443", "senescence": "#fec44f"}

st.title("🌱 Crop Stage Predictor")
st.caption(
    "Detect a crop's phenological stage from satellite vegetation indices — "
    "multi-year growth-cycle detection plus a quick single-season NDVI check."
)


@st.cache_data(show_spinner=False)
def load_csv(filename: str) -> pd.DataFrame:
    """Load a bundled CSV from the data directory."""
    return pd.read_csv(os.path.join(DATA_DIR, filename))


def phase_chart(df: pd.DataFrame, crop: str):
    """Single-season NDVI line chart with shaded phase bands."""
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(df["date"], df["ndvi"], "o", color="#888", ms=4, alpha=0.6, label="Raw NDVI")
    ax.plot(df["date"], df["ndvi_smooth"], "-", color="#08519c", lw=2, label="Smoothed")
    seen = set()
    for band in phase_bands(df):
        name, _ = stage_for(crop, band.phase)
        ax.axvspan(band.start, band.end, color=PHASE_COLORS.get(band.phase, "#eee"),
                   alpha=0.35, label=name if band.phase not in seen else None)
        seen.add(band.phase)
    ax.set_ylabel("NDVI"); ax.set_ylim(0, 1); ax.set_xlabel("Date")
    ax.legend(loc="upper left", fontsize=8, framealpha=0.9)
    fig.autofmt_xdate(); fig.tight_layout()
    return fig


def engine_chart(engine: VegetationIntelligenceEngine):
    """Multi-year chart: vegetation signal with shaded detected growth cycles."""
    df = engine.df
    fig, ax = plt.subplots(figsize=(10, 4))
    ycol = "ndvi_mean_smooth" if "ndvi_mean_smooth" in df.columns else "cvgi"
    label = "Smoothed NDVI" if ycol == "ndvi_mean_smooth" else "Combined veg index (CVGI)"
    ax.plot(df["date"], df[ycol], "-", color="#08519c", lw=1.8, label=label)
    for _, c in engine.cycles.iterrows():
        ax.axvspan(c["start_date"], c["end_date"], color="#78c679", alpha=0.25)
        ax.axvline(c["peak_date"], color="#238443", lw=0.8, ls="--", alpha=0.6)
    ax.set_xlabel("Date"); ax.set_ylabel(label)
    ax.legend(loc="upper left", fontsize=8)
    fig.autofmt_xdate(); fig.tight_layout()
    return fig


# ------------------------------- Sidebar ------------------------------------
with st.sidebar:
    st.header("Inputs")
    crop = st.selectbox("Crop (for stage naming)", options=SUPPORTED_CROPS, index=0)
    agro_ui = st.text_input(
        "AgroMonitoring key (optional)", type="password",
        help="Enables live satellite fetch for a point. Never stored.",
    )
    agro_key = get_agro_api_key(agro_ui)

tab_engine, tab_quick = st.tabs(["🛰️ Phenology engine (multi-year)", "📈 Quick NDVI check"])

# =========================== Tab 1: phenology engine ========================
with tab_engine:
    src = st.radio(
        "Satellite series source",
        ["Bundled sample (2021–2026)", "Upload multi-index CSV"]
        + (["Live (AgroMonitoring)"] if agro_key else []),
        horizontal=True,
    )

    series: pd.DataFrame | None = None
    if src == "Bundled sample (2021–2026)":
        series = load_csv(SATELLITE_SAMPLE)
    elif src == "Upload multi-index CSV":
        up = st.file_uploader("CSV with `date` + index columns (ndvi_mean, evi_mean, …)", type=["csv"])
        if up is not None:
            series = pd.read_csv(up)
    else:
        c1, c2 = st.columns(2)
        lat = c1.number_input("Latitude", value=18.5204, format="%.4f")
        lon = c2.number_input("Longitude", value=73.8567, format="%.4f")
        if st.button("Fetch satellite series"):
            from services.agro_live import fetch_satellite_timeseries

            try:
                with st.spinner("Querying AgroMonitoring (this can take ~30s)…"):
                    st.session_state["sat_df"] = fetch_satellite_timeseries(agro_key, lat, lon)
            except RuntimeError as exc:
                st.error(str(exc))
        series = st.session_state.get("sat_df")

    if series is None:
        st.info("Pick the bundled sample, upload a multi-index CSV, or fetch a live series.")
    else:
        try:
            engine = VegetationIntelligenceEngine(series)
            insight = engine.generate_insight()
        except ValueError as exc:
            st.error(f"Could not analyze this series: {exc}")
            st.stop()

        stage_label, stage_tip = engine_stage_info(insight.current_stage)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Current stage", stage_label)
        m2.metric("Farm type", insight.farm_type.title())
        m3.metric("Growth cycles", len(insight.cycles))
        m4.metric("Years of data", insight.n_years)
        if stage_tip:
            st.info(f"💡 {stage_tip}")

        st.pyplot(engine_chart(engine))

        cc1, cc2 = st.columns(2)
        with cc1:
            st.markdown("##### Detected growth cycles")
            if insight.cycles:
                st.dataframe(pd.DataFrame(insight.cycles), use_container_width=True, hide_index=True)
            else:
                st.caption("No discrete cycles detected (possibly perennial cover).")
        with cc2:
            st.markdown(f"##### Predicted stage windows ({insight.season_year or '—'})")
            if insight.stage_windows:
                wdf = pd.DataFrame(
                    [{"Stage": k.replace("_", " ").title(), "Start": v["start"], "End": v["end"]}
                     for k, v in insight.stage_windows.items()]
                )
                st.dataframe(wdf, use_container_width=True, hide_index=True)
            else:
                st.caption("Not enough cycles to project stage windows.")

# =========================== Tab 2: quick NDVI ==============================
with tab_quick:
    qcol1, qcol2 = st.columns([1, 2])
    with qcol1:
        qsrc = st.radio("NDVI source", ["Sample season", "Upload CSV"])
        raw_df: pd.DataFrame | None = None
        if qsrc == "Sample season":
            choice = st.selectbox("Sample", options=list(SAMPLES.keys()))
            raw_df = load_csv(SAMPLES[choice])
        else:
            up = st.file_uploader("CSV: date, ndvi", type=["csv"], key="quick_up")
            if up is not None:
                raw_df = pd.read_csv(up)

    if raw_df is None:
        st.info("Pick a sample season or upload a `date, ndvi` CSV.")
    else:
        try:
            processed = run_pipeline(raw_df)
        except ValueError as exc:
            st.error(f"Could not process this series: {exc}")
            st.stop()
        phase, conf = current_stage(processed)
        stage_name, tip = stage_for(crop, phase)
        left, right = st.columns([1, 2])
        with left:
            st.metric(label=f"{crop} — {phase.title()}", value=stage_name)
            st.write(f"**Confidence:** {confidence_label(conf)} · {conf:.0%} of recent points agree")
            st.info(f"💡 {tip}")
            st.caption(f"{len(processed)} points · {processed['date'].min():%d %b %Y} → "
                       f"{processed['date'].max():%d %b %Y}")
        with right:
            st.pyplot(phase_chart(processed, crop))

# ------------------------------ How it works --------------------------------
with st.expander("ℹ️ How it works"):
    st.markdown(
        """
        **Phenology engine (multi-year):**
        1. **Clean & fuse** — cloud-filter, 5-day resample, interpolate, Savitzky-Golay
           smooth each index (NDVI/EVI/EVI2/NDMI) and fuse them into a single
           **combined vegetation index (CVGI)** via per-index z-scores.
        2. **Detect cycles** — `scipy.find_peaks` + edge-walking finds discrete
           growth cycles (start → peak → end) per year.
        3. **Classify** — farm type (perennial / single / double) and season
           (rabi / kharif / zaid) from the cycle pattern.
        4. **Project** — predict sowing→harvest **date windows** for the relevant
           season using recency- and amplitude-weighted day-of-year averaging, then
           report the current stage relative to today.

        **Quick NDVI check (single season):** parse → Savitzky-Golay smooth →
        per-day slope + level → phase (emergence/vegetative/peak/senescence) →
        crop sub-stage mapping with a confidence badge.
        """
    )
