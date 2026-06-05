"""Optional live NDVI fetch from AgroMonitoring (free tier).

This module is only exercised when an ``AGRO_API_KEY`` is present. It creates a
small polygon around a point, pulls recent NDVI history, and returns a (date,
ndvi) frame compatible with :mod:`services.ndvi_pipeline`. All network calls are
wrapped so the core app never breaks when the key/quota is unavailable.

Docs: https://agromonitoring.com/api
"""
from __future__ import annotations

import time
from typing import Optional

import pandas as pd
import requests

_BASE = "http://api.agromonitoring.com/agro/1.0"
_TIMEOUT = 30


def _small_polygon(lat: float, lon: float, half: float = 0.005) -> list:
    """Build a tiny square GeoJSON ring (~1 km) around a point; first==last."""
    return [
        [lon - half, lat - half],
        [lon + half, lat - half],
        [lon + half, lat + half],
        [lon - half, lat + half],
        [lon - half, lat - half],
    ]


def fetch_ndvi_series(
    api_key: str, lat: float, lon: float, days_back: int = 180
) -> pd.DataFrame:
    """Fetch a recent NDVI series for a point as a (date, ndvi) DataFrame.

    Creates a temporary polygon, reads its NDVI history, then deletes the polygon.

    Raises:
        RuntimeError: on any API/network failure, with a user-friendly message.
    """
    poly_id: Optional[str] = None
    try:
        created = requests.post(
            f"{_BASE}/polygons",
            params={"appid": api_key},
            json={
                "name": "crop-stage-predictor",
                "geo_json": {
                    "type": "Feature",
                    "properties": {},
                    "geometry": {"type": "Polygon", "coordinates": [_small_polygon(lat, lon)]},
                },
            },
            timeout=_TIMEOUT,
        )
        created.raise_for_status()
        poly_id = created.json().get("id")
        if not poly_id:
            raise RuntimeError("AgroMonitoring did not return a polygon id.")

        end = int(time.time())
        start = end - days_back * 86400
        hist = requests.get(
            f"{_BASE}/ndvi/history",
            params={"polyid": poly_id, "start": start, "end": end, "appid": api_key},
            timeout=_TIMEOUT,
        )
        hist.raise_for_status()
        rows = hist.json()
        if not rows:
            raise RuntimeError("No NDVI history returned for this location/time range.")

        df = pd.DataFrame(
            {
                "date": [pd.to_datetime(r["dt"], unit="s") for r in rows],
                "ndvi": [r.get("data", {}).get("mean") for r in rows],
            }
        ).dropna()
        if df.empty:
            raise RuntimeError("NDVI history contained no usable mean values.")
        return df.sort_values("date").reset_index(drop=True)

    except requests.exceptions.RequestException as exc:
        raise RuntimeError(f"AgroMonitoring request failed: {exc}") from exc
    finally:
        if poly_id:
            try:
                requests.delete(f"{_BASE}/polygons/{poly_id}", params={"appid": api_key}, timeout=_TIMEOUT)
            except requests.exceptions.RequestException:
                pass  # best-effort cleanup; never mask the primary result/error
