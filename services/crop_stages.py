"""Crop-specific mapping from generic NDVI phases to named agronomy sub-stages.

The four generic phases detected from the NDVI curve shape are:
``emergence``, ``vegetative``, ``peak`` (reproductive), and ``senescence``.
Each crop maps those to a named stage plus a short, stage-specific tip. These
mappings are hand-authored from general agronomy knowledge — they are deliberately
simple and independent of any private data source.
"""
from __future__ import annotations

from typing import Dict, Tuple

# phase -> (stage name, tip)
StageMap = Dict[str, Tuple[str, str]]

CROP_STAGES: Dict[str, StageMap] = {
    "Wheat": {
        "emergence": (
            "Germination & Emergence",
            "Keep topsoil moist for uniform crown-root initiation; avoid crusting.",
        ),
        "vegetative": (
            "Tillering & Jointing",
            "Apply top-dress nitrogen and control weeds while tillers are forming.",
        ),
        "peak": (
            "Heading & Anthesis",
            "Most water-sensitive stage — ensure irrigation and scout for rust/aphids.",
        ),
        "senescence": (
            "Grain Filling & Maturity",
            "Taper irrigation as canopy yellows; plan harvest at physiological maturity.",
        ),
    },
    "Maize": {
        "emergence": (
            "Emergence (VE–V3)",
            "Confirm even stand; protect young seedlings from cutworm and weeds.",
        ),
        "vegetative": (
            "Vegetative (V4–VT)",
            "Peak nitrogen demand — side-dress before tasseling and keep soil moist.",
        ),
        "peak": (
            "Tasseling & Silking (VT–R1)",
            "Critical pollination window; water stress now sharply cuts kernel set.",
        ),
        "senescence": (
            "Grain Fill to Maturity (R2–R6)",
            "Maintain moisture through dough stage; harvest near black-layer formation.",
        ),
    },
    "Rice": {
        "emergence": (
            "Seedling & Establishment",
            "Maintain shallow standing water and a level field for even establishment.",
        ),
        "vegetative": (
            "Tillering",
            "Keep 2–5 cm water and apply early nitrogen to maximise productive tillers.",
        ),
        "peak": (
            "Panicle Initiation & Flowering",
            "Never let the field dry now; flowering is highly sensitive to water stress.",
        ),
        "senescence": (
            "Grain Filling & Ripening",
            "Drain the field ~10 days before harvest to firm soil and even ripening.",
        ),
    },
}

SUPPORTED_CROPS = list(CROP_STAGES.keys())

# Stages emitted by the multi-year VegetationIntelligenceEngine (date-window based),
# mapped to a friendly label + a generic, crop-agnostic tip.
ENGINE_STAGE_INFO: Dict[str, Tuple[str, str]] = {
    "fallow": ("Fallow / Pre-season", "Field is between crops — prepare soil and plan sowing for the upcoming window."),
    "sowing": ("Sowing window", "Optimal time to sow — ensure good soil moisture and seed treatment."),
    "emergence": ("Emergence", "Protect young seedlings; maintain even moisture and scout for early pests."),
    "vegetative": ("Vegetative growth", "Peak nutrient demand — apply nitrogen and control weeds."),
    "flowering": ("Flowering / Reproductive", "Most water-sensitive stage — avoid stress and protect against pests/disease."),
    "grain_filling": ("Grain filling", "Maintain moisture through grain fill; monitor for late-season disease."),
    "harvest_ready": ("Harvest ready", "Crop is maturing — plan harvest and reduce irrigation."),
    "no_crop_detected": ("No clear crop cycle", "Not enough cyclic vegetation signal to identify a stage."),
}


def engine_stage_info(stage: str) -> Tuple[str, str]:
    """Return ``(label, tip)`` for a VegetationIntelligenceEngine stage code."""
    return ENGINE_STAGE_INFO.get(stage, (stage.replace("_", " ").title(), ""))


def stage_for(crop: str, phase: str) -> Tuple[str, str]:
    """Return ``(stage_name, tip)`` for a crop + generic phase.

    Falls back to a readable default if the crop or phase is unknown.
    """
    crop_map = CROP_STAGES.get(crop, {})
    return crop_map.get(phase, (phase.title(), "No stage-specific tip available."))
