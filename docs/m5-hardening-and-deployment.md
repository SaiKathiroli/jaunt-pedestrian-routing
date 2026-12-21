# M5 release hardening and final deployment (M5-T04)

Recorded 2026-12-21. Two gates are rated here:

| Gate | Rating |
| --- | --- |
| M5-V13, repository hardening | **PASS** |
| M5-V12, final Docker deployment | **PASS** |

**What was verified:**

| Item | Value |
| --- | --- |
| Release candidate | Runtime commit `6dd9144fc0805ceb5ed93cee9942918570778709` |
| Docker tree digest | `7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c` |
| Source of the build | A pure `git -c core.autocrlf=false archive HEAD` export of that commit, with no uncommitted files overlaid |

This record names that commit. It never names the commit that adds the record itself.

## 1. Triage

| Priority | Finding | Decision |
| --- | --- | --- |
| P0 | None found. No illegal routing, fabricated heights, broken API, failed startup or leaked traceback appeared in the eight checks below or in M5-T01 to M5-T03. | — |
| P1 | `uvloop 0.24.0` was installed in the Linux image without a pin, because the Windows test environment never installs it. | Fixed: `uvloop==0.24.0; sys_platform != "win32"` in `constraints.txt` |
| P1 | The README cited its sources but had no explicit OSM/ODbL notice or library licences. | Fixed: a "Data and licences" section |
| P1 | The UI fixes left no post-fix screenshots. | Fixed: five new captures in `docs/screenshots/m5/`; the M4 originals are left as historical evidence |
| P2 | Data gaps and dated facts. | Not changed; recorded in [the remaining limitations](remaining-limitations.md) |
| Out of scope | New features, redesigns, other sites. | None attempted |

**P2 items:**
- Brooklyn Bridge Tier 4 (M3-V03 CONDITIONAL);
- the unknown West 14th lift landing height;
- West 26th Street framed as a dated snapshot;
- the LOC and NYS sources that returned 403 (NOT VERIFIED);
- timings that vary by machine.

The P1 fixes were made in the candidate commit and regression-tested first. The plain suite passed 393 tests. The one failure was the Docker binding guard, which by design fails until a live run is recorded for the new digest. Only then did the clean-checkout Docker run begin.

## 2. Eight-point hygiene audit (M5-R09)

The guards are in `tests/test_m5_hardening.py`.

| # | Check | Evidence | Result |
| ---: | --- | --- | --- |
| 1 | Pinned dependencies, including Linux-only packages | `pip freeze` inside the image lists 20 packages and matches `constraints.txt` exactly. `uvloop` is the only Linux-only package, pinned with a marker. | PASS |
| 2 | No secrets or private configuration | No `.env`, key, certificate or credential file among the 170 tracked files. No AWS, GitHub or private-key pattern, no assigned password or API key, and no personal user path in any tracked text file. The single "AppData" hit is the `LOCALAPPDATA` variable name in the Chrome finder. The Compose file has no `env_file` or volumes. | PASS |
| 3 | Source attribution | README "Data and licences". `data/manifest.json`: "© OpenStreetMap contributors", `ODbL-1.0`. The page shows the map attribution and a footer: OSM ODbL, USGS 3DEP NY_CMPG_2013, NOAA 2017 class 17. The README names the structural source as the 2017 USACE NCMP lidar via NOAA Digital Coast 9306, as in `data/structural-anchors.json`. | PASS |
| 4 | Vendored library licences | `app/static/vendor/leaflet/LICENSE`, `chartjs/LICENSE.md` and `VERSIONS.json` are tracked and present inside the image at `/app/app/static/vendor/`. | PASS |
| 5 | Repository and asset size | 170 tracked files, 49.82 MB. Build inputs 46.45 MB; build context 48.72 MB; image 433 MB. Largest files: `terrain-cache-high-line.json` 24.11 MB, `terrain-cache-brooklyn-bridge.json` 10.94 MB, `brooklyn-bridge.osm` 5.56 MB, `high-line.osm` 2.56 MB, `chart.umd.js.map` 0.92 MB. Guard budget: total under 60 MB, no file over 30 MB. | PASS |
| 6 | No raw lidar or regional datasets | No `.las`, `.laz`, `.tif`, `.npz`, `.gpkg` or `.pbf` file and nothing under `work/` is tracked. The image's `/app` holds only `app`, `data`, `pyproject.toml` and `constraints.txt`. A filesystem search of the image found no lidar or raster file; `work`, `tests`, `docs`, `scripts` and `.git` are absent. | PASS |
| 7 | Error responses disclose nothing | A live check of each response: 422 (extra field; malformed JSON), 404 `outside_coverage`, `no_snap`, `no_path` and `not_found`, 405, 503 `graph_unavailable` from a failed manifest, and a forced 500. Each is exactly `{"error": {code, message, details}}`, with no traceback, file path, `site-packages` or exception name. The forced 500 hides its message and the data path. | PASS |
| 8 | Non-root, read-only runtime | The container runs as `uid=10001(jaunt)`, and writes to `/app` and `/app/data` fail with "Read-only file system". Compose sets `read_only: true` with a tmpfs `/tmp`, and has no `.env`, volume, privileged mode or added capabilities. | PASS |

## 3. Clean-checkout final Docker verification (M5-R08)

The run used Docker 29.9.2 and Compose v5.6.1 under Docker Desktop on Windows 11.

| Step | Action | Observed |
| ---: | --- | --- |
| 1 | Clean checkout | `git archive` of `6dd9144` into an empty folder. `app/`, `data/`, `Dockerfile`, `docker-compose.yml`, `constraints.txt`, `pyproject.toml`, `README.md` and `.dockerignore` are all present; there is no `work/` or `.git`. The allow-list keeps `tests/` and `docs/` out of the build context. |
| 2 | `docker compose config` | Exit 0, no warnings. One service, port `8000:8000`, `JAUNT_DATA_DIR=/app/data`, `read_only: true`, tmpfs `/tmp`, no `.env` or volumes. |
| 3 | Clean Docker state | Port 8000 was free. Only Jaunt artefacts were removed: the exited `jaunt-jaunt-1`, the `jaunt-pedestrian-routing:local` image and network `jaunt_default`. No Jaunt image remained. The unrelated `retrievaldb-db-1` was not touched. |
| 4 | `docker compose up` (run detached) | Built and started in 29 s, with a 48.72 MB context and a 433 MB image. The `constraints.txt` change invalidated the dependency layer, so pip installed the whole pinned closure, including `uvloop-0.24.0`, from the package index. Only the base image `python:3.11.9-slim-bookworm` came from the local cache. Readiness: 503 `not_ready`/`unchecked` at 4 s, 200 `ready`/`verified` at 8 s, Docker `healthy` at 12 s. |
| 5 | Health and presets | `ready`/`verified`. high-line `88b520b2…` (6,737 nodes, 15,885 edges), brooklyn-bridge `4628016f…` (15,920, 35,447), both `elevation_status: available`. `/api/scenarios` returns 8. |
| 6 | README `curl` examples | All four lines, run as written against `localhost:8000`, returned 200. |
| 7 | Parity with the in-process service | 16 of 16 JSON-identical: 8 presets, 4 non-preset requests (High Line and Brooklyn Bridge, route and compare) and the 4 negative codes (422 `invalid_request`, 404 `outside_coverage`, `no_snap`, `no_path`). No traceback in any body. |
| 8 | Browser pass and screenshots | Headless Chrome against `localhost:8000` visited all 8 presets: each computed with no error panel and 0 hidden elements rendered. 162 requests, all to `localhost:8000`, all 200. No console error or exception. At 390 px the page width stays within the viewport. Five PNGs were written to `docs/screenshots/m5/` by `tests/js/capture_release_screenshots.mjs`. |
| 9 | Stop and restart | After `docker compose stop` the port refused connections; `docker compose start` was back to 200 and `healthy` in 12 s. After `docker compose down` no container remained; `docker compose up -d --no-build` was back to 200 and `healthy` in 10 s, and parity again 16 of 16. |
| 10 | Offline runtime | `docker run --rm --network none --read-only --tmpfs /tmp jaunt-pedestrian-routing:local`, probed from inside. Interfaces: `['lo']` only; DNS for `pypi.org` fails with `gaierror`; health went refused, then 503, then 200 in 7 s with both sites `available`; 8 of 8 presets 200; `GET /` 200. As `uid=10001`, a write to `/app/data` failed (read-only). |
| 11 | Digest and teardown | Docker tree digest `7c1d6a9a…` is recorded in [the deployment record](m4-deployment.md). After `docker compose down`, port 8000 refuses connections; only `retrievaldb-db-1` is running. |

Adding this record, the screenshots and the guard test does not change the digest: the allow-list excludes `docs/` and `tests/`. The plain suite passes on the evidence commit.

## 4. Release-candidate screenshots

These are headless Chrome captures of the container on `localhost:8000`, taken after the five M5 UI fixes. The originals in `docs/screenshots/` stay as M4 evidence.

| File | Shows |
| --- | --- |
| `docs/screenshots/m5/s1-high-line-held-geometry.png` | S1 hovered at 674.37 m: deck 11.309 m against "Route elevation (terrain model): 1.715 m"; legend 1,021.66 m; opaque chart |
| `docs/screenshots/m5/s2b-high-line-vs-street.png` | S2B: both maps and both charts, −282.77 m, the West 18th and West 26th cues |
| `docs/screenshots/m5/s3-brooklyn-bridge-tier4-gap.png` | S3: the backed unknown-interval label, −1.62 m terrain, the DUMBO stair exit |
| `docs/screenshots/m5/s5-elevator-and-disclosures.png` | S5: the "⇅ Lift" badge beside the start marker, the 0 m elevator segment, three warnings |
| `docs/screenshots/m5/s2b-narrow-390px.png` | S2B at 390 px with no horizontal overflow |
