# M3 HTTP API

`app/api` serves the [T08 contract](architecture.md#4-http-api-contract) with FastAPI. All routes live under `/api`. Since M4-T01, `GET /` serves the offline interface and `/static` serves its local assets ([M4 frontend](m4-frontend.md)). [App factory](../app/api/main.py) · [Startup state](../app/api/state.py) · [Serialization](../app/api/service.py) · [Errors](../app/api/errors.py)

```
pip install -e ".[dev]"
uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

`JAUNT_DATA_DIR` overrides the data directory. Interactive OpenAPI pages are off, so nothing loads from a CDN.

## Startup and readiness

Startup runs once and loads the following into a frozen `AppState`. Requests only read it. Uvicorn finishes the lifespan hook before it accepts connections, so the served `app` loads on a background thread: the server answers at once with 503 `unchecked`, then switches to `ready` (about 15–25 s). `create_app()` keeps synchronous loading by default for tests.

- both graphs, through `load_site_graph`, which verifies each OSM extract against `manifest.json`;
- the elevation contexts;
- the router;
- the eight presets.

| Condition | `/api/health` | Route and compare |
| --- | --- | --- |
| Loading (startup thread still running) | 503, `not_ready`, `unchecked`, null site values | 503 `graph_unavailable` |
| Manifest or graph failure | 503, `not_ready`, `failed` | 503 `graph_unavailable`, with the manifest status in `details` |
| Ready | 200, `ready`, `verified` | Served |

`elevation_status` per site is `available` when the terrain cache and structural anchors both bind to the live graph. It is `partial` when only one does, and `unavailable` when neither does. A missing, invalid or stale elevation asset never makes the service unready (Gap G3), and routes still return 200 with null heights and `partial_elevation_profile`. Tier 4 gaps inside a valid asset do not lower the status, because the span is disclosed per route.

`GET /api/scenarios` returns the eight fixtures with each request body exactly as written in `data/scenarios-fixtures.json`, plus the live graph version. Before startup completes, it returns an empty list.

## Route and compare

- **Requests** are validated by the M2 `RouteRequest` and `CompareRequest` models: extra fields are forbidden, latitudes and longitudes are bounded, and non-finite values are rejected. A compare request that sends `mode` or `preference` is rejected.
- **Responses** run the router once, then the M3 profile, statistics, segments, cues and warnings. Public keys and their order follow §4.2.
  - `snapped_latlon` is `[lat, lon]`. GeoJSON positions are `[lon, lat]` with no third ordinate.
  - In the baseline, `preference` is null. `ignored_fields` lists only fields the caller supplied with a non-default value, as §4.1 specifies.
- **Comparisons** key the arms `baseline`/`elevation_aware` or `elevated`/`street`. The public `distance_delta_m`, `ascent_delta_m` and `max_elevation_delta_m` are second minus first. The last two are null unless both arms have the value.
  - `snapping_layer_changed` compares the snapped effective layers, and is null where one is unknown.
  - `valid_access_connectors_used` lists each arm's verified connector IDs.
  - `key_differences` states the path, distance, structure, connector, model and partial-profile facts.
  - The profile models are labelled through each arm's `elevation_model` and in `key_differences`, with no extra diff key.
- **Arm failures:** a snap or path failure in one arm returns 200 with `{"route": null, "error": …}` for that arm and a null `diff`. An invalid request, a coverage failure or an unavailable graph fails the whole request.

## Errors

Every error body is `{"error": {"code", "message", "details"}}`. Responses use a strict JSON encoder that refuses NaN and Infinity.

| HTTP | `code` | `details` |
| --- | --- | --- |
| 422 | `invalid_request` | `fields` and per-field `errors` from validation. An ambiguous site gives `fields: ["site"]`, and malformed JSON gives `["body"]`. |
| 404 | `outside_coverage` | `reason`, `requested_site` |
| 404 | `no_snap` | `unsnapped_endpoints`, `unsnapped_level_hints`, `snap_final_radius_m` and the available snap diagnostics |
| 404 | `no_path` | Both snap diagnostics and `reason` |
| 503 | `graph_unavailable` | `manifest_status`, `loaded_sites`, `reason` |
| 404 / 405 | `not_found` / `method_not_allowed` | Unknown path or method |
| 500 | `internal_error` | Empty. No exception text or traceback is returned. |

## Verification

`tests/test_api.py` (34 tests) covers:

- startup, single loading and the degraded, stale-asset, failed and unloaded states;
- preset listing and replay;
- key order and coordinate order;
- the S2B −282.77 m sign check;
- equal-distance visibility on S1, S3, S4A and S4B;
- the held-geometry witnesses at 674.37 m (1.715 m against 11.309 m) and 971.18 m (−1.620 m against null);
- a one-arm `no_snap` returning 200;
- every error code;
- the 500 envelope;
- offline, concurrent and repeated requests with byte-identical output and an unmutated graph.

A live run of `uvicorn app.api.main:app` on 2026-12-21 also returned:

- health 200 with both graph versions and counts;
- 8 scenarios;
- the S5 lift as a GeoJSON `Point` with a null grade and an elevator `vertical_entry` with null height;
- S2B `distance_delta_m: -282.77`, with the West 18th and West 26th connectors and no "28th";
- S3 `ascent_delta_m: null`, the midspan null and the DUMBO exit at −1.6 m;
- an extra field returning a 422 `invalid_request` envelope.

The brief listed separate `schemas.py` and `routes.py` modules. Request schemas reuse the M2 models, and the routes live in `main.py`, so those files are not needed.
