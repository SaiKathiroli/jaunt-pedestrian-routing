# M3 handoff to M4

M3 delivers a computed, structure-aware route API. M4 builds the offline UI on top of it and closes the five deferred cue checks through the API. The UI renders what `app/api` returns: it never computes heights, draws straight-line geometry or hardcodes routes or cues. [M3 validation results](m3-validation-results.md) · [API notes](m3-api.md) · [T08 contract](architecture.md#4-http-api-contract) · [Contract lock](m3-contract-lock.md)

Every JSON example below was captured from the live app at the M3 exit commit. The examples are shortened with `…`, but no value was edited.

## 1. Runtime and HTTP contract

```
pip install -e ".[dev]"
uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

- `JAUNT_DATA_DIR` overrides the data directory. Startup loads both graphs, the elevation assets and the presets once, which takes about 25 s. `GET /api/health` returns 503 until it finishes.
- `GET /` is unused, so M4 can mount its same-origin static UI there. OpenAPI and docs pages are disabled, so no CDN asset is ever requested, and the M4 UI must ship its own libraries (Leaflet, Chart.js) locally.
- The service has four endpoints: `GET /api/health`, `GET /api/scenarios`, `POST /api/route` and `POST /api/compare`. Request bodies reject unknown fields. All numbers are finite or `null`.

```json
{"status":"ready","manifest_status":"verified","sites":{
 "high-line":{"graph_version":"88b520b2ebd0c36962321d1361de55a19a6a1bc25788d95c351063996fe48aee","node_count":6737,"directed_edge_count":15885,"elevation_status":"available"},
 "brooklyn-bridge":{"graph_version":"4628016fc082137d14d16ceddf6bac15c583f9097f241923db17c5a5c31b5f8d","node_count":15920,"directed_edge_count":35447,"elevation_status":"available"}}}
```

`elevation_status: "available"` only means both elevation assets bind to the live graph. It does **not** promise a complete profile: the Brooklyn Bridge main span is a Tier 4 gap inside a valid asset. Route-completeness badges must read each route's `summary.profile_complete` and `warnings`.

## 2. Scenario presets

`GET /api/scenarios` returns `{"scenarios": [...]}`. Each row has `id`, `title`, `description`, `site`, `graph_version`, `endpoint` and `request`. S1, S2A, S2B, S3, S4A and S4B post to `/api/compare`; S5 and S6 post to `/api/route`. The UI should send each `request` to its `endpoint` unchanged and keep no copy of the payloads in JavaScript. Before startup completes, the list is empty.

```json
{"id":"S5","title":"Use a verified elevator and preserve a covered elevated path","site":"high-line",
 "graph_version":"88b520b2…fe48aee","endpoint":"/api/route",
 "request":{"site":"high-line","origin":{"lat":40.7419342,"lon":-74.0079124},"destination":{"lat":40.7432546,"lon":-74.0070436},
            "origin_level":"ground","destination_level":"elevated","step_free":true,"mode":"elevation_aware","preference":"auto"}}
```

## 3. Geometry, segments and coordinate order

- `geometry` is a GeoJSON `FeatureCollection` of 2D positions in **`[lon, lat]`** order, with no third ordinate. Features are `LineString`s, except a zero-run point lift, which is a **`Point`** (S5). The map layer must draw both.
- `snapping_diagnostics.origin|destination.snapped_latlon` is the opposite order, **`[lat, lon]`**.
- `segment_index` links `geometry.features[k]`, `segments[k]` and every `elevation_profile[]` sample on that segment. Use it for hover and click highlighting.

```json
{"type":"Feature","geometry":{"type":"Point","coordinates":[-74.0079248,40.7419164]},
 "properties":{"segment_index":1,"segment_class":"elevator","name":null,"length_m":0.0,"effective_layer":null,
               "elevation_start_m":null,"elevation_end_m":null,"grade_pct":null,"osm_way_ids":[]}}
```

```json
"snapping_diagnostics":{"origin":{"requested_level":"ground","snapped_latlon":[40.7419342,-74.0079124],"snap_distance_m":0.0,
 "selected_edge_id":"high-line:1054120756:0:f","surface_kind":"ground","effective_layer":0,"nearest_ground_m":0.0,
 "nearest_elevated_m":2.24,"vertical_ambiguity_detected":true}, …}
```

## 4. Elevation profile and chart rules

Each sample has `distance_m`, `segment_index`, `elevation_m`, `ground_dtm_m`, `grade_pct`, `confidence`, `source_ref` and `range_m`. Samples are at most 5 m apart.

1. **Break the line wherever `elevation_m === null`.** Never connect across a gap and never draw `null` as `0`. The Brooklyn Bridge main span (way `375157261`) is null for about 455 m on S3 and S6.
2. **Repeated `distance_m` values are a vertical step.** Draw them as a vertical segment, as for the S5 lift at 2.238 m.
3. **Plot `ground_dtm_m` and `elevation_m` against the same `distance_m` axis.** This shows terrain against walking surface on held geometry. At S1 674.37 m, terrain is 1.715 m and the deck is 11.309 m.
4. **Shade unknown samples** (`confidence: "unknown"`), and draw a `range_m` band where one is present. A bounded estimate has `elevation_m: null` with a range.

```json
{"distance_m":819.897,"segment_index":3,"elevation_m":null,"ground_dtm_m":-1.62,"grade_pct":null,"confidence":"unknown","source_ref":"brooklyn-bridge:439842783:0.0-20.0","range_m":null}
{"distance_m":971.184,"segment_index":3,"elevation_m":null,"ground_dtm_m":-1.62,"grade_pct":null,"confidence":"unknown","source_ref":"brooklyn-bridge:375157261:0.0-455.6","range_m":null}
```

## 5. Summary cards

- `distance_m` is walked metres. `cost_equiv_m` is the routing objective in equivalent metres, so never label it as distance.
- `estimated_duration_s` is always `null`; show it as not available.
- When `profile_complete` is false, show `total_ascent_m` and `total_descent_m` as "incomplete". Show `profile_covered_distance_m` beside them. `min_elevation_m` and `max_elevation_m` come from known samples only.

```json
"summary":{"distance_m":198.22,"cost_equiv_m":213.82,"estimated_duration_s":null,"total_ascent_m":null,"total_descent_m":null,
 "min_elevation_m":11.02,"max_elevation_m":11.54,"profile_complete":false,"profile_covered_distance_m":185.98,
 "unknown_vertical_transitions_count":1,"elevation_datum":"NAVD88","elevation_model":"structural_fusion_v1",
 "classification_model":"semantic","vertical_transitions_count":1,"uses_elevated_structure":true,
 "segment_class_breakdown_m":{"street":2.24,"elevator":0.0,"elevated-path":195.98}}
```

## 6. Navigation cues

Each cue has six fields: `cue_index`, `distance_from_start_m`, `cue_type`, `segment_class`, `elevation_change_m` and `instruction`.

- The baseline uses only `start`, `turn` and `arrival`.
- The aware model adds `vertical_entry`, `vertical_exit`, `vertical_transfer`, `pass_under` and `sustained_grade`.
- `vertical_entry_action` (G1, check M4-C05) is the `segment_class` of the first `vertical_entry` cue. It is not a separate field.
- Disclosures are already part of `instruction`: the West 26th closure, lift availability, the static step-free caveat, unknown height changes and unavailable bridge heights. Show the text as delivered.

```json
{"cue_index":1,"distance_from_start_m":2.24,"cue_type":"vertical_entry","segment_class":"elevator","elevation_change_m":null,
 "instruction":"Take the elevator up to the High Line. Mapped lift connectivity does not establish current elevator availability. This step-free link is mapped connectivity, not a check of live operation or wheelchair compliance. The height change here is unknown."}
{"cue_index":5,"distance_from_start_m":818.4,"cue_type":"vertical_exit","segment_class":"stairs","elevation_change_m":null,
 "instruction":"Take the stairs down to street level at West 26th Street. The December 7 access-chart check reported a temporary reconstruction closure. The height change here is unknown."}
```

## 7. Comparisons

- **Arm keys:** `baseline_vs_elevation_aware` gives `routes.baseline` and `routes.elevation_aware`. `elevated_vs_street` gives `routes.elevated` and `routes.street`.
- **Sign:** the public `distance_delta_m`, `ascent_delta_m` and `max_elevation_delta_m` are **second minus first**. For S2B, the street arm (738.57 m) minus the elevated arm (1,021.34 m) is **-282.77** m. The internal M2 diff is the opposite sign, and the API negates it.
- **Equal distances:** `distance_delta_m: 0.0` (S1, S3, S4A, S4B) is a real result, so show it. A `null` elevation delta means not comparable, not zero.
- **Supporting fields:** show `key_differences` and `valid_access_connectors_used`.

```json
"diff":{"distance_delta_m":-282.77,"ascent_delta_m":null,"max_elevation_delta_m":-9.04,
 "snapping_layer_changed":{"origin":false,"destination":false},
 "valid_access_connectors_used":{"elevated":["high-line:stairs:261569305","high-line:stairs:469001908"],"street":[]},
 "key_differences":["The street arm is 282.77 m shorter than the elevated arm.","Only the elevated arm uses an elevated structure.", …]}
```

S3 has `"distance_delta_m":0.0,"ascent_delta_m":null,"max_elevation_delta_m":20.56`. At 971.18 m, the baseline is −1.62 m (`terrain`) and the aware arm is `null` (`unknown`).

**One failing arm** still returns HTTP 200. That arm is `{"route": null, "error": …}` and `diff` is `null`, so each side panel must handle its own error:

```json
{"routes":{"baseline":{"route":{…},"error":null},
           "elevation_aware":{"route":null,"error":{"code":"no_snap","message":"An endpoint has no compatible walkable edge within the search radius.",
             "details":{"reason":"no_compatible_elevated_edge_within_radius","unsnapped_endpoints":["origin"],"unsnapped_level_hints":["elevated"],"snap_final_radius_m":150.0,…}}}},
 "diff":null}
```

## 8. Badges, errors and versions

Show these values as badges:

| Value | Meaning |
| --- | --- |
| `summary.elevation_model` | `terrain_dtm_v1` (bare earth) or `structural_fusion_v1` (walking surface) |
| `summary.classification_model` | `osm_raw` or `semantic` |
| `summary.elevation_datum` | `NAVD88`, or `null` when no height is known |
| `confidence` | `terrain`, `structural_anchor`, `osm_ele`, `connector_inferred`, `bounded_estimate`, `unknown` |
| `warnings` | `partial_elevation_profile`, `unknown_connector_cost`, `auto_level_ambiguity`, `step_free_data_limited` |
| Health `elevation_status` | `available`, `partial`, `unavailable` (site assets only, see §1) |

Every failure body is `{"error": {"code", "message", "details"}}`. Banners should key on `code`:

| HTTP | `code` | Captured `details` |
| --- | --- | --- |
| 422 | `invalid_request` | `{"fields":["speed"],"errors":[{"field":"speed","message":"Extra inputs are not permitted","type":"extra_forbidden"}]}` |
| 404 | `outside_coverage` | `{"reason":"endpoints_do_not_share_site_coverage","requested_site":null}` |
| 404 | `no_snap` | `{"reason":"no_compatible_elevated_edge_within_radius","unsnapped_endpoints":["origin"],"unsnapped_level_hints":["elevated"],"snap_final_radius_m":150.0,"snapping_diagnostics":{…}}` |
| 404 | `no_path` | `{"reason":"no_legal_path_between_snaps","snapping_diagnostics":{"origin":{…},"destination":{…}}}` |
| 503 | `graph_unavailable` | `{"manifest_status":"failed","loaded_sites":[],"reason":"DataIntegrityError"}` |
| 500 | `internal_error` | `{}`. No exception text is returned. |

These versions are locked for M4. The `high-line` graph is `88b520b2…fe48aee` and the `brooklyn-bridge` graph is `4628016f…c31b5f8d`, both with builder rules `m2-t04-v1:continuity=1`. The elevation assets are:

- terrain caches from USGS 3DEP `NY_CMPG_2013` (1 m native, 15 m lattice, 9 × 9 median, NAVD88);
- structural anchors `structural-anchors-v1.0` from NOAA 2017 class 17, with the Brooklyn Bridge at Tier 4.

**M4 next actions:**

1. Build the offline UI at `GET /` with locally packaged libraries.
2. Close M4-C01 to M4-C05 through integrated API and UI tests. They are deferred until then, though the M3 unit tests already pass.
3. Keep the Tier 4 span on way `375157261` visible as a gap and track its resolution into the final submission.

## 9. Exit viva

The developer's personal M3 viva is pending. The M1 and M2 vivas should be closed before the final review. Key points for each question:

| # | Question | Key points |
| ---: | --- | --- |
| 1 | Why is a terrain DEM insufficient? | It is bare earth: 1.715 m at West 19th and −1.62 m under the bridge, while the deck is 11.309 m. |
| 2 | Why not use the highest lidar return? | It hits cables, towers, girders and trees. We use a single class 17 band and reject multi-band stations. |
| 3 | What makes a structural control reliable? | Audited surface identity, a station, verified NAVD88 metres, a traceable source, uncertainty and a version. |
| 4 | Why separate raster resolution and cache spacing? | 1 m native resolution is source detail. 15 m is processed sampling, and conflating them overstates precision. |
| 5 | How do you interpolate safely? | Only between bracketing controls of one corridor, and never across a Tier 4 or forbidden interval. |
| 6 | How do you treat unknown walking elevation? | A `null` sample with `unknown` confidence, an incomplete profile, null totals, a warning, and no numeric cue. |
| 7 | How are ascent and descent calculated? | Known pairs only, a 0.3 m hysteresis on terrain runs, and discontinuities excluded. |
| 8 | Why is elevator grade null? | The run is zero, so Δh/Δd is undefined. Two samples at one distance record the change instead. |
| 9 | How do route cost and distance differ? | Cost adds class weights and vertical effort. Distance is walked metres and is used for chainage and grade. |
| 10 | How are cues generated? | From grouped segments, the traversed connector's `near_street`, 40° turns and 80 m at 2.5% grades. |
| 11 | Why can both arms share geometry? | Both use one legal graph. Holding the path fixed isolates the value of the elevation model. |
| 12 | Why is the compare sign second minus first? | The T08 public contract says so. The internal M2 diff is first minus second, and the API negates it. |
| 13 | How is the API reproducible offline? | SHA-verified extracts, graph-bound assets, one frozen state, no network calls and no CDN. |
| 14 | What would you improve for production? | Brooklyn Bridge promenade controls, indoor floor models, fresher OSM and live accessibility feeds. |
