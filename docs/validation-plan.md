# Validation scenarios and Milestone 2 handoff

The eight fixtures cover six scenario groups from the assignment. Each request uses the T08 API contract and pins its map witnesses to the T03 snapshots. M1 preflight checks the underlying data and candidate paths. M2–M4 will run the actual routing, profile and cue assertions. [Machine-readable fixtures](../data/scenarios-fixtures.json), [HTTP contract](architecture.md#4-http-api-contract)

## 1. NYC scenario fixtures

| ID | Scenario and API request | M1 evidence |
| --- | --- | --- |
| S1 | Gansevoort deck → West 23rd Street deck. Compare standard 2D and elevation-aware. | A deck-only trace connects the two exact nodes through Chelsea Market and the West 19th Street viaduct. Both endpoints are elevated so this isolates staying on the park. [High Line evidence](data-audit-high-line-evidence.md) |
| S2A | West 19th Street ground overlap → West 28th Street deck. Compare standard 2D and elevation-aware. | West 19th Street road and deck have disjoint node IDs. A mapped sidewalk lies about 6 m from their projected crossing. The audit has verified topology at nearby stairs, including West 18th and West 23rd streets. [Crossing and access](data-audit.md#a2--crossings-and-the-west-19th-street-comparison) |
| S2B | That same West 19th Street overlap → ground sidewalk near West 28th Street and Tenth Avenue. Compare elevated and street preferences. | The ground-side destination is on a mapped sidewalk. An independent ground trace connects the area, and audited access points link the two corridors. The West 28th Street staircase joins the road in the extract, where the sidewalk is separate. Its sidewalk join remains an implementation check. [West 28th Street access trace](data-audit-high-line-evidence.md#access-traces) |
| S3 | Centre Street sidewalk → DUMBO at Washington and Prospect streets. Compare standard 2D and elevation-aware. | The site audit traces 1,858.0 m through the main wooden span and the three staircase ways at the DUMBO exit. [Brooklyn Bridge route proof](data-audit-brooklyn-bridge-evidence.md#end-to-end-pedestrian-routes) |
| S4A | West 18th Street → West 19th Street on ground-side sidewalks near Tenth Avenue. Compare standard 2D and elevation-aware. | The pinned sidewalk and crossing ways form a 60.0 m ground trace between these exact nodes. [High Line crossing evidence](data-audit-high-line-evidence.md#geometric-street-crossings) |
| S4B | Pearl Street sidewalk → South Street vicinity on the ground beneath or beside the Manhattan approach. Compare standard 2D and elevation-aware. | A shared-node sidewalk and crossing trace connects the two selected ground nodes in 299.3 m. Pearl and South have audited projected crossings. The Manhattan Water Street candidate had no confirmed centreline intersection. [Brooklyn Bridge crossings](data-audit-brooklyn-bridge-evidence.md#projected-crossings) |
| S5 | West 14th Street lower elevator approach → Chelsea Market deck, step-free. Run the related import regressions separately. | The West 14th Street elevator point joins two audited approaches. The West 23rd Street elevator point has zero incident ways. Preserve the actual `covered=building_passage` corridor and test missing tags on a controlled copy. [Access traces](data-audit-high-line-evidence.md#access-traces), [Structural tag evidence](data-audit-high-line-evidence.md#missing-tags-and-building-passages) |
| S6 | Centre Street sidewalk → Tillary and Adams streets, step-free. | The site audit traces 2,373.0 m across the span and through the marked crossing and landing, with zero stairs. The DUMBO stairs provide no step-free deck transfer. [Tillary route proof](data-audit-brooklyn-bridge-evidence.md#end-to-end-pedestrian-routes) |

## 2. Automated pass criteria

Require success for each positive route or comparison arm. Across both modes, require ordered edge provenance, zero illegal access edges and zero transfers created at projected crossings. When a route visits a stacked surface, every transfer changes surfaces through an audited connector. Exclude the Brooklyn Bridge roadway and bicycle-only way sets from pedestrian traversal. Step-free requests additionally require zero blocked or unresolved transfers. These checks apply to the underlying path even when a baseline response uses raw OSM labels.

| ID | Routing and graph checks for M2 | Elevation and cue checks for M3–M4 |
| --- | --- | --- |
| S1 | Elevated snaps at both ends. Distance 900–1,200 m, at least 95% on the deck and zero transfers. | At the West 19th Street witness, the profile checks use 10.8–11.8 m for the candidate deck and 1.7–2.7 m for terrain on the same horizontal geometry. These regression windows are centred on the T07 observations and do not represent survey confidence. |
| S2A | Origin `ground` with ambiguity flagged, destination `elevated`, and at least one verified transfer. The 2D mode can select either nearby level through ordinary horizontal ranking. | At least one vertical entry cue. Verify the cue occurs before the first ascent or lift ride onto the park. |
| S2B | Identical snaps and graph version in both arms. Elevated preference uses the deck for at least 40% of its path and includes at least two verified transfers. The street arm has zero transfers and uses only street or underpass edges. | Elevated arm emits entry and exit cues. Keep partial profile comparisons visible and use the measured geometry and source provenance to interpret any reported height difference. |
| S3 | Both modes use wooden span way [375157261](https://www.openstreetmap.org/way/375157261). The elevation-aware path is 1,600–2,200 m and uses exactly the three audited DUMBO stair ways. | Near the span witness, terrain falls within −2.12 to −1.12 m around the recorded −1.62 m. Walking height there is null with the T07 inputs. The exit cue identifies the stair descent when supported. Update the walking-height check only alongside a qualified source and its graph version. |
| S4A | Both elevation-aware snaps are ground. Only street or underpass edges, zero transfers, 45–200 m. | Ground profile and ordinary instructions. Emit underpass context only where the walked segment has independent stacking evidence. |
| S4B | Both elevation-aware snaps are ground. Only street or underpass edges, zero transfers, 180–450 m. | The lower route carries ground terrain at its supported positions. A nearby bridge alone does not create an underpass cue. |
| S5 | West 14th lift is used, with zero stairs and covered deck classified as `elevated-path`. Independent graph checks require two lift landing states, no West 23rd transfer, no invented West 34th spur access, and continuity on the controlled omission. | Point lift grade is null. Its entry cue specifies an elevator action, and an unresolved height produces no numeric delta in the cue. |
| S6 | Ground snaps, 2,100–2,700 m, main wooden span, Tillary marked crossing and landing, and zero stair ways. | Check the exit label and any supported grade in the profile. The step-free result is a statement about mapped connectivity. |

The fixtures use T08 request bodies verbatim under `request`. The API preset list projects `id`, `title`, `description`, `site`, `endpoint` and `request` from each record and supplies the loaded graph version. Tests also read `witnesses`, `checks` and `graph_regressions`. Reject fixture/evidence mismatches rather than running against a different snapshot silently.

- `checks` identify the first milestone that can evaluate each assertion, the result arm, an observed metric and its expected value. `route` means the single route. Comparison arms use T08's response keys and `comparison` refers to both arms together. Supported literal comparisons are `equals`, `gte`, `between_inclusive`, `contains_all`, `intersects` and `subset_of`.
- Derive `snapped_surface_kinds` and origin ambiguity from snapping diagnostics, and `identical_snaps` from the two selected edges and positions. Derive distance and class shares from the physical traversed segment lengths. Count verified transfers by physical connector ID and unique stair ways by source ID. Derive OSM way and elevator-node IDs from directed-edge provenance. `covered_passage_class` checks the covered ways used by S5. Compare cue metrics to the ordered event list.
- For M3 height witnesses, sample the named surface and terrain along the same audited line. Use the West 19th Street projected point in the USGS samples and the Brooklyn Bridge point at [node 1390643953](https://www.openstreetmap.org/node/1390643953). An unknown expected height must be explicitly null in the result. [Terrain witnesses](../data/elevation-samples.json), [Lidar and datum rules](elevation-methodology.md#classified-lidar-spot-checks)
- For the controlled omission, remove only the named tags from a temporary copy of the specified way. First exercise the failure of assigning every missing layer to ground, then verify recovery with audited continuity and unchanged junctions. Keep this mutation out of the public API and the pinned extracts. The real West 34th Street spur remains a separate negative regression.

## 3. Prioritized Milestone 2 plan

**Goal** Build and verify the pedestrian graph and routing core for the two pinned sites. The 240 minutes below are planning estimates. Use measured progress to update sequencing. The full elevation and application outputs follow the T08 phase boundaries. [Architecture and code boundaries](architecture.md#5-component-boundaries-deployment-and-limitations)

| Priority | Task and estimate | Dependencies | Deliverable and completion check |
| --- | --- | --- | --- |
| 1 | M2-T01 · Project scaffolding and graph models · 30 min | T08 and this handoff | Add the `app/` and `tests/` structure, pin dependencies and establish typed graph/fixture records. A local import and fixture-schema smoke check pass. |
| 2 | M2-T02 · OSM import, pedestrian topology and annotations · 90 min | T01, pinned manifests, T04/T05 | Produce the immutable, evidence-bearing graph and geometry index for both sites. Verify disjoint projected crossings, corridor access filters, resolved and unresolved lift cases, covered passages and audited surface continuity. |
| 3 | M2-T03 · Prepare offline ground inputs · 30 min | T07, projected graph bounds from T02 | Confirm the terrain cache schema and a repeatable extraction command against source metadata. Preserve the live samples as evidence. M3 builds the route-wide cache and structural anchor asset using versioned sources. |
| 4 | M2-T04 · Snap and route in both modes · 60 min | T02, cache interface from T03 | Implement shared graph access and cost policy, exact directed edge paths, level hints, snap diagnostics and the two comparison policies. Run without external runtime elevation lookups. |
| 5 | M2-T05 · Routing and graph regressions · 30 min | T02 and T04 | Execute the M2 assertions for all eight fixtures and the controlled omission. Record failures and evidence. Pass the core dataset and graph regressions before using the results as M3 input. |

### Risk register

| Risk | Trigger | Mitigation or fallback |
| --- | --- | --- |
| R01 · Portal or sidewalk link is disconnected | A reviewed approach fails an ordered node trace or depends on a separately mapped roadway sidewalk connection. | Confirm existing access ways and distinguish a missing link from a closed or restricted portal. Select an already verified alternative when the scenario permits, or record the failure and the evidence needed for a targeted repair. |
| R02 · EPQS is throttled or changes its source | Rate errors repeat, raster ID changes or grid size is unsuitable. | Preserve the committed evidence. Use a versioned local 3DEP GeoTIFF for offline batch sampling and record the datum and metadata. |
| R03 · Vehicle or protected bike geometry enters the walking graph | A path includes a way from the audited forbidden sets. | Exclude those ways at import and validate path provenance on S3 and S6. Preserve expressly shared Tillary links and the pedestrian signalized crossing. |
| R04 · Horizontal baseline picks the correct surface | Baseline and elevation-aware return the same snap at an overlapping location. | Report the observed result. Use explicit level cases and held-geometry profile comparisons to reveal what changed. |
| R05 · Structural extremum or lift height remains unknown | A crown or lift endpoint lacks a compatible observation. | Preserve the null profile gap and suppress unsupported numeric guidance. Acquire independent walking-surface evidence before updating the fixture. |
| R06 · A preference fails to produce the desired routing contrast | S2B returns equivalent paths or the street route still uses the deck. | Check shared snaps, actual portal connectivity and generalized cost terms. Tune stage parameters transparently and rerun the other fixtures. |
| R07 · Elevator operations or accessibility data are incomplete | A lift has an unverified interface, uncertain operating status or a blocked approach. | Reject unsupported graph transfers. Report the scope of modeled step-free access and keep live status outside the static fixture result. |

## 4. Milestone 1 verification and exit

**Technical exit** All twelve M1 verification gates were checked. The eight fixtures and their graph witnesses are ready for implementation. Individual route results, profile metrics, cue outcomes and live accessibility in the eventual application await the corresponding stages.

| Gate | Evidence | Result |
| --- | --- | --- |
| M1-V01 · Domain analysis | [Distinct surface, topology, snapping and elevation problems](research.md#1-domain--vertical-pedestrian-routing-problem-analysis) | Pass |
| M1-V02 · OSM model | [OSM elements and tag interpretation](research.md#2-openstreetmap-multi-level-pedestrian-data-model) tied to both audits | Pass |
| M1-V03 · Data authenticity | `scripts/acquire_data.py` verified both manifest hashes and pinned source metadata. [Manifest](../data/manifest.json) | Pass |
| M1-V04 · Data completeness | Both XML extracts parsed with zero unresolved way-node refs and covered all manifest landmarks. | Pass |
| M1-V05 · High Line network | Site regenerated with 55 deck/park links, 30 projected disconnected crossings, 16 mapped connections, four review candidates and three unresolved points. [High Line evidence](data-audit-high-line-evidence.md) | Pass |
| M1-V06 · Brooklyn Bridge network | Site regenerated with 26 promenade ways, 12 disconnected projected crossings and two reachable reviewed crossings. User confirmed the Brooklyn Bridge map browser check. [Brooklyn Bridge evidence](data-audit-brooklyn-bridge-evidence.md) | Pass |
| M1-V07 · Engine decision | Four candidates, ten dimensions and an evidence-backed hybrid decision. [Evaluation](research.md#3-routing-engine-evaluation--integration-analysis), [ADR-01](decisions/ADR-01.md) | Pass |
| M1-V08 · Elevation feasibility | A live scratch recheck matched all twelve committed 1 m EPQS point payloads. [Capture](../data/elevation-samples.json), [Methods and limits](elevation-methodology.md) | Pass |
| M1-V09 · Fair baseline | Identical legal topology and controlled comparisons. [ADR-02](decisions/ADR-02.md) | Pass, design verified |
| M1-V10 · Architecture readiness | System and API contract with five accepted ADRs. [Architecture](architecture.md) | Pass, design verified |
| M1-V11 · Scenario readiness | Coverage of all six scenario groups, snapshot-bound coordinates, OSM witness checks and quantitative targets for upcoming tests. [Fixture file](../data/scenarios-fixtures.json) | Pass, preflight verified |
| M1-V12 · Implementation readiness | Five ordered implementation tasks with dependencies, exit conditions and a risk register. [M2 plan](#3-prioritized-milestone-2-plan) | Pass, handoff ready |

The integrity command and separate site audit commands were run from the repository root. Both audit runs reproduced the committed artifacts. The live elevation check used a scratch copy so the pinned capture and its acquisition timestamp stayed intact.

```sh
python scripts/acquire_data.py
python scripts/inspect_data.py --site high-line
python scripts/inspect_data.py --site brooklyn-bridge
```

`python scripts/verify_elevation_sources.py` refreshes the samples against the live service. Use a scratch checkout for a recheck when the committed evidence should remain pinned.

### Definition of done

| # | Completion item | State |
| ---: | --- | --- |
| 1 | Problem and vertical-routing fundamentals documented | Pass · V01 |
| 2 | OSM concepts, tags and connector semantics documented | Pass · V02 |
| 3 | Real High Line extract acquired and validated | Pass · V03–V04 |
| 4 | Real Brooklyn Bridge extract acquired and validated | Pass · V03–V04 |
| 5 | Both networks and access points inspected | Pass · V05–V06 |
| 6 | Routing engine alternatives evaluated | Pass · V07 |
| 7 | Elevation sources and structural methodology verified | Pass · V08 |
| 8 | Fair baseline and route costs defined | Pass · V09–V10 |
| 9 | Architecture and technology decisions recorded | Pass · V10 |
| 10 | Data provenance and limitations documented | Pass · V03–V08 |
| 11 | Validation fixtures prepared with outcome checks | Pass · V11 |
| 12 | M2 task order and risk register prepared | Pass · V12 |
| 13 | Personal technical understanding demonstrated | Pending personal viva |

### Personal exit viva

Answer each prompt in your own words. A practical answer connects the claim to a site witness, a graph invariant, or a planned assertion. Record sign-off after the answers are reviewed.

1. Why is vertical pedestrian routing more than an elevation-data problem?
2. What do OSM `layer`, `level` and `ele` mean, and where does each belong in the design?
3. Why should paths that cross on a map only connect where there is compatible topology?
4. Why can the same latitude and longitude represent two different walking surfaces?
5. What do ORS, GraphHopper and Valhalla already support for this problem?
6. What changes between the fair standard 2D baseline and elevation-aware routing?
7. Why can bare-earth terrain and a highest-hit lidar surface both miss the actual walking height?
8. Why choose the hybrid Python prototype, and what would a Valhalla or GraphHopper adapter need to preserve?
9. How should the graph handle missing `layer` or `ele`, and points tagged `highway=elevator` with or without mapped landings?
10. How will the fixtures demonstrate reusable routing and prove a meaningful fix on real data?
