---
title: Crop Stage Predictor
emoji: 🌱
colorFrom: green
colorTo: blue
sdk: streamlit
sdk_version: 1.40.2
app_file: app.py
pinned: false
---

# 🌱 Crop Stage Predictor

Estimate a crop's **current phenological stage** from an NDVI time series. Upload
your own `date, ndvi` CSV (or use a bundled sample season): the app smooths the
curve, detects growth phases from its shape, maps them to crop-specific stages,
and shows the current stage with a labeled chart and a practical tip.

> **Independent, public-data reimplementation.** Built from first principles using
> only public data formats and general agronomy knowledge. It does not reuse,
> import, or reproduce any private/company code or data.

## What it does

Two views:

**Phenology engine (multi-year):** fuses multiple vegetation indices
(NDVI/EVI/EVI2/NDMI) into a combined index, detects discrete growth cycles with
`scipy.find_peaks`, classifies farm type (perennial/single/double) and season
(rabi/kharif/zaid), and projects sowing→harvest **date windows** plus the current
stage. Runs on a bundled 2021–2026 satellite sample, an uploaded multi-index CSV,
or a live AgroMonitoring fetch (`AGRO_API_KEY`).

**Quick NDVI check (single season):** reads a `date, ndvi` CSV (3 sample seasons
bundled), Savitzky-Golay smoothing, detects emergence → vegetative → peak →
senescence from per-day slope and NDVI level, maps to a Wheat/Maize/Rice
sub-stage, and shows the current stage with a confidence badge and shaded chart.

## Architecture (pipeline)

1. **Parse & sort** the `date, ndvi` series; drop invalid/duplicate rows.
2. **Smooth** with a Savitzky-Golay filter (scipy); window auto-clamps to the
   series length so short seasons still process.
3. **Detect phases** from the smoothed curve using per-day slope + NDVI level,
   with thresholds kept in a readable config (`utils/config.py`).
4. **Map to crop sub-stages** via a small per-crop dictionary (+ stage tip).
5. **Output** the current stage, a confidence indicator (recent-point agreement),
   and a matplotlib chart with shaded phase bands.

## Public data source

- Works on any **NDVI time series** in CSV form (`date, ndvi`) — e.g. exported
  from Google Earth Engine / Sentinel-2, or the bundled samples in `data/`.
- **Optional live mode:** if an `AGRO_API_KEY` (free
  [AgroMonitoring](https://agromonitoring.com/api) key) is set, the app can pull a
  short recent NDVI series for a lat/lon point. The app is fully functional
  without it.

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
# Optional live mode:
export AGRO_API_KEY="your_key_here"   # otherwise samples/upload only
```

CSV format:

```csv
date,ndvi
2024-11-12,0.16
2024-11-22,0.19
...
```

## Set the secret on Hugging Face (optional)

Only needed for live mode. In your Space:
**Settings → Variables and secrets → New secret**

- Name: `AGRO_API_KEY`
- Value: your AgroMonitoring API key

The app reads it via `os.environ`; when absent, the live option is simply hidden.
