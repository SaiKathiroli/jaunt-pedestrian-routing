# ADR-03 · Elevation sources and uncertainty

**Status** Accepted · **Date** 2026-12-20 · **Covers** M1-R07 and M1-R08

## Context

T07 verified twelve USGS terrain samples. The East River sample near Brooklyn Bridge midspan was −1.62 m, while the 2017 lidar spot check produced no nearby midspan returns in the sampled tile. High Line returns support local deck estimates, and upper DUMBO has a candidate height that needs surface confirmation. The OSM extracts have sparse connector measurements and no deck `ele` observations. [T07 methodology and measured evidence](../elevation-methodology.md)

## Options and disposition

| Option | Disposition |
| --- | --- |
| Use bare-earth DEM alone | Rejected for walking heights. It is appropriate for verified at-grade paths and the terrain baseline. |
| Use highest-hit DSM or an unfiltered point cloud at runtime | Rejected. It can select vegetation, girders or road decks and adds bulk data to the runtime. Targeted class and alignment checks remain useful offline. |
| Infer heights from OSM tags alone | Rejected as the primary method. Explicit tags can support known surfaces and connectors. Local stack is ordinal and omissions are common. |
| Fuse ground terrain, structural controls and connector transitions | Selected. Match each observation to a surface, location and reference before sampling it on the route. |

## Decision

Cache versioned 3DEP terrain locally. Use NAVD88 metres for NYC output, and preserve source reference, datum, uncertainty and compatible structure chainage. Generate structural profiles only across supported controls. Use endpoint-constrained grades for linear connectors and a discrete delta with null grade for a point lift. Use evidence in this order, verified survey or filtered lidar, corroborated OSM elevation, validated connector estimates, and documented local bounds or unknown. [Three-case model](../elevation-methodology.md#4-three-case-walking-surface-model)

## Rationale

An elevation near the true walking height requires evidence for the surface itself. Navigational clearance and a roadway-to-promenade offset refer to distinct physical quantities. The planned model therefore carries the separate observations and leaves unsupported heights or grades null.

## Consequences

Unresolved profile intervals and ascent totals can accompany a valid route. Audio omits numerical changes when the evidence is insufficient. M3 builds `data/elevation-cache.json` and `data/structural-anchors.json` from reviewed data. Source uncertainty propagates to grade and cue decisions rather than being replaced by a corridor-wide error guarantee. [Profile contract](../architecture.md#35-produce-profiles-and-ordered-navigation-cues)
