"""Configuration for the Crop Stage Predictor.

No secret is required for the core app (it runs on bundled/uploaded CSVs). An
optional live NDVI mode is enabled only when ``AGRO_API_KEY`` is present in the
environment (a free AgroMonitoring key).
"""
from __future__ import annotations

import os
from typing import Optional

# Optional secret — gates the live AgroMonitoring NDVI fetch.
AGRO_API_KEY_ENV: str = "AGRO_API_KEY"


def get_agro_api_key() -> Optional[str]:
    """Return the AgroMonitoring API key if set, else ``None`` (live mode off)."""
    key = os.environ.get(AGRO_API_KEY_ENV)
    return key.strip() if key and key.strip() else None


def live_mode_enabled() -> bool:
    """True when the optional live NDVI fetch should be offered in the UI."""
    return get_agro_api_key() is not None


# ---- Phase-detection thresholds (kept here so they are easy to read/tune) ----
# NDVI is unitless in [0, 1]. Slopes are per-day (d NDVI / d day) computed on the
# smoothed curve, so they are robust to irregular sampling intervals.
PHASE_CONFIG = {
    "savgol_window": 7,        # smoothing window (points); auto-clamped to series
    "savgol_polyorder": 2,     # polynomial order for Savitzky-Golay
    "emergence_level": 0.30,   # NDVI below this with a non-negative slope = bare/emerging
    "peak_fraction": 0.85,     # within this fraction of the season max NDVI = near peak
    "rise_slope": 0.0030,      # >= this per-day slope = steep growth (vegetative)
    "decline_slope": 0.0020,   # <= -this per-day slope = senescence
    "flat_slope": 0.0030,      # |slope| under this near the max = plateau (peak)
}
