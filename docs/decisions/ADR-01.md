# ADR-01 · Routing engine and integration

**Status** Accepted · **Date** 2026-12-20 · **Covers** M1-R06 and M1-R08

## Context

The two audited extracts require legal pedestrian connectivity, stacked-surface endpoint selection, access-aware routing and vertical cues. The prototype must run locally and show both modes on the same graph. Engine-specific capabilities and configuration were compared against the actual High Line and Brooklyn Bridge evidence. [Engine evaluation](../research.md#3-routing-engine-evaluation--integration-analysis)

## Options and disposition

| Option | Disposition |
| --- | --- |
| OpenRouteService plus a wrapper | Its pedestrian profiles, configurable costs and output are useful. The adapter would still need to enforce project-specific surface identity during snapping and provide structural heights and cues. |
| GraphHopper with custom models and encoded values | Retain as a production candidate. It exposes useful cost and snap filters. The prototype would need a Java import extension or adapter for audited continuity and verifiable endpoint selection. |
| Valhalla plus import preparation and an adapter | First production trial. It supports layer hints and runtime pedestrian costs. Its relaxed second pass can reconsider candidates excluded by `preferred_layer`, so the adapter must verify final snaps and traversal. |
| Lightweight Python solver within a hybrid pipeline | Selected for the two extracts. It gives direct control of query behavior and provenance while reusing graph and geometry libraries. |

## Decision

Use a three-stage hybrid pipeline with a Python, NetworkX-backed routing core. Prepare verified surface and connector metadata before search. Enforce it during endpoint correlation and edge traversal. Produce the final walking profile, segment labels and cues from the exact directed edges. Keep the interface between preparation, routing and output neutral about implementation language. [System and data flow](../architecture.md#1-system-and-data-flow)

## Rationale

Preprocessing can repair attribution but cannot enforce a request's surface intent by itself. A postprocessor can explain a route once its snapped endpoints and edge sequence are valid. Owning engine internals through a fork adds maintenance during a two-corridor prototype. The hybrid preserves evidence all the way from the extract to the reported result.

## Consequences

The project owns correctness, deterministic tie-breaking and scaling of the small graph. A production adapter must match the same graph-policy contract, including ordered directed edge identity, endpoint level and hard access rules. Trial Valhalla first and GraphHopper second using equivalent fixtures. If an API cannot preserve the contract, evaluate a supported embedded extension or keep local routing for the affected paths. Engine performance and image size await measurements. [Production adapter and acceptance checks](../research.md#33-integration-architecture-and-adr-01-input)
