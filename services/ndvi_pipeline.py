"""NDVI time-series processing: parse, smooth, and detect phenological phases.

Pipeline:
    1. parse_series   — read/validate a (date, ndvi) series, sort, drop bad rows.
    2. smooth_series  — Savitzky-Golay smoothing (scipy), window clamped to data.
    3. detect_phases  — per-point phase from per-day slope + NDVI level.
    4. summarize      — current phase, confidence, and contiguous phase bands.

The four generic phases are: emergence, vegetative, peak, senescence.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import numpy as np
import pandas as pd
from scipy.signal import savgol_filter

from utils.config import PHASE_CONFIG

PHASES = ["emergence", "vegetative", "peak", "senescence"]


@dataclass
class PhaseBand:
    """A contiguous run of one phase, for shading the chart."""

    phase: str
    start: pd.Timestamp
    end: pd.Timestamp


def parse_series(df: pd.DataFrame) -> pd.DataFrame:
    """Validate and clean a raw NDVI frame with ``date`` and ``ndvi`` columns.

    Returns a frame sorted ascending by date with parsed ``date`` (datetime) and
    numeric ``ndvi``, NaNs and duplicates dropped.

    Raises:
        ValueError: if the required columns are missing or no valid rows remain.
    """
    cols = {c.lower().strip(): c for c in df.columns}
    if "date" not in cols or "ndvi" not in cols:
        raise ValueError("CSV must contain 'date' and 'ndvi' columns.")

    out = df.rename(columns={cols["date"]: "date", cols["ndvi"]: "ndvi"})[["date", "ndvi"]].copy()
    out["date"] = pd.to_datetime(out["date"], errors="coerce", dayfirst=False)
    out["ndvi"] = pd.to_numeric(out["ndvi"], errors="coerce")
    out = out.dropna(subset=["date", "ndvi"]).drop_duplicates("date")
    out = out.sort_values("date").reset_index(drop=True)

    if len(out) < 4:
        raise ValueError("Need at least 4 valid (date, ndvi) points to analyze a season.")
    return out


def smooth_series(df: pd.DataFrame) -> pd.DataFrame:
    """Add a ``ndvi_smooth`` column via Savitzky-Golay filtering.

    The window is clamped to be odd and no larger than the series length so short
    series still process; if too short to smooth, the raw values are copied.
    """
    n = len(df)
    window = min(PHASE_CONFIG["savgol_window"], n if n % 2 == 1 else n - 1)
    if window < 3:  # not enough points to smooth meaningfully
        df = df.copy()
        df["ndvi_smooth"] = df["ndvi"].to_numpy()
        return df
    if window % 2 == 0:
        window -= 1
    polyorder = min(PHASE_CONFIG["savgol_polyorder"], window - 1)

    df = df.copy()
    df["ndvi_smooth"] = savgol_filter(df["ndvi"].to_numpy(), window_length=window, polyorder=polyorder)
    return df


def _per_day_slope(df: pd.DataFrame) -> np.ndarray:
    """Gradient of smoothed NDVI with respect to elapsed days (robust to spacing)."""
    days = (df["date"] - df["date"].iloc[0]).dt.days.to_numpy().astype(float)
    # Guard against duplicate/zero spacing already handled in parse; np.gradient
    # needs strictly increasing x, which sorted unique dates provide.
    return np.gradient(df["ndvi_smooth"].to_numpy(), days)


def _classify(level: float, slope: float, level_max: float) -> str:
    """Classify a single point into a generic phase from its level and slope."""
    cfg = PHASE_CONFIG
    near_peak = level >= cfg["peak_fraction"] * level_max
    if near_peak and abs(slope) < cfg["flat_slope"]:
        return "peak"
    if slope <= -cfg["decline_slope"]:
        return "senescence"  # declining (incl. the low-NDVI tail of the season)
    if level < cfg["emergence_level"]:
        return "emergence"  # low canopy that is rising/flat = emerging from bare soil
    if slope >= cfg["rise_slope"]:
        return "vegetative"
    return "vegetative"  # mid-level, gentle slope


def detect_phases(df: pd.DataFrame) -> pd.DataFrame:
    """Add a ``phase`` column classifying each point of the smoothed series."""
    df = df.copy()
    slope = _per_day_slope(df)
    level_max = float(df["ndvi_smooth"].max())
    df["slope"] = slope
    df["phase"] = [
        _classify(level, s, level_max) for level, s in zip(df["ndvi_smooth"], slope)
    ]
    return df


def phase_bands(df: pd.DataFrame) -> List[PhaseBand]:
    """Collapse the per-point phases into contiguous bands for chart shading."""
    bands: List[PhaseBand] = []
    if df.empty:
        return bands
    start_idx = 0
    for i in range(1, len(df)):
        if df["phase"].iloc[i] != df["phase"].iloc[start_idx]:
            bands.append(
                PhaseBand(df["phase"].iloc[start_idx], df["date"].iloc[start_idx], df["date"].iloc[i])
            )
            start_idx = i
    bands.append(
        PhaseBand(df["phase"].iloc[start_idx], df["date"].iloc[start_idx], df["date"].iloc[-1])
    )
    return bands


def current_stage(df: pd.DataFrame, lookback: int = 5) -> Tuple[str, float]:
    """Return the current generic phase and a [0,1] confidence.

    Confidence is the fraction of the last ``lookback`` points that agree with the
    most recent point's phase — a clean, recent run reads as high confidence.
    """
    if df.empty:
        return "unknown", 0.0
    current = df["phase"].iloc[-1]
    k = min(lookback, len(df))
    recent = df["phase"].iloc[-k:]
    confidence = float((recent == current).mean())
    return current, confidence


def confidence_label(confidence: float) -> str:
    """Map a confidence fraction to a High/Medium/Low badge."""
    if confidence >= 0.8:
        return "High"
    if confidence >= 0.5:
        return "Medium"
    return "Low"


def run_pipeline(df_raw: pd.DataFrame) -> pd.DataFrame:
    """Convenience: parse -> smooth -> detect, returning the processed frame."""
    return detect_phases(smooth_series(parse_series(df_raw)))
