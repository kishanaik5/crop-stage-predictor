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


def stage_for(crop: str, phase: str) -> Tuple[str, str]:
    """Return ``(stage_name, tip)`` for a crop + generic phase.

    Falls back to a readable default if the crop or phase is unknown.
    """
    crop_map = CROP_STAGES.get(crop, {})
    return crop_map.get(phase, (phase.title(), "No stage-specific tip available."))
