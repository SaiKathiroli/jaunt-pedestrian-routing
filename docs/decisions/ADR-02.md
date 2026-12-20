# ADR-02 · Fair 2D baseline and comparisons

**Status** Accepted · **Date** 2026-12-20 · **Covers** M1-R08 and M1-V09

## Context

The evaluation needs to separate legitimate limits of horizontal routing from a defective graph. OSM already distinguishes many grade-separated ways with disjoint node IDs. The High Line and Brooklyn Bridge audits give concrete cases where a correct graph still allows an endpoint to snap to the wrong surface. [High Line and Brooklyn Bridge crossings](../data-audit.md)

## Options and disposition

| Option | Disposition |
| --- | --- |
| Independently planar-node the 2D graph | Rejected. Artificial junctions would change physical connectivity and make the baseline an invalid control. |
| Use a live third-party routing response as the control | Rejected for the demo. Provider data, access defaults, version and availability would vary independently of the vertical routing features. |
| Use the same local graph and access policy in both modes | Selected. The difference can be explained in terms of endpoint choice, route cost, elevation sources and cues. |

## Decision

`standard_2d` uses nearest eligible edges in horizontal distance, distance-only routing, raw ground terrain samples, OSM highway labels and generic turn cues. Both modes use identical extracts, verified graph topology, radius schedule, direction rules, access and optional step-free filtering. The baseline exposes ignored level hints and preference in its response.

Support two named comparisons. `baseline_vs_elevation_aware` holds coordinates and graph input constant and allows mode-specific snaps and routes. `elevated_vs_street` fixes shared snaps in elevation-aware mode and changes only route preference. For elevation-source analysis, additionally sample the same geometry against terrain and the walking model. [Comparison contract](../architecture.md#43-comparisons), [Profile rules](../architecture.md#35-produce-profiles-and-ordered-navigation-cues)

## Rationale

Keeping one legal graph protects the causal comparison. A route can cost the same or follow the same geometry in both modes, which allows the evaluation to show where profile and explanations differ. Returning snap diagnostics makes route-level differences inspectable.

## Consequences

Actual 2D snaps depend on the chosen coordinates. Validate fixtures against the pinned graph and keep equivalent results visible. Distinguish cost preference from explicit endpoint intent. Candidate coordinates on the street and the deck can also be compared in separate requests with explicit level hints.
