# ADR-04 · Graph topology, endpoint snapping and cost

**Status** Accepted · **Date** 2026-12-20 · **Covers** M1-R08 and M1-V10

## Context

One horizontal position can correspond to several paths. The High Line has missing structure tags and point elevators with differing connectivity. Brooklyn Bridge has distinct pedestrian, bicycle and vehicle corridors plus stairs and a step-free approach. The route needs to identify the exact walked edge and transfer. [Real-world audit](../data-audit.md)

## Options and disposition

| Option | Disposition |
| --- | --- |
| Route on a raw edge-only graph with a nearest-edge search | Rejected as the elevation-aware design. It leaves implicit surface continuity and point lift landings unresolved. |
| Use a 3D mesh or detailed indoor model | Rejected for the outdoor corridor prototype. The extracts support an attributed walkable network and targeted surface observations. |
| Build a directed 2.5D multigraph with verified transfers | Selected. Current evidence can be represented explicitly while preserving OSM topology. |

## Decision

Keep local surface IDs, source tags and audited inference. Never insert a junction from a projected overlap alone. Split a point elevator into distinct landing states only when both interfaces and access are supported. Preserve direction, parallel edges and complete source-edge history. In elevation-aware mode, explicit level hints are hard candidate filters. Auto mode uses a documented ground prior with diagnostics. Use independent endpoint hints, request-local snap splits, Dijkstra and nonnegative class and vertical costs. Apply the same step-free eligibility policy to both modes. [Node and edge contract](../architecture.md#2-graph-and-provenance), [Snapping](../architecture.md#32-snap-endpoints-and-preserve-direction), [Cost model](../architecture.md#33-search-and-cost)

## Rationale

Verified graph boundaries prevent accidental vertical shortcuts. Surface-aware snapping addresses a separate error at the start or end of a route. Edge-level provenance lets validation explain whether the selected route used a legitimate stair, ramp or elevator. Explicit effort terms and preference weights allow a ground route to win a short trip without a hardcoded trip-length exception.

## Consequences

An explicit hint may return no compatible snap. Ambiguous auto requests expose the selected level and nearby alternatives. A modeled step-free route still has limits in live availability and measured grade. The cost weights are initial settings. Validate routing and connector identity on T09 scenarios before tuning them.
