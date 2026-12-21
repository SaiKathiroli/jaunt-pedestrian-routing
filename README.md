# Jaunt: elevation-aware pedestrian routing

## 1. The problem

Walkers in cities move on stacked surfaces:
- **Stacked paths:** an elevated park or bridge promenade can sit directly above a street, so two paths overlap in plan while lying metres apart in height.
- **Constrained transfers:** moving between them is only possible at stairs, ramps or lifts.
- **Snapping ambiguity:** a point on the map can belong to either surface.
- **Wrong heights:** a bare-earth terrain model reports the ground under a deck, not the deck people walk on.

This project explores how routing, elevation profiles and navigation cues change once those facts are modelled explicitly.

## 2. What this prototype does

It runs locally and offline, and covers two New York City study areas: **the High Line** and **the Brooklyn Bridge**.

- **Graph:** a pedestrian graph built from pinned OpenStreetMap extracts. Elevated decks, streets and audited vertical connectors (stairs, ramps, lifts) are kept on separate levels.
- **Snapping:** level-aware endpoint snapping, with `auto`, `ground` or `elevated` hints.
- **Routing modes:** `standard_2d` (the prototype's own baseline model) and `elevation_aware`, with `auto`, `elevated` or `street` preferences and an optional step-free constraint.
- **Heights:** a walking-surface elevation model.
  - Ground comes from a USGS terrain cache.
  - Decks come from datum-verified lidar deck controls.
  - Connectors are inferred between their landings.
  - Unsupported spans stay `null` and are never interpolated.
- **Outputs:** segment classes (raw OSM tags or seven semantic classes) and ordered navigation cues, including vertical entry and exit events.
- **Service:** a FastAPI HTTP API, plus a browser interface (local Leaflet and Chart.js) with synced maps, elevation profiles, segment tables and cues.

## 3. Quick start

Requirements: Docker with Compose v2.

- **What you don't need:** no separate data download, API key, `.env` file or Python setup. The map extracts, terrain caches and structural anchors are in the repository.
- **What the first build fetches:** the `python:3.11.9-slim-bookworm` base image and the pinned Python packages.
- **At runtime:** the running service works offline.

```sh
git clone https://github.com/SaiKathiroli/jaunt-pedestrian-routing.git
cd jaunt-pedestrian-routing
docker compose config
docker compose up --build
```

Open <http://localhost:8000>.

**Start-up.** The graphs load in the background, so the page shows *Initializing…* and `/api/health` returns 503 until they are ready. On the reference machines the service was ready 8–22 s after the container started, and a first build adds about 30–45 s. Allow a minute or two on a first run.

**What the image contains.** The pinned extracts, terrain caches, structural anchors and fixtures. After the build, the running service makes no external requests. It runs as a non-root user on a read-only filesystem.

Stop it with:

```sh
docker compose down
```

## 4. Using the interface

Choose a preset under **Scenario**. The page runs it and shows the map, summaries, elevation profile, segment inspection and navigation cues. All eight presets come from `GET /api/scenarios`:

| Preset | What it shows |
| --- | --- |
| **S1** | The same High Line path in both modes (1,021.66 m). Hover the profile at 674.37 m: deck 11.309 m against terrain 1.715 m (NAVD88). |
| S2A | Ground start at West 19th Street, entering the High Line by the West 23rd Street stairs (+8.2 m) |
| **S2B** | The High Line against the street below it, from identical snaps. Elevated 1,021.34 m with 2 transfers; street 738.57 m with 0; the street route is 282.77 m shorter. |
| **S3** | Over the Brooklyn Bridge to the DUMBO stairs (1,857.95 m). The amber band is the main span's unknown walking height. |
| S4A, S4B | Ground-only control routes next to each structure (59.96 m and 266.41 m) |
| **S5** | Step-free entry by the West 14th Street lift: a zero-length lift point with an unknown height change |
| S6 | A step-free Brooklyn Bridge route by the Tillary Street ramp (2,372.93 m) |

**Reading the views:**
- **Compare presets:** two maps that pan and zoom together, or one map with **Overlay both arms**.
- **Profiles:** the solid line is the walking surface and the dashed line is bare-earth terrain. Terrain can go below zero; under the Brooklyn Bridge it reaches −1.62 m. Breaks shaded amber are unknown heights, drawn as gaps rather than guesses. When a profile has gaps, ascent and descent totals read *Incomplete*.
- **Linked selection:** clicking a segment row, a map segment or a cue highlights the same segment in all three views. Escape clears it.
- **Classes:** the baseline shows raw OSM tags (`osm_raw`). The elevation-aware mode shows semantic classes such as elevated path, bridge, stairs, ramp, elevator and underpass.
- **Warnings:** chips and the diagnostics panel show where heights are unknown, connector costs are uncertain, or step-free data is static mapping only.

## 5. HTTP API

| Method and path | Purpose |
| --- | --- |
| `GET /api/health` | Readiness: `status`, `manifest_status`, and per site the graph version, counts and elevation status. 503 until ready. |
| `GET /api/scenarios` | The eight presets, each with `id`, `title`, `description`, `site`, `graph_version`, `endpoint` and `request` |
| `POST /api/route` | One route |
| `POST /api/compare` | Two arms with a diff |

**Route request:**
- `origin` and `destination`, each `{"lat": …, "lon": …}` (WGS84);
- `mode`: `standard_2d` or `elevation_aware`;
- optional `site`: `high-line` or `brooklyn-bridge`; otherwise it is chosen from the endpoints;
- optional `origin_level` and `destination_level`: `auto` (default), `ground` or `elevated`;
- optional `preference`: `auto` (default), `elevated` or `street`;
- optional `step_free`: default `false`.

A compare request uses the same fields with `comparison_type` (`baseline_vs_elevation_aware` or `elevated_vs_street`) in place of `mode` and `preference`. Unknown fields are rejected.

**Route response:**
- `site`, `graph_version`, `mode`, `preference`, `step_free`, `ignored_fields`;
- `summary`: distance, cost, ascent and descent, profile completeness, elevation and classification models, transfers;
- `snapping_diagnostics`;
- `geometry`: GeoJSON, `[lon, lat]`;
- `elevation_profile`: metres, NAVD88, with `null` for unknown;
- `segments`, `navigation_cues` and `warnings`.

**Compare response:** `routes` holds each arm as `{route, error}`, and `diff` is the second arm minus the first. If one arm fails, the response is still 200, with that arm's `error` set and `diff: null`.

**Errors** use `{"error": {"code", "message", "details"}}`:

| Status | Code |
| --- | --- |
| 422 | `invalid_request` |
| 404 | `outside_coverage`, `no_snap` or `no_path` |
| 503 | `graph_unavailable` |
| 500 | `internal_error` (no internals exposed) |

[Full API notes](docs/m3-api.md)

Bash, zsh, or PowerShell 7.3 and later (write `curl.exe` in PowerShell):

```sh
curl -s http://localhost:8000/api/health
curl -s http://localhost:8000/api/scenarios
```

S5: from street level up to the High Line by the West 14th Street elevator.

```sh
curl -s -X POST http://localhost:8000/api/route -H "Content-Type: application/json" -d '{"site": "high-line", "origin": {"lat": 40.7419342, "lon": -74.0079124}, "destination": {"lat": 40.7432546, "lon": -74.0070436}, "origin_level": "ground", "destination_level": "elevated", "step_free": true, "mode": "elevation_aware", "preference": "auto"}'
```

S2B: the High Line compared with the street below it.

```sh
curl -s -X POST http://localhost:8000/api/compare -H "Content-Type: application/json" -d '{"site": "high-line", "origin": {"lat": 40.7454371, "lon": -74.0064434}, "destination": {"lat": 40.7508332, "lon": -74.0020573}, "origin_level": "ground", "destination_level": "ground", "step_free": false, "comparison_type": "elevated_vs_street"}'
```

**Windows PowerShell 5.1.** It strips the double quotes inside the JSON when it passes them to `curl.exe`, so the two POST examples fail there with `invalid_request`. Use `Invoke-RestMethod` instead; this block was tested in PowerShell 5.1 and 7:

```powershell
Invoke-RestMethod http://localhost:8000/api/health | ConvertTo-Json -Depth 3
(Invoke-RestMethod http://localhost:8000/api/scenarios).scenarios | Format-Table id, title
$body = '{"site": "high-line", "origin": {"lat": 40.7419342, "lon": -74.0079124}, "destination": {"lat": 40.7432546, "lon": -74.0070436}, "origin_level": "ground", "destination_level": "elevated", "step_free": true, "mode": "elevation_aware", "preference": "auto"}'
(Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/route -ContentType "application/json" -Body $body).summary | Format-List
$body = '{"site": "high-line", "origin": {"lat": 40.7454371, "lon": -74.0064434}, "destination": {"lat": 40.7508332, "lon": -74.0020573}, "origin_level": "ground", "destination_level": "ground", "step_free": false, "comparison_type": "elevated_vs_street"}'
(Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/compare -ContentType "application/json" -Body $body).diff | Format-List
```

## 6. Architecture

The pipeline, in order:

1. **Graph build:** pinned OSM, plus the corridor audit, give a versioned graph. High Line `88b520b2…` (6,737 nodes, 15,885 edges); Brooklyn Bridge `4628016f…` (15,920, 35,447).
2. **Snapping:** level-aware endpoint snapping.
3. **Search:** a cost search that respects preference and step-free constraints.
4. **Profile:** a walking-surface profile with explicit unknowns.
5. **Classes and cues:** semantic segment classes and cues.
6. **Interface:** the offline UI.

The routing core is a lightweight Python and NetworkX solver, chosen for full control in the prototype. Valhalla is the documented first trial for a production engine adapter.

Details: [architecture](docs/architecture.md), [research and engine evaluation](docs/research.md), [elevation methodology](docs/elevation-methodology.md), [decision records](docs/decisions/ADR-01.md).

### Local development without Docker

```sh
pip install -e ".[dev]"
uvicorn app.api.main:app --host 127.0.0.1 --port 8000
python -m pytest -q
```

Use Python 3.11. Set `JAUNT_DATA_DIR` to read the data from a directory other than `data/`.

## 7. Validation highlights

Milestone 5 closed as **CONDITIONAL PASS**: 14 gates PASS, 1 CONDITIONAL (the Brooklyn Bridge span), 0 FAIL ([M5 results](docs/m5-validation-results.md)).

- **Scenarios:** 8 scenarios over 14 route arms, with 45 of 45 staged assertions and 140 of 140 route invariants. Also 4 fresh non-preset requests and 4 negative error codes.
- **Interface:** 12 automated checks driven by real mouse and keyboard events, plus a human sign-off on 2026-12-21 ([UI audit](docs/m5-e2e-and-ui-audit.md)).
- **Deployment:** a cold `docker compose up` from a clean checkout of runtime commit `6dd9144`, with 16 of 16 responses identical to the in-process service, a run with `--network none`, and restart checks ([deployment](docs/m5-hardening-and-deployment.md)).
- **Failure analysis:** seven untagged Brooklyn Bridge ways broke the DUMBO and step-free routes. It was fixed with bracketed continuity inference that adds no node or edge ([failure analysis](docs/failure-analysis.md)).
- **Test runs, per the M5 report:** the plain `python -m pytest -q` reported 402 passed and 0 skipped. The separate writer mode, `--write-m5-validation`, reported 401 passed and 1 skipped, because it skips the check of the report it regenerates.
- **Release audit (M6):** a fresh clone on Windows, with a new Python 3.11 environment, passed 407 tests with 0 skipped. Every README command then ran as written, in bash, PowerShell 7 and PowerShell 5.1 ([release audit](docs/m6-release-audit.md)).

All 20 assignment items are mapped to evidence in [the requirement traceability](docs/requirements-traceability.md).

## 8. Known limitations

- **Brooklyn Bridge main span** (way `375157261`, about 455 m): no qualified walking-surface height, so the profile shows a gap. S3 coverage is 72.8% and S6 78.7%, with *Incomplete* totals. This finding stays **CONDITIONAL**. Two archival sources, LOC HAER NY-18 and the NYS lidar directory, could not be opened (human verification and a 403) and are **NOT VERIFIED** ([bridge follow-up](docs/m5-elevation-followup.md)).
- **Static access data:** the High Line routes use a pinned OSM snapshot. On 2026-12-21 the operator's chart listed the West 18th and West 26th Street stairs without a closure note, but the prototype is not a live closure or elevator-status service. Mapped step-free links do not guarantee wheelchair access.
- **West 14th Street lift:** the lower landing height is unknown, so its height change is reported as unknown.
- **Unresolved connectors:** West 20th Street, the West 23rd Street lift, West 28th Street and the West 34th Street spur are left unresolved rather than guessed.
- **Scope:** two pinned study areas only. A request outside them returns `outside_coverage`. Heights are modelled from the cited sources, not field surveys.

Full register: [remaining limitations](docs/remaining-limitations.md).

## 9. Data and licences

- **Map data:** © OpenStreetMap contributors, available under the Open Database License (ODbL 1.0). <https://www.openstreetmap.org/copyright>. The pinned extracts and their hashes are listed in `data/manifest.json`.
- **Terrain:** USGS 3D Elevation Program (3DEP), 1 m DEM, project NY_CMPG_2013 (public domain).
- **Structural heights:** the 2017 USACE NCMP topobathymetric lidar of New York City, distributed through NOAA Digital Coast (dataset 9306). Only class 17 bridge-deck returns are used.
- **Checks only:** NOAA tide station 8517847 bench marks BBBR 1 and BBBR 2 were used for a read-only cross-check. The High Line operator's access page, `thehighline.org/visit/`, was read on 2026-12-21.
- **Libraries:** Leaflet 1.9.4 (BSD-2-Clause) and Chart.js 4.4.9 (MIT). Their licence files ship with the image under `app/static/vendor/`, and `app/static/vendor/VERSIONS.json` records their hashes.

## 10. Engineering write-up and demo

- **Engineering write-up** (two pages): [docs/engineering-writeup.pdf](docs/engineering-writeup.pdf). The source is [docs/engineering-writeup.html](docs/engineering-writeup.html).
- **Demo recording:** <https://youtu.be/pmOz7Z-sAFY> (8 min 26 s, unlisted on YouTube). The video description has chapters, and corrects two spoken slips: the S1 tooltip position and the S2B entry street.
