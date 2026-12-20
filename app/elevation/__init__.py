"""Offline terrain inputs and walking-surface elevation profiles."""

from app.elevation.terrain_input import (
    BoundsCoverageReport,
    OfflineTerrainStore,
    TerrainInputError,
    TerrainLookupResult,
    TerrainRecord,
    load_terrain_input,
)
from app.elevation.structural_anchors import (
    StructuralAnchorError,
    StructuralAnchorStore,
    load_structural_anchors,
)
from app.elevation.structural_model import (
    FUSION_MODEL,
    TERRAIN_MODEL,
    ElevationContext,
    load_elevation_contexts,
)
from app.elevation.profile import (
    ElevationProfile,
    ProfileSample,
    build_elevation_profile,
    compare_models_on_held_geometry,
    sample_profile_at_chainage,
)
from app.elevation.statistics import ElevationStatistics, compute_statistics, summarize_profile_slice

__all__ = [
    "FUSION_MODEL",
    "TERRAIN_MODEL",
    "BoundsCoverageReport",
    "ElevationContext",
    "ElevationProfile",
    "ElevationStatistics",
    "OfflineTerrainStore",
    "ProfileSample",
    "StructuralAnchorError",
    "StructuralAnchorStore",
    "TerrainInputError",
    "TerrainLookupResult",
    "TerrainRecord",
    "build_elevation_profile",
    "compare_models_on_held_geometry",
    "compute_statistics",
    "load_elevation_contexts",
    "load_structural_anchors",
    "load_terrain_input",
    "sample_profile_at_chainage",
    "summarize_profile_slice",
]
