# Milestone 2 handoff to M3

The [Milestone 2 validation report](m2-validation-results.md) records the executed route, graph, and terrain checks. The [JSON evidence](../data/m2-validation-results.json) carries the exact inputs and observed metrics. M3 can use these results as regression baselines.

## Routing interfaces

| Interface | M3 use |
| --- | --- |
| `load_site_graph(site, data_dir)` and `PedestrianGraph` | Load once at startup. Retain the immutable topology, `GraphMetadata`, `graph_version`, physical connector registry, and disjoint crossing evidence. The parent `DirectedEdge` holds source tags, structure and layer evidence, and the unmodified geometry. |
| `Router(graphs).route(RouteRequest)` | Consume `RouteResult` with ordered `TraversedEdge` records, original OSM identifiers and directed fractions, sliced geometry, physical length, weighted cost, class, step-free status, and connector ID. Use the parent edge by `edge_id` for covered-passage tags and `under_structure_id`. Resolve connector status and landing IDs through the graph registry. |
| `Router(graphs).compare(CompareRequest)` | Consume named `CompareResult` arms, actual snap diagnostics, shared graph identity, and the internal first-minus-second `diff`. Keep equal paths visible. When implementing HTTP, apply the public [comparison contract](architecture.md#43-comparisons), including its second-minus-first distance field and per-arm failure envelopes. |
| `SnapResult` and `TraversalDiagnostics` | Preserve the selected edge, fraction, projected coordinate, ambiguity, ordered source ways, physical transfer count, verified connectors, and unresolved notes. Use the route fractions to place profiles and cues along the exact walked geometry. |
| `OfflineTerrainStore` | Load checked site caches during startup. Pair bare-earth lookup with separate walking-surface observations. Keep source, datum, resolution, confidence, and unknown values visible. |

A `no_snap` result carries the endpoint and level intent in its diagnostics. A `no_path` result preserves successful snaps with empty route geometry. An `outside_coverage` result means the endpoint pair is outside the selected graph's coverage. See the [HTTP error contract](architecture.md#44-scenarios-health-and-errors) when wiring these statuses to responses.

## Capability and next use

| Capability | M1 evidence | M2 result | M3 work |
| --- | --- | --- | --- |
| Geographic data and topology | Pinned OSM snapshots and audited crossings | Deterministic graph and projected index, with 42 audited disjoint crossings preserved | Load and expose versioned data at service startup |
| Vertical access | Audited stairs, ramps, and lifts | Verified transfer edges and explicit unresolved access records | Attach defensible connector heights and generate entry and exit cues |
| Standard and aware routing | ADRs and API design | Two policies on one legal directed graph, with paired comparisons and routed OSM provenance | Serialize routes and comparisons and attach the respective ground or walking-surface profile |
| Elevation | Sample evidence and source methods | Offline data contract, terrain lookups, and explicit nulls | Prepare graph-bound terrain caches and reconstruct structurally supported deck profiles |
| Validation | Eight pinned fixture records and graph witnesses | Executable M2 acceptance and separate deferred assertions | Enable each later assertion when its capability is implemented |
| Audio and HTTP | Navigation and public API contracts | Internal path and diagnostic models ready for consumption | Complete classification and ordered cues, and implement `POST /api/route` and `POST /api/compare` |

For profiles, bind on `graph_version` and sample both models at the same positions along the ordered route. Keep physical run separate from effort cost and preserve null walking heights across unsupported intervals. A point lift can have a vertical delta once supported and still has zero horizontal run and null grade. Use the [classification, profile, and cue rules](architecture.md#3-routing-classification-and-cues) when assembling public responses.

## Offline terrain input

M2‑T03 delivers the terrain input contract and offline reader under M2‑R11 and M2‑D06. The pinned [M1 evidence file](../data/elevation-samples.json) contains twelve observed terrain samples. [The M2‑V11 tests](../tests/test_terrain_input.py) exercise validation, no-data handling, graph bounds, and local lookup.

## Runtime contract

Load a local file with `app.elevation.load_terrain_input(path)`. It returns an immutable `OfflineTerrainStore` or raises `TerrainInputError` with the file path and validation error.

| Operation | Result |
|---|---|
| `get_sample_evidence(site=None)` | Original-order sparse records with optional site filtering. |
| `lookup_ground_terrain(coord, site, tolerance_m=2.0)` | Terrain elevation or `None`, with confidence, datum, source identifier, and contributing record IDs. The tolerance applies in sample mode. |
| `validate_graph_coverage(graph.metadata)` | Graph and terrain bounds, uncovered margins in degrees, OSM snapshot and graph-version agreement, storage mode, and count of no-data records. |
| `get_provenance_metadata()` | JSON-ready source, datum, resolution, timestamp, limitations, asset IDs and their hashes when supplied, and the loaded file's SHA‑256. |

Normalized JSON uses schema version `1.0`, a UTC generation timestamp, explicit `meters`, a declared vertical datum, source name and identifier, nominal source resolution or `null`, and WGS84 bounds with named `south`, `west`, `north`, and `east` fields. Each record has a unique ID, a site, a WGS84 point, a surface class, confidence, and separate nullable terrain and walking-surface elevations. Provenance can retain source URLs, source resolution, uncertainty, and OSM references. `vertical_datum_verified` and `vertical_datum_note` carry any datum assumption through ingestion and lookup.

| Storage mode | Lookup and coverage |
|---|---|
| `evidence_samples` | Exact or nearest same-site sample within the requested tolerance. Ties use record ID. A sample envelope reports the extent of those points and leaves `covered` false. The M1 file is adapted in memory. Its source specifies NAVD88 as expected for these NYC responses, with no per-response datum returned by EPQS. |
| `regular_grid` | One site and one graph version. Supply one record per point on a complete, evenly spaced latitude/longitude lattice with boundary points exactly matching the declared bounds. Lookup uses bilinear interpolation. A query on a post returns that post, and a query on a row or column uses only the contributing posts. Any no-data contributor returns `None`. `covered` confirms the grid extent encloses the matching graph. Internal no-data records are reported separately. |
| `node_lookup` | One site and one graph version, with exact coordinate matches and no interpolation. The cache does not certify continuous coverage. |

For these NYC inputs, the reader normalizes provider no-data values at or below −999 m or at or above 9000 m to `null`. It preserves valid negative values and true zero. The terrain lookup reads the bare-earth field. Graph construction and terrain queries both run with local files, and the reader leaves graph height fields untouched.

## Prepare site caches for M3

1. Load each pinned graph with `load_site_graph(site, "data")` and take `metadata.bounds`, `metadata.graph_version`, and `metadata.snapshot.sha256` from it. Use the full reported graph extent, including OSM ways that extend beyond the original query rectangle. Add about 50 m on each side. In a local metric projection this is a 50 m buffer on the bounds. In WGS84, use approximately `50 / 111195` degrees latitude and divide that amount by the cosine of the site's midpoint latitude for longitude.
2. Obtain versioned 3DEP 1 m bare-earth DEM tiles that cover the buffered bounds. Record product and tile identifiers, acquisition and release metadata where available, the published CRS and vertical reference, and each input file's SHA‑256. Read the raster's no-data mask. The 1 m source product uses NAVD88 metres. [USGS 3DEP 1 m DEM catalog](https://data.usgs.gov/datacatalog/data/USGS%3A77ae0551-c61e-4979-aedd-d797abdcde0e)
3. Choose a cache spacing such as 25–50 m and derive counts from each buffered extent. Generate uniform axes between the chosen WGS84 limits, include both endpoints, and reuse the exact boundary coordinates in `coverage_bounds`. Transform each point into the raster's native CRS and sample the pinned raster locally using one documented method. Keep the grid spacing distinct from the native raster resolution. Preserve unsupported cells as explicit `null` records. Store the sampling method, grid spacing, source assets, and known coverage gaps in provenance.
4. If local USGS tiles are unavailable, use the NYC 2017 1-foot bare-earth DEM with its published State Plane horizontal CRS and NAVD88 Geoid 12B reference. Convert vertical US survey feet to metres using `1200 / 3937` and disclose the source change. For an EPQS development-time fallback, cache the raw responses and raster IDs for a coarser grid, record resolution and datum limitations, and make retries bounded. [NYC bare-earth DEM metadata](https://github.com/CityOfNewYork/nyc-geo-metadata/blob/main/Metadata/Metadata_BareEarthDigitalElevationModel.md) · [USGS EPQS accuracy and coverage](https://www.usgs.gov/faqs/how-accurate-are-elevations-generated-elevation-point-query-service-national-map)
5. Write `data/terrain-cache-<site>.json` with the graph version and OSM snapshot hash. Reload it through the terrain store and check the coverage report against the same graph. Check valid zero, coastal negative values, missing cells, exact boundary samples, and representative interpolated points against the captured source. Ship the verified cache as a local application asset. The acquisition step runs before packaging.

## Brooklyn Bridge walking-surface risk

The M1 `bb_midspan` witness at OSM node `1390643953` reports `-1.620000005` m of bare-earth terrain and an unknown walking-surface elevation. M3 needs datum-compatible height controls for both approaches and the interior crest before presenting the bridge climb and descent as an elevation profile. Candidate evidence includes survey or structural drawings that identify the walking deck, or filtered LiDAR returns corroborated against the promenade geometry. Use the [M1 structural elevation methodology](elevation-methodology.md) for the High Line, bridge, and connector cases.

## Open risks and follow-up

| Priority | Evidence and impact | Follow-up |
| --- | --- | --- |
| High | The Brooklyn Bridge midspan walking-surface height is unknown. The final bridge profile needs source-backed coverage of the climb, crest, and descent. | Acquire walking-deck controls in a compatible datum, document uncertainty, and verify profiles on S3 and S6. |
| Medium | The West 28th Street stairs join a mapped carriageway at the lower endpoint. The separately mapped sidewalk shares no junction there. The accepted S2B elevated route uses West 18th Street and West 26th Street. The audit recorded a temporary closure notice for West 26th Street. | Name the routed facilities in cues. Keep the West 28th Street connector unresolved and make the static availability caveat visible. |
| Medium | The M1 and M2 personal viva checks remain pending. The automated technical gates are tracked separately in the validation report. | Complete the personal checks before final technical review. |
| Continuing | The isolated West 23rd Street lift and West 34th Street spur have no verified transfer. The West 14th Street elevator is mapped with two landings and its current operating status is unverified. | Preserve connectivity and availability distinctions in the HTTP response and UI. |

## Milestone 2 completion tracker

The [technical exit gates](m2-validation-results.md#technical-exit-gates) record the executable evidence behind the checked items.

- [x] Reviewed M1 architecture, ADRs, and fixture schema.
- [x] Verified the project scaffold and typed records.
- [x] Verified both pinned dataset snapshots.
- [x] Verified pedestrian access filtering.
- [x] Preserved disjoint audited crossings.
- [x] Modeled mapped stairs, ramps, and resolved lifts.
- [x] Preserved unresolved elevator and spur evidence.
- [x] Verified covered passages and controlled tag omission.
- [x] Verified the spatial index and level-aware snapping.
- [x] Verified the fair standard 2D baseline.
- [x] Verified elevation-aware cost and preferences.
- [x] Verified step-free routing constraints.
- [x] Verified ordered paths, exact geometry, and provenance.
- [x] Verified non-preset routes and failure cases.
- [x] Verified the offline terrain input interface.
- [x] Executed M2 assertions for all eight fixtures.
- [x] Verified independent graph regressions and route invariants.
- [x] Recorded validation evidence and open risks.
- [x] Documented and checked the M3 handoff contract.
- [ ] Personal M2 Exit Viva completed by the developer.

## M2 Exit Viva

| # | Question | Evidence to cite in your answer |
| --- | --- | --- |
| 1 | How does a pinned OSM extract become a routable pedestrian graph? | Manifest verification, preserved node and way IDs, directed legal edges, and indexed metric geometry. |
| 2 | Why are nearby lines or nodes insufficient to form a junction? | The West 19th Street deck and road overlap in projection and have disjoint OSM node IDs. |
| 3 | How do you represent a point elevator? | Two physical landing states, directed transfer edges, zero horizontal distance, and a positive route cost. |
| 4 | Why is West 14th Street routable through the lift while West 23rd Street remains unresolved? | The first has both mapped approaches. The second has zero incident OSM ways. |
| 5 | How do missing bridge or layer tags get recovered? | Corroborated elevated neighbors or an audited passage, a retained inference reason, and unchanged topology. |
| 6 | What happens when an endpoint falls inside a long edge? | Projection, mode and level ranking, ambiguity diagnostics, and the query-local directed fraction overlay. |
| 7 | What makes the standard baseline fair? | The same graph, access rules, and one-way topology, with horizontal snapping and distance-based cost plus a small lift charge. |
| 8 | How do preferences shape the route? | Soft costs change traversal after eligibility checks. The S2B preference arms share both snaps. |
| 9 | What does a step-free result guarantee about accessibility? | The modeled path excludes blocked or unresolved links. Discuss uptime, closures, kerbs, widths, and missing measured grades separately. |
| 10 | How do distance and generalized cost differ? | One sums walked horizontal geometry. The other is the objective in equivalent metres, including class weights and transfer effort. |
| 11 | What shows the solver works beyond the presets? | Non-preset and reversed routes, exact source edge provenance, a controlled no-path case, tampered-data rejection, and offline execution. |
| 12 | Which M2 outputs does M3 directly consume? | The versioned graph, ordered route and comparison traces, navigation-relevant diagnostics, and the offline terrain interface. |
