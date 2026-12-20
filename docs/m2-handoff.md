# Offline terrain input handoff for M3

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

The M1 `bb_midspan` witness at OSM node `1390643953` reports −1.620000005 m of bare-earth terrain and an unknown walking-surface elevation. M3 needs datum-compatible height controls for both approaches and the interior crest before presenting the bridge climb and descent as an elevation profile. Candidate evidence includes survey or structural drawings that identify the walking deck, or filtered LiDAR returns corroborated against the promenade geometry. Use the [M1 structural elevation methodology](elevation-methodology.md) for the High Line, bridge, and connector cases.
