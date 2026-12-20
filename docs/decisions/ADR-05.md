# ADR-05 · API, visualization and deployment

**Status** Accepted · **Date** 2026-12-20 · **Covers** M1-R08 and the prototype delivery requirements

## Context

The reviewer needs one local startup command, a JSON API for a route and two kinds of comparison, and enough visual context to interpret routing, heights and cues. The same data and behavior should be accessible from the UI and the command line.

## Options and disposition

| Option | Disposition |
| --- | --- |
| A routing service, database, separate frontend build and proxy | Rejected for the two extracts. Independent services add deployment and data synchronization work. |
| CLI or raw GeoJSON alone | Adequate for inspecting data. A local comparison page makes snaps, access points, profile gaps and cues easier to see together. |
| Single Python web service with bundled data and static UI | Selected. One process can provide the typed API and local visualization. |

## Decision

Use Python 3.11 with FastAPI and Pydantic v2, NetworkX for the graph and Shapely for the projected geometry index. Serve lightweight HTML with bundled Leaflet and Chart.js assets and local vector context. Package required graph, terrain and scenario assets in one Docker Compose service on port 8000. Expose `/api/route`, `/api/compare`, `/api/scenarios`, `/api/health` and the same-origin UI. Return errors and partial profiles explicitly. [HTTP contract](../architecture.md#4-http-api-contract), [Deployment boundaries](../architecture.md#5-component-boundaries-deployment-and-limitations)

## Rationale

A single versioned service provides consistent results for the reviewer and keeps the demo reproducible. Bundled dependencies remove reliance on a browser CDN, live tile server or elevation fetch after startup. A shared preset contract lets the UI and fixture runner call the same endpoints with the same input.

## Consequences

Bundle frontend licenses and attribution with the static assets. The initial image build can fetch pinned dependencies. The loaded image must start and serve all required views offline. Test readiness, JSON behavior and the comparison view during implementation, and record observed startup and latency before publishing performance claims.
