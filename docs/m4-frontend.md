# M4 offline interface

The reviewer interface is served by the same FastAPI app as the API, so one process and one origin run everything. M4-T01 lays the foundation: local assets, the page shell and the readiness lifecycle. M4-T02 adds live preset execution and real route maps (§ Scenarios and maps). M4-T03 adds profile charts, segment inspection, the legend and summaries (§ Profiles, segments and summaries). Cues follow in M4-T04. [Shell](../app/static/index.html) · [Controller](../app/static/app.js) · [Styles](../app/static/styles.css) · [Vendor versions](../app/static/vendor/VERSIONS.json)

## Serving

| Path | Served by |
| --- | --- |
| `GET /` | An explicit route returning `app/static/index.html` |
| `/static/*` | `StaticFiles`, scoped to `/static` |
| `/api/*` | The M3 endpoints, unchanged |

The static directory resolves from `app/api/main.py`, so the working directory does not matter. Mounting static files at `/` would answer unknown paths with HTML, so the mount stays scoped and every other unknown path keeps the `{"error": {"code": "not_found", …}}` envelope.

`/` and `/static/*` send `Cache-Control: no-cache`. OpenAPI and docs pages stay disabled.

## Offline assets

| Library | Version | License | Files |
| --- | --- | --- | --- |
| Leaflet | 1.9.4 | BSD-2-Clause | `leaflet.js`, `leaflet.css`, marker and layer images, source map |
| Chart.js | 4.4.9 | MIT | `chart.umd.js` (the upstream minified UMD build), source map |

- **Pinning:** both libraries come from the npm registry tarballs, verified against npm's sha512 integrity, and are copied byte for byte. `VERSIONS.json` records each file's SHA-256, and `.gitattributes` keeps those bytes unchanged across checkouts.
- **Source maps:** shipped so that opening DevTools triggers no 404 requests.
- **Nothing remote:** the page loads no fonts, tiles or scripts from any other host. It uses system font stacks, `L.Icon.Default.imagePath` points at the local images, and the favicon is an inline SVG.

## Page shell

The page has 11 sections, each with a stable `id`:

1. header (`app-header`): readiness pill with symbol and text, Retry, diagnostics toggle;
2. scenario selector (`scenario-selector`);
3. comparison context (`comparison-context`);
4. map (`map-area`);
5. segment legend (`segment-legend`);
6. route summaries (`route-summaries`);
7. comparison findings (`comparison-findings`), shown only for compare presets;
8. elevation profiles (`elevation-profiles`), with a NAVD88 badge;
9. navigation instructions (`navigation-instructions`);
10. diagnostics and provenance (`diagnostics`);
11. error panel (`error-panel`), with `role="alert"`.

The footer credits OpenStreetMap, USGS 3DEP (NY_CMPG_2013), NOAA 2017 lidar and both libraries. Controls are native elements with visible focus, and the layout collapses to one column at 960 px.

## Readiness lifecycle

`app.js` polls `/api/health` with chained timeouts every 1.5 s, so slow polls never overlap. Each request aborts after 5 s.

| State | Trigger | Interface |
| --- | --- | --- |
| `INITIALIZING` | Page load, or 503 with `manifest_status: unchecked` | Pill shows elapsed seconds, controls disabled, polling continues |
| `LOADING_PRESETS` | 200 `ready` | Diagnostics filled in. Fetches `/api/scenarios`, retrying an empty list up to 3 times, 1 s apart |
| `READY` | Presets received | Selector enabled and polling stops. "Refresh health" is available in diagnostics |
| `FAILED` | 503 with `manifest_status: failed`, or a malformed health body | Error panel and Retry. Polling stops |
| `UNREACHABLE` | Network failure or timeout | 3 automatic retries, then Retry |

Diagnostics show each site's graph version and counts. `elevation_status` is spelled out as follows:

| Status | Caption |
| --- | --- |
| `available` | Terrain and structural assets bound (completeness evaluated per route) |
| `partial` | Partial elevation assets bound (missing layer will return null heights) |
| `unavailable` | Elevation assets unavailable (routes return null heights with warnings) |

A site that reports `available` is never presented as having complete profiles.

Selecting a preset fills the comparison context. **Run** posts the preset's `request` to its `endpoint` and stores the response for the later rendering tasks. Error envelopes appear in the error panel.

`window.Jaunt` exposes the following for M4-T02 to M4-T04:

- `state`;
- `hooks.onScenariosReady`, `hooks.onScenarioSelected` and `hooks.onResponse`;
- `renderDiagnostics`, `setGlobalError` and `clearGlobalError`.

## Verification

- **Tests:** `tests/test_m4_foundation.py` has 12 tests covering the shell sections and credits, local-only assets and vendor hashes, JSON 404s outside `/static`, working-directory independence, and the loading, failed and ready health states. They include a real background startup and a guard against calling site status a complete profile.
- **Live uvicorn run:** the server answered after 3 s with 503 `unchecked`. During the load, `/` returned 200, scenarios returned `[]` and routes returned 503 `graph_unavailable`. It reported `ready` at 14 s.

The browser checks below need a person at the page:

1. **Loading state:** open `/` during startup. The page shows *Initializing* with a counter, then *Ready* with both graph versions and counts.
2. **Reload:** refresh while loading. The page recovers.
3. **Failure:** start with `JAUNT_DATA_DIR` pointing at an empty folder. The error panel appears with Retry.
4. **DevTools audit:** every request goes to 127.0.0.1, with no 404s and no console errors.

## Scenarios and maps (M4-T02)

**Presets.** The selector lists the 8 presets from `GET /api/scenarios`, grouped as *Compare two routes* (6) and *Single route* (2). Nothing about a preset is stored in JavaScript. Choosing one fills the comparison context (title, description, site, request kind, levels, step-free, graph version, endpoint) and runs it: the preset's `request` is posted unchanged to its `endpoint`. **Re-run** repeats it. A link such as `/#scenario=S2B` opens and runs that preset, and the address updates as the selection changes.

**Stale responses.** Each run follows four steps:

1. Abort the previous request with its `AbortController`.
2. Increment `activeRequestToken`.
3. Clear the map and show "Computing route…".
4. Render only a response whose token is still current.

A failed request (non-200 or network) also clears the map and fills the error panel from the error envelope. Route requests time out after 60 s.

**Offline context.** `scripts/prepare_map_context.py` builds `app/static/map-context/<site>-context.geojson` from the manifest-verified extract and its graph. It is deterministic, and a test regenerates it and compares it byte for byte.

| `context_kind` | Source |
| --- | --- |
| `road_major`, `road_minor` | OSM vehicular highways (primary to tertiary and links; residential, unclassified, living street, service) |
| `rail` | Surface `railway=rail` |
| `structure_footprint` | Audited elevated-path and bridge ways from the graph |
| `landmark_label` | Up to 60 named major and residential streets, placed at a midpoint |

Lines are simplified to about 1 m and rounded to 5 decimals. The two files are 204 KB (High Line) and 304 KB (Brooklyn Bridge). The pinned extracts are walking-focused and contain **no water or coastline features**, so none are drawn. If a context file cannot load, a coordinate grid is drawn instead.

**Coordinate orders.** `geometry` features are GeoJSON `[lon, lat]` and go straight to `L.geoJSON`. `snapping_diagnostics.*.snapped_latlon` is `[lat, lon]` and goes straight to the markers. Tests check every live coordinate against NYC bounds in its stated order.

**Map rendering.**

- **Route segments:** each traversed segment is a `LineString` styled by class. Semantic classes also differ by dash pattern; baseline `osm_raw` segments use one neutral colour.
- **Popups:** each segment shows index, class, name, length, layer, start and end heights (*Unknown* when null), grade (*N/A* when null) and OSM way IDs.
- **Point lift:** a zero-run lift is a separate **Lift** marker above the lines, with grade *N/A (zero horizontal run)*.
- **Endpoints:** origin **A** and destination **B** are local `divIcon` markers at the snapped positions. A snap further than 1 m from the requested point gets a dotted tether, and the popup shows the snap diagnostics.

**Layouts.**

| Response | Layout |
| --- | --- |
| `/api/route` (S5, S6) | One map with a badge (distance, models, preference, step-free) |
| `/api/compare` (S1–S4B) | Two synchronized maps fitted to the union of both arms at one zoom, with pan and zoom linked |
| Overlay toggle | Both arms on one map: the first as a wide translucent casing, the second as a dark dashed line |

When both arms share every edge (S1, S2A, S3, S4A, S4B), the note reads "Identical horizontal geometry". A failed arm keeps the other arm on screen and shows "Arm unavailable (code)" on its own pane.

Maps use `minZoom` 12 and `maxZoom` 19, `fitBounds` uses a 32 px padding and stops at zoom 18, and `invalidateSize` runs after every layout change. The Leaflet attribution reads "Leaflet 1.9.4 (local)" with the OSM, USGS and NOAA credits.

**Hooks for M4-T03 and M4-T04.**

- `Jaunt.hooks.onRunStart`, `onScenarioResult(preset, payload)` and `onRunFailed`, or `Jaunt.onScenarioResult(fn)`;
- `Jaunt.map.highlightSegment(armKey, segmentIndex)` and `clearSegmentHighlight()`;
- `Jaunt.map.highlightDistanceMarker(armKey, lat, lon)`.

**Verification.** `tests/test_m4_map_and_scenarios.py` (9 tests) covers:

- context reproducibility, size, bounds and attribution;
- deck footprints;
- no hardcoded presets, answers or tiles in the scripts;
- verbatim, abort-guarded wiring;
- a Node syntax check;
- live replay of all 8 presets with coordinate-order checks;
- the S5 lift `Point`;
- S2B distinct arms and shared edges on the held-geometry presets.

Headless Chrome also loaded `/#scenario=…` for S1, S2A, S2B, S3, S4A, S4B, S5 and S6 against a live server, and reported no console messages for any of them:

- every preset rendered its routes;
- the held-geometry presets showed the identical-geometry note;
- S2B showed two arms (1,021.34 m and 738.57 m) with A and B markers on both maps;
- S5 showed the Lift marker.

These checks still need a person at the page: the S2B visual comparison and synchronized pan and zoom, clicking the S5 lift popup, rapid switching (S3, then S2B, then S6, then S4A should end on S4A), the overlay toggle, and a DevTools network audit.

## Profiles, segments and summaries (M4-T03)

`jaunt-core.js` holds every pure helper: series, unknown intervals, zero runs, bounded bands, value ranges, summary rows, diff wording, segment rows and the legend. It has no DOM or library dependency. The browser loads it as `window.JauntCore`, and the Node tests `require` it, so the tests run the same code the page runs. The page modules use it as follows: `elevation.js` draws the charts, `segments.js` draws the legend and inspection tables and links the views, and `summaries.js` draws the cards and findings.

**Charts** (local Chart.js 4.4.9):

- **Data:** points are `{x: distance_m, y: height}` in API order, on a linear x-axis from 0 to `summary.distance_m`. They are never sorted or de-duplicated, so a point lift keeps its two samples at one distance.
- **Y-axis:** `beginAtZero` is off, the title carries the datum, and a dotted 0 m line appears when the range crosses zero.
- **Gaps:** nulls stay null and `spanGaps` is off. A canvas plugin shades each unknown interval, labelled "Unknown interval (not interpolated)", draws a dashed guide at each zero-run transfer (labelled "Elevator", and marked when its height is unknown), and shades the selected segment's distance band.
- **Bounded estimates:** only the `range_m` band is drawn, with no midpoint line.
- **Points:** a known point with nulls on both sides keeps a 4 px marker, so it cannot disappear.
- **Tooltips:** they pick the nearest sample along the x-axis, because the two arms of a held-geometry comparison have different sample counts. Each shows distance, walking surface (*Unknown (gap)* when null), terrain, surface minus terrain, grade (*N/A* when null), confidence, source, range and segment. On a held-geometry chart, the footer also gives the other arm's height at the same distance.
- **Lifecycle:** every chart is destroyed before the next render, on run start, result and failure. A route with no known heights shows "No supported elevation samples available for this route." instead of an empty chart.

| Response | Chart |
| --- | --- |
| Single route (S5, S6) | Walking surface (solid) and bare-earth terrain (dashed). A baseline route shows one terrain line. |
| Compare, same edges (S1, S2A, S3, S4A, S4B) | One held-geometry chart: elevation-aware walking surface against the baseline terrain on one distance axis |
| Compare, different paths (S2B) | Two charts with a shared y-range and each arm's own distance axis, plus a note that equal distances are not the same place |
| One arm failed | A chart for the arm that succeeded and "Profile unavailable (code)" for the other |

**Segments.** Classes come from the backend only. `semantic` routes use the seven-class palette, with colour, dash pattern and a symbol for each class. `osm_raw` routes use muted raw-tag styles labelled "Raw OSM: `<tag>`". The map, legend, tables and summary bars all take their styles from `JauntCore.segmentStyle`.

- **Legend:** lists only the classes on the current routes, grouped by model, with each class's distance and segment count.
- **Inspection table (one per arm):** index, class badge, name, length ("0 m (point lift)" for a lift), layer, start → end elevation (*Unknown* when null), average grade (*N/A* when null), OSM ways and connector.
- **Linked views:** `Jaunt.selectSegment(armKey, index)` connects map clicks, table rows (click, focus or Enter) and chart hover. It marks the row, highlights the map feature and shades the chart band. Escape clears the selection.

**Summary cards** (one per arm) show the 12 summary fields:

| Field | Shown as |
| --- | --- |
| Walked distance | Metres |
| Routing cost | m-eq, labelled "Optimization objective, not walked distance" |
| Estimated duration | *Unavailable* when null |
| Profile completeness | *Complete elevation* or *Partial elevation*, from this route's `profile_complete` |
| Coverage | Percent with covered and total metres, for example 85.6% (874.17 m of 1,021.34 m) |
| Ascent, descent | *Incomplete* when null |
| Min, max | *Min (known samples)* and *Max (known samples)* when the profile is partial |
| Transfers | Vertical transfer count, and the count with unknown heights |
| Class breakdown | A bar with each class's distance |

Each card ends with a model strip: elevation model, classes, datum, whether an elevated structure is used, and `ignored_fields`.

**Findings** use the second-minus-first sign:

- **Headline:** for example "Street route is 282.77 m shorter than Elevated route (−282.77 m)", or "Equal physical distance (0.00 m delta)" when the distances match.
- **Delta chips:** distance, ascent ("Unavailable (incomplete elevation profile)" when null), max elevation, snap layers and graph version.
- **Lists:** each arm's access connectors and the backend `key_differences`.
- **Failed arm:** the findings name the arm that failed and its code (M4-T04 wording, see below).

**Verification.** `tests/test_m4_elevation_and_summaries.py` has 13 tests. They run `jaunt-core.js` under Node through `tests/js/core_harness.js`, against live API responses and synthetic cases, and cover:

- series parity for all 14 arms;
- the S3 and S6 Tier 4 gap staying null;
- the S5 repeated distance with its unknown landing, and a known-step lift;
- −1.62 m and 0.0 m preserved, and isolated points;
- bounded bands with no 12.0 midpoint;
- held-geometry detection;
- the S2B, S1, S3 and S5 summary values;
- second-minus-first wording;
- legend and segment rows;
- a one-arm failure;
- script order, syntax, no hardcoding, and the chart configuration guards.

Headless Chrome against a live server, for S1, S2B, S3, S5 and S6:

- every chart rendered, with no console messages;
- S2B showed 85.6% and *Incomplete* against 100.0%, 8.21 m and 5.63 m, with the street-shorter headline and the chainage note;
- S1 and S3 showed the held-geometry chart, *Equal physical distance* and max deltas of +7.96 m and +20.56 m;
- S3 kept a minimum of −1.62 m.

These checks still need a person at the page:

1. **S1 hover:** at 674.37 m the tooltip shows 11.309 m against 1.715 m.
2. **S5 linking:** selecting the elevator and Chelsea Market rows highlights the map and chart.
3. **Rapid switching:** S2B, S5, S3, S1 in quick succession produces no "Canvas is already in use" error.

## Cues, provenance and failure handling (M4-T04)

The new pure helpers live in `jaunt-core.js`, so the Node tests run the same code as the page. Three page modules use them: `cues.js`, `provenance.js` and `errors.js`.

**Cues.** `buildCueRows(route)` keeps the backend order and `cue_index`, and copies `instruction` exactly. The text is rendered with `textContent`, and the stylesheet has no `line-clamp` or `text-overflow`, so it is never cut short.

- **Each row shows:** step number, a cue-type badge with a symbol and label (so it does not rely on colour), a class chip from `segmentStyle`, distance from start, and a height chip.
- **Height chip:** `formatCueElevationChange` gives a signed value such as "+8.2 m" or "−1.6 m" when the value is known. When it is null, a vertical cue shows "Height change: Unknown" and every other cue has no chip.
- **Disclosures:** a cue whose text carries a closure, unknown-height, unavailable-heights or static-availability note gets a pale callout background. Its text is unchanged.
- **Data attributes:** each `<li>` carries `data-cue-index`, `data-cue-type`, `data-segment-class` and `data-distance-m`. Each arm's list carries `data-arm-key` and `data-vertical-entry-action`.
- **Vertical entry action:** `deriveVerticalEntryAction(cues)` returns the `segment_class` of the first `vertical_entry`. This is the Gap G1 derivation for M4-C05: "elevator" on S5. No API field is added.
- **Columns:** a comparison shows one column per arm, labelled as in the summaries. The baseline column is subtitled "Standard 2D cues (start / turn / arrival only)". A failed arm shows "No navigation cues — arm failed (code)" with its message and details.
- **Clicking a cue:** it selects a segment through `Jaunt.selectSegment`. `cueSegmentIndex` first looks for a segment of the cue's class whose extent contains the cue distance, then falls back to the nearest profile sample. This way a connector or lift cue selects the connector, not the approach edge that ends at the same distance. The class match allows 0.05 m, because cue distances and summed segment extents are each rounded to 0.01 m: the S2B pass-under at 830.93 m sits on an extent that starts at 830.94 m.

**Warnings.** `WARNING_MAP` and `warningBadges` give each code a symbol, a title and a plain explanation. They appear as chips above the summary cards and in each arm's provenance card. Live presets emit only the first, second and fourth codes.

| Code | Title |
| --- | --- |
| `partial_elevation_profile` | Partial elevation profile |
| `unknown_connector_cost` | Unknown connector elevation/cost. Its wording describes data uncertainty only, never a closed or illegal connector. |
| `auto_level_ambiguity` | Endpoint level ambiguity |
| `step_free_data_limited` | Step-free data limited. It says that mapped lifts and ramps do not confirm live operation or compliance. |
| Any other code | Route notice (`<code>`), so no code is dropped silently |

**Provenance.** The Diagnostics section keeps the site health table and adds "Active route provenance and snapping diagnostics" below it. `provenanceSummary(route, health)` gives:

- the labelled elevation and classification models and the datum ("Unknown" when null);
- the graph version, with a parity note against `/api/health`: matches, differs, or not reported;
- `ignored_fields` and the warnings;
- profile sample counts and shares by `confidence`;
- the unique `source_ref` values, in a collapsible list.

`snapRows` fills the snapping table: requested level, `snapped_latlon` labelled `[lat, lon]`, distance, edge, surface, layer, nearest ground and elevated distances, and ambiguity. A permanent note says the heights are modelled from the cited sources, and that connectors come from the static offline extracts, not live status.

**Failures.** `formatErrorEnvelope(status, body, transport)` turns either a whole envelope or one arm's error into a single model: code, status, title, message, detail lines, recovery text and retry kind.

| Source | Code | Details shown |
| --- | --- | --- |
| 422 | `invalid_request` | Fields and each field's error |
| 404 | `outside_coverage` | Requested site, the reason, and that endpoints never snap across sites |
| 404, or a failed arm | `no_snap` | Unsnapped endpoints, level hints, final radius, and any endpoint that did snap |
| 404, or a failed arm | `no_path` | The reason, plus origin and destination surface, layer, distance and edge |
| 503 | `graph_unavailable` | Manifest status, loaded sites and the error class. Retry re-checks health. |
| 404, 405 | `not_found`, `method_not_allowed` | Status and message |
| 500 | `internal_error` | Message only. The details are not assumed and not shown. |
| Client side | `network_error`, `timeout`, `invalid_response` | The cause. These codes exist only in the UI, not in the API. |

`app.js` now sends every request through `Jaunt.runRequest(endpoint, body, meta)`. A preset is `runRequest(scenario.endpoint, scenario.request, scenario)`, so its request is still sent exactly as given. The same path, with its abort, token, validation and render steps, can also run live mixed-arm and error requests from DevTools or headless Chrome, so no test presets are needed in the UI.

- **Clearing views:** before each run and on every failure, the `onClear` hook (`Jaunt.clearScenarioViews`) clears the map layers, destroys the charts, and empties the legend, tables, summaries, findings, cues, warnings and provenance. The site health table and the selector stay.
- **Validating a 200:** `validateScenarioPayload` checks the response before anything renders: `routes` with two well-formed arms and a `diff` key for a comparison, the route fields for a single route. A truncated body becomes `invalid_response` instead of throwing a `TypeError`.
- **Error panel:** it shows the title with status and code, the message, the recovery text and a list of details. Its Retry re-runs the same request, or re-checks health for `graph_unavailable`. Choosing any preset hides the panel and runs that preset.
- **Mixed-arm 200:** it is never treated as a failure. The working arm renders everywhere. The failed arm shows its state in each panel:
  - map: "Arm unavailable";
  - chart: "Profile unavailable";
  - segments: "No segments — arm failed";
  - summary card: its code, message and details;
  - cues and provenance: an inline failed-arm message.

  With `diff: null`, the findings say "Comparison metrics unavailable because Elevation-aware route failed (no_snap). The successful arm remains fully inspectable below." No delta is invented.
- **Both arms failed (200):** both arms show their failure blocks, and the panel shows "Both comparison arms failed" with Retry. No live input produces this case, so it is tested with a synthetic payload only.

**Verification.** `tests/test_m4_cues_and_errors.py` has 18 tests, run under Node against live `TestClient` responses. They cover:

- **Cue parity (all 14 arms):** count, order, exact text, distances, baseline limited to start, turn and arrival, and the height labels.
- **Pinned disclosures:**
  - S2B West 26th closure and unknown height;
  - S5 elevator, with no "stairs";
  - S3 midspan heights unavailable, and the DUMBO stairs at −1.6 m;
  - S6 Tillary ramp at −5.4 m;
  - S2A West 23rd at +8.2 m;
  - no "28th" and no "open now" anywhere.
- **M4-C01 to M4-C05:**
  - S2A entry at +8.2 m before arrival;
  - S2B entry at West 18th before the exit at West 26th;
  - S3 exit by the DUMBO stairs;
  - S5 entry, with the derived action "elevator".
- **Cue click:** the S5 lift cue selects the elevator Point.
- **Warnings:** all codes plus an unknown one, with no "closed", "illegal" or "out of service".
- **Provenance:** S1, S2B, S3, S5 and S6 models, datum, graph parity (and a mismatch case), confidence counts and sources, and the order of the snap rows.
- **Live error envelopes:**
  - 422 for an extra field and for malformed JSON;
  - 404 for `outside_coverage`, `no_snap`, `no_path` and an unknown path;
  - 405;
  - 503 from an unloaded app;
  - 500 from a forced failure;
  - plus synthetic network, timeout and garbage bodies.

  The 503 details hold no path, and the 500 model has no details.
- **Validator:** accepts every live response and rejects truncated or malformed ones.
- **Mixed arm:** the live mixed-arm comparison, plus a synthetic case where both arms fail.
- **Static guards:** script order and serving, no `innerHTML` and no hardcoded cue text or URLs in any static script, `runRequest` and the clear hook wired, and no clamping in the stylesheet.

Two existing guards changed with this task:

- The M4-T02 wiring test now asserts `runRequest(scenario.endpoint, scenario.request, scenario)` and `body: JSON.stringify(body)`, since the fetch moved into `runRequest`.
- `provenanceSummary` counts tiers without `|| 0`, so the M4-T03 guard still holds.

Headless Chrome, driven over the DevTools protocol against a live server:

- **Presets (S1, S2A, S2B, S3, S5, S6):** cue lists match the API counts and order.
  - S2B shows its West 18th entry (+8.7 m) and the full West 26th closure text with "Height change: Unknown".
  - S5 carries `data-vertical-entry-action="elevator"` and "Height change: Unknown".
  - S3 shows −1.6 m and S6 shows −5.4 m.
  - Warning chips and provenance cards render, and the site table keeps its 2 rows.
- **Cue click:** clicking the S5 lift cue selected the elevator row.
- **Mixed-arm `runRequest`:** the baseline kept its cues, chart and provenance. The failed arm showed "No navigation cues — arm failed (no_snap)", and the findings gave the metrics-unavailable headline.
- **422 and 404 `runRequest` after S2B:** charts, segment rows and provenance cleared, and the structured panel listed the field errors (`mode`, `bogus`) and the coverage reason with "Retry request".
- **Recovery:** choosing S1 afterwards recovered cleanly.

There were no JS exceptions or console errors from the page. The only browser log lines are Chrome's own "Failed to load resource" entries for the deliberate 422 and 404 responses.

**Where this differs from the brief:**

- The 503 Retry re-checks health rather than re-sending the route request.
- The brief's "0 console errors" holds for page script. Network status logs for deliberate failures are browser output.

These checks still need a person at the page:

1. **S2B cues:** West 18th entry before West 26th exit, with the closure text in full.
2. **S5 warnings:** three warning chips and the elevator cue with "Height change: Unknown".
3. **S1 and S3 contrast:** baseline cues are start, turn and arrival only. Diagnostics shows the site table and the route provenance together.
4. **Recovery:** load S2B, stop uvicorn, then choose S1. The old views clear, and a connection error with "Retry request" appears. Restart uvicorn and press Retry, and it recovers.
