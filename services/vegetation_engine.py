"""Multi-index satellite phenology engine.

A clean-room reimplementation of a multi-year vegetation-intelligence pipeline.
Given a satellite time series with one or more vegetation indices
(``ndvi_mean``, ``evi_mean``, ``evi2_mean``, ``ndmi_mean``) it:

1. Cleans + gap-fills the series (cloud filter, 5-day resample, interpolation).
2. Smooths each index (Savitzky-Golay) and fuses them into a single combined
   vegetation index (CVGI) via per-index z-scores.
3. Detects discrete growth cycles per year (``scipy.find_peaks`` + edge walking).
4. Classifies the farm type (perennial / single / double cropping).
5. Predicts stage date-windows (sowing → harvest) for the relevant season
   (rabi / kharif / zaid) and reports the current stage.

Falls back gracefully to NDVI-only when other indices are absent.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
from scipy.signal import find_peaks, savgol_filter

VEG_COLS = ["ndvi_mean", "evi2_mean", "evi_mean", "ndmi_mean"]


@dataclass
class Insight:
    """Serializable summary of the phenology analysis."""

    farm_type: str
    current_stage: str
    season_year: Optional[int]
    stage_windows: Optional[Dict[str, Dict[str, str]]]
    cycles: List[Dict[str, object]]
    n_years: int


class VegetationIntelligenceEngine:
    """Detect growth cycles and phenological stages from a satellite series."""

    def __init__(self, df: pd.DataFrame):
        self.df = df.copy()
        self._prepare_data()
        self.cycles = self._detect_growth_cycles()
        self.farm_type = self.classify_farm_type()

    # ------------------------------ 1. prepare ------------------------------
    def _prepare_data(self) -> None:
        """Parse, cloud-filter, resample to 5-day, interpolate, smooth, fuse."""
        if "date" not in self.df.columns:
            raise ValueError("Series must have a 'date' column.")
        self.df["date"] = pd.to_datetime(self.df["date"], errors="coerce")
        self.df = self.df.dropna(subset=["date"]).sort_values("date")

        if "cloud_coverage" in self.df.columns:
            self.df = self.df[self.df["cloud_coverage"] < 50]

        self.df = self.df.set_index("date")
        numeric = self.df.select_dtypes(include=[np.number]).columns
        self.df = self.df[numeric].resample("5D").mean()
        for col in numeric:
            s = self.df[col].replace([np.inf, -np.inf], np.nan)
            self.df[col] = s.interpolate(limit=6, limit_direction="both")
        self.df = self.df.reset_index()

        present = [c for c in VEG_COLS if c in self.df.columns]
        if not present:
            raise ValueError(
                "No vegetation index columns found. Expected one of: " + ", ".join(VEG_COLS)
            )

        for col in present:
            s = self.df[col].replace([np.inf, -np.inf], np.nan).interpolate(limit_direction="both")
            if s.isna().all():
                self.df[f"{col}_smooth"] = s
                continue
            s = s.fillna(s.mean())
            n = len(s)
            window = min(15, n if n % 2 == 1 else n - 1)
            if n < 7 or window < 5:
                self.df[f"{col}_smooth"] = s
            else:
                try:
                    self.df[f"{col}_smooth"] = savgol_filter(s, window, 2)
                except Exception:
                    self.df[f"{col}_smooth"] = s

        z_cols = []
        for col in present:
            sc = f"{col}_smooth"
            std = self.df[sc].std()
            self.df[f"{sc}_z"] = 0 if (std == 0 or np.isnan(std)) else (self.df[sc] - self.df[sc].mean()) / std
            z_cols.append(f"{sc}_z")
        self.df["cvgi"] = self.df[z_cols].mean(axis=1)
        self.df["baseline"] = self.df["cvgi"].rolling(30, min_periods=10).median()
        self.df["year"] = self.df["date"].dt.year

    # --------------------------- 2. cycle detection -------------------------
    def _detect_growth_cycles(self) -> pd.DataFrame:
        """Detect discrete growth cycles (start/peak/end) per year from CVGI."""
        df = self.df
        if df.empty or "cvgi" not in df.columns:
            return pd.DataFrame()
        cycles: List[dict] = []
        for _, sub in df.groupby("year"):
            if len(sub) < 8:
                continue
            signal = sub["cvgi"].values
            std, mean = np.nanstd(signal), np.nanmean(signal)
            peaks, _ = find_peaks(signal, prominence=std * 0.3, height=mean + std * 0.05, distance=4)
            if len(peaks) <= 1:
                peaks, _ = find_peaks(signal, prominence=std * 0.2, distance=4)
            if len(peaks) == 0:
                continue
            threshold = np.percentile(signal[peaks], 30)
            peaks = [p for p in peaks if signal[p] >= threshold]

            for peak in peaks:
                left = peak
                while left > 2 and signal[left] > signal[left - 1]:
                    left -= 1
                right = peak
                while right < len(signal) - 2:
                    if signal[right] - signal[right - 1] > 0:
                        break
                    if signal[peak] - signal[right] > 0.6 * (signal[peak] - signal[left]):
                        break
                    right += 1
                duration = (sub.iloc[right]["date"] - sub.iloc[left]["date"]).days
                amplitude = signal[peak] - signal[left]
                if duration < 40 or duration > 220 or amplitude / (std + 1e-6) < 0.5:
                    continue
                if cycles and abs((sub.iloc[left]["date"] - cycles[-1]["start_date"]).days) < 20:
                    if amplitude > cycles[-1]["amplitude"]:
                        cycles[-1] = self._cycle_row(sub, left, peak, right, duration, amplitude)
                    continue
                cycles.append(self._cycle_row(sub, left, peak, right, duration, amplitude))

        if not cycles:
            return pd.DataFrame()
        cdf = pd.DataFrame(cycles).sort_values("start_date").reset_index(drop=True)
        final, prev_end = [], None
        for _, row in cdf.iterrows():
            if prev_end is None or row["start_date"] > prev_end:
                final.append(row)
                prev_end = row["end_date"]
            elif row["amplitude"] > final[-1]["amplitude"]:
                final[-1] = row
                prev_end = row["end_date"]
        return pd.DataFrame(final)

    @staticmethod
    def _cycle_row(sub, left, peak, right, duration, amplitude) -> dict:
        return {
            "start_date": sub.iloc[left]["date"], "peak_date": sub.iloc[peak]["date"],
            "end_date": sub.iloc[right]["date"], "duration": int(duration),
            "amplitude": float(amplitude),
        }

    # ----------------------------- 3. farm type -----------------------------
    def classify_farm_type(self) -> str:
        """Classify the field as perennial / single / double-crop / unknown."""
        if self.df.empty:
            return "unknown"
        signal = self.df["cvgi"]
        if (np.percentile(signal, 90) - np.percentile(signal, 10)) < 0.5:
            return "perennial"
        if self.cycles.empty:
            return "unknown"
        df = self.cycles.copy()
        df["year"] = df["start_date"].dt.year
        std = np.nanstd(self.df["cvgi"])
        df = df[df["amplitude"] / (std + 1e-6) >= 0.8]
        if df.empty:
            return "unknown"
        return "double" if (df.groupby("year").size() >= 2).any() else "single"

    def _current_cycle_status(self) -> str:
        if self.cycles.empty:
            return "no_cycle"
        last = self.cycles.sort_values("end_date").iloc[-1]
        return "ongoing" if self.df.iloc[-1]["date"] < last["end_date"] else "completed"

    # --------------------------- 4. stage windows ---------------------------
    def get_stage_windows(self, future_mode: str = "auto") -> Optional[dict]:
        """Predict sowing→harvest date windows for the relevant season."""
        if self.cycles.empty:
            return None
        df = self.cycles.copy()
        df["doy"] = df["start_date"].dt.dayofyear
        df["season"] = df["doy"].apply(lambda x: "rabi" if x < 120 else ("kharif" if x < 300 else "zaid"))

        latest_season = df.sort_values("start_date").iloc[-1]["season"]
        counts = df.groupby("season").size()
        for season in [latest_season] + [s for s in counts.sort_values(ascending=False).index if s != latest_season]:
            sub = df[df["season"] == season]
            if len(sub) >= 2:
                df = sub
                break
        else:
            return None

        status = self._current_cycle_status()
        current_year = self.df.iloc[-1]["date"].year
        amp_norm = df["amplitude"] / df["amplitude"].max()
        recency = 1 / (1 + (current_year - df["start_date"].dt.year))
        weights = (0.6 * recency + 0.4 * amp_norm)
        weights = weights / weights.sum()
        start_doy = float(np.sum(df["start_date"].dt.dayofyear * weights))
        end_doy = float(np.sum(df["end_date"].dt.dayofyear * weights))

        if future_mode == "future":
            target_year = current_year + 1
        elif status == "ongoing":
            target_year = current_year
        else:
            today_doy = self.df.iloc[-1]["date"].dayofyear
            target_year = current_year if today_doy <= start_doy else current_year + 1

        def to_date(doy: float) -> datetime:
            return datetime(target_year, 1, 1) + timedelta(days=int(doy - 1))

        emergence = to_date(start_doy)
        harvest_raw = to_date(end_doy)
        cycle_duration = max((harvest_raw - emergence).days, 1)
        sowing = emergence - timedelta(days=max(4, min(int(0.08 * cycle_duration), 10)))
        vegetative = emergence + timedelta(days=int(0.18 * cycle_duration))
        flowering = emergence + timedelta(days=int(0.65 * cycle_duration))
        grain_fill = emergence + timedelta(days=int(0.82 * cycle_duration))
        harvest = emergence + timedelta(days=int(0.95 * cycle_duration))
        return {
            "season_year": target_year,
            "windows": {
                "sowing": (sowing, sowing + timedelta(days=7)),
                "emergence": (emergence, emergence + timedelta(days=7)),
                "vegetative": (vegetative, vegetative + timedelta(days=20)),
                "flowering": (flowering, flowering + timedelta(days=10)),
                "grain_fill": (grain_fill, grain_fill + timedelta(days=12)),
                "harvest": (harvest, harvest + timedelta(days=7)),
            },
        }

    def detect_current_stage(self) -> str:
        """Return the current phenological stage relative to predicted windows."""
        w = self.get_stage_windows()
        if w is None:
            return "no_crop_detected"
        today = self.df.iloc[-1]["date"]
        win = w["windows"]
        if today < win["sowing"][0]:
            return "fallow"
        if today < win["emergence"][0]:
            return "sowing"
        if today < win["vegetative"][0]:
            return "emergence"
        if today < win["flowering"][0] - timedelta(days=3):
            return "vegetative"
        if today < win["grain_fill"][0]:
            return "flowering"
        if today < win["harvest"][0]:
            return "grain_filling"
        return "harvest_ready"

    # ----------------------------- 5. insight -------------------------------
    def generate_insight(self) -> Insight:
        """Assemble a serializable summary of the analysis."""
        def iso(d) -> str:
            return pd.Timestamp(d).strftime("%Y-%m-%d")

        cycles = [
            {
                "start": iso(r["start_date"]), "peak": iso(r["peak_date"]), "end": iso(r["end_date"]),
                "duration_days": int(r["duration"]), "amplitude": round(float(r["amplitude"]), 3),
            }
            for _, r in self.cycles.iterrows()
        ] if not self.cycles.empty else []

        sw = self.get_stage_windows()
        windows = (
            {k: {"start": iso(v[0]), "end": iso(v[1])} for k, v in sw["windows"].items()} if sw else None
        )
        return Insight(
            farm_type=self.farm_type, current_stage=self.detect_current_stage(),
            season_year=sw["season_year"] if sw else None, stage_windows=windows,
            cycles=cycles, n_years=int(self.df["year"].nunique()),
        )
