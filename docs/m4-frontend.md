# M4 offline interface

The reviewer interface is served by the same FastAPI app as the API, so one process and one origin run everything. M4-T01 lays the foundation: local assets, the page shell and the readiness lifecycle. Maps, profiles, summaries and cues build on it in M4-T02 to M4-T04. [Shell](../app/static/index.html) · [Controller](../app/static/app.js) · [Styles](../app/static/styles.css) · [Vendor versions](../app/static/vendor/VERSIONS.json)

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
