# M4 deployment: Docker packaging and live checks (M4-T05)

One Compose service, `jaunt`, packages the FastAPI backend, the offline interface in `app/static` and the pinned `data/` assets, and serves them all on port 8000. The run instructions are in the [README](../README.md).

## Files

| File | Role |
| --- | --- |
| `Dockerfile` | Builds the image. |
| `docker-compose.yml` | Defines the one service. The architecture names it this way; the brief's `compose.yaml` would also be found. |
| `.dockerignore` | An allow-list, so only the build's own files enter the context. |
| `constraints.txt` | Pins the exact versions the test suite ran with, so the image resolves the same closure. |

**`Dockerfile`:**

- **Base:** `python:3.11.9-slim-bookworm`, matching the test venv, Python 3.11.9.
- **Environment:** `PYTHONDONTWRITEBYTECODE`, `PYTHONUNBUFFERED` and `JAUNT_DATA_DIR=/app/data`.
- **Dependencies:** read from `pyproject.toml` with `tomllib` and installed under `constraints.txt`, so there is one list of them. Dev extras are not installed.
- **Contents:** copies `app/` and `data/` only.
- **User:** runs as the non-root user `jaunt` (uid 10001).
- **Server:** binds `uvicorn app.api.main:app` to `0.0.0.0:8000`.
- **Healthcheck:** standard-library Python, so no curl is needed. It requires a 200 from `/api/health`. Settings: 5 s interval, 3 s timeout, 90 s start period, 12 retries.

**`docker-compose.yml`:**

- **Ports:** publishes `8000:8000`.
- **Environment:** sets `JAUNT_DATA_DIR`.
- **Healthcheck:** repeats the Dockerfile's.
- **Filesystem:** `read_only: true`, with a tmpfs at `/tmp`.
- **Nothing external:** no `.env`, no volumes and no other services.

**`.dockerignore`** allows in `pyproject.toml`, `constraints.txt`, `app/` and `data/`, without `__pycache__` or `*.pyc`. That keeps `work/`, `.git`, `tests/`, `docs/` and any venv out of the context.

**Line endings.** `.gitattributes` keeps the build files LF. `data/*.osm` keeps its bytes and `data/*.json` is LF, so the manifest and input hashes verify after a Linux checkout.

## Live evidence (2026-12-21)

**Environment:** Docker 29.9.2 and Compose v5.6.1, through Docker Desktop on Windows 11 (WSL 2 engine, 8 CPUs, 8 GB).

**Clean checkout.** The image was built from a clean export, not the working tree: `git -c core.autocrlf=false archive HEAD`, plus the new uncommitted build files. A file git does not track could not make the build pass.

| Check | Command | Observed |
| --- | --- | --- |
| DEP-01 config and build | `docker compose config`, `docker compose build` | Config resolved with no warnings. Build took 28 s with a 48.67 MB context. pip installed the pinned closure: fastapi 0.115.6, starlette 0.41.3, pydantic 2.9.2, pydantic-core 2.23.4, networkx 3.4.2, shapely 2.0.6, numpy 2.4.6, uvicorn 0.32.1, and others. Image `jaunt-pedestrian-routing:local`, 433 MB. |
| DEP-06 startup readiness | `docker compose up -d`, then polling `/api/health` and `docker inspect` | 1 s: refused, `starting`. 4–6 s: **503** `not_ready` / `unchecked`. 8 s: **200** `ready` / `verified`. 12 s: Docker **healthy**. |
| DEP-03, DEP-04 data and versions | `GET /api/health` | high-line `88b520b2…`, 6,737 nodes, 15,885 edges. brooklyn-bridge `4628016f…`, 15,920 nodes, 35,447 edges. Both `elevation_status: "available"`. |
| DEP-02, DEP-05 API and presets | All 8 presets from `/api/scenarios`, replayed against the container and compared with an in-process `TestClient` on the same data | Same scenario list. All 8 returned **200** and were **JSON-identical** to the local responses: S2B `distance_delta_m` −282.77, S3 `ascent_delta_m` null, the S5 lift a `Point`. `no_snap` and `outside_coverage` (both 404) were also identical. All four README `curl` lines returned 200. |
| DEP-02, DEP-05 browser | Headless Chrome over CDP, `http://localhost:8000/#scenario=…` for all 8 presets | Every preset reached *Ready* and rendered map paths, charts, cue lists and the site table. S5 `data-vertical-entry-action` was `elevator`. **144 requests, all to `localhost:8000`, all 200.** No console errors, warnings or exceptions. |
| DEP-07 offline runtime (M4-V11) | `docker run --rm --network none --read-only --tmpfs /tmp jaunt-pedestrian-routing:local`, with a Python probe inside | Network interfaces: `lo` only. External DNS (`pypi.org`) failed with `gaierror`. Health went refused → 503 → 200 in 8 s, with both sites `available`. `/api/scenarios` returned 8. All 8 presets returned 200 (S2B −282.77, S5 198.22 m, S6 2,372.93 m). `GET /` returned 200. |
| DEP-08 stop and restart | `docker compose stop` and `start`; `docker compose down` and `up -d --no-build` | After stop, the port refused connections. After start: 200 and healthy in 11 s. After down, no container remained. After `up --no-build`: 200 and healthy in 10 s, and 8 of 8 presets returned 200. Nothing was rebuilt or regenerated. |
| Least privilege | `docker exec jaunt-jaunt-1 id`, `touch /app/data/x` | `uid=10001(jaunt)`. Writes fail with `Read-only file system`, and `ReadonlyRootfs=true`. The service ran every check above without writing to disk. |

Offline is proved in two parts:

- **No network:** a container with no network interface serves everything, from inside.
- **Published container:** the Compose container on port 8000 served a browser whose every request stayed on `localhost:8000`.

A container with `--network none` cannot publish a port, so one run cannot show both.

**Result.** DEP-01 to DEP-08 pass on live evidence. M4-V11 (offline runtime) and M4-V12 (deployment) pass.

**Gaps and differences:**

- **DEP criteria:** the repository docs do not define DEP-01 to DEP-08. They follow the M4-T05 brief, and the architecture and ADR-05 require one self-contained Compose service on port 8000 that serves offline.
- **uvloop:** this Linux-only extra of `uvicorn[standard]` resolved to 0.24.0 in the image. It is outside `constraints.txt`, because the Windows test venv never installs it. The JSON-identical replay above covers that difference.
- **Startup time:** measured readiness was 8–12 s. The README says 10–30 s to allow for slower hosts.
- **Local development:** the non-Docker command is carried over from `docs/m3-api.md`. M4-T05 did not re-run it in a fresh venv.

## Re-verification after M4-T06 (2026-12-21)

M4-T06 changed one file that goes into the image: `app/static/styles.css` gained a global `[hidden]` rule, the fix for the defect the screenshots exposed. The live checks were repeated on a clean export of `HEAD` with that file applied:

| Check | Observed |
| --- | --- |
| DEP-01 | Config valid. Build 8 s (cached dependency layer), 48.67 MB context, 433 MB image. |
| DEP-06 | 503 at 4 s, 200 at 10 s, Docker `healthy` at 12 s. The served stylesheet carries the new rule. |
| DEP-03, DEP-04 | Same pinned graph versions and counts, both sites `available`. |
| DEP-02, DEP-05 | All 8 presets and both error cases JSON-identical to in-process responses. Headless Chrome: 144 requests, all to `localhost:8000`, all 200. No console problems and no hidden element rendered on any preset. All four README `curl` lines returned 200. |
| DEP-07 | `--network none`, read-only: `lo` only, DNS fails, ready in 7 s, 8 of 8 presets and `GET /` 200. |
| DEP-08 | `stop`/`start` healthy in 11 s; `down`/`up --no-build` healthy in 11 s. |
| Least privilege | `uid=10001(jaunt)`. |

These checks bind to Docker tree digest `0312e3d7444148303df49cb6b46b21d171b9221a0a9b5283d885666cbf51b624`. That is the SHA-256 of the git blob ids of every file under `app/`, `data/`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `constraints.txt` and `pyproject.toml`. The milestone validation reports under `data/` are left out: the app never reads them, and the M4 writer rewrites its own on every run. `tests/test_m4_integration.py` recomputes it, and fails if any of those files changes without a new live Docker run recorded here.

## Re-verification after the M5 UI fixes (2026-12-21)

M5 fixed five interface findings (D1, D2 and H1 to H3, see [the M5 audit](m5-e2e-and-ui-audit.md)). They changed five files under `app/static/`: `styles.css`, `index.html`, `map.js`, `elevation.js` and `jaunt-core.js`.

The live checks were repeated on a clean export of `HEAD` with those files applied. The container ran on host port 8766, so port 8000 stayed free.

| Check | Observed |
| --- | --- |
| DEP-01 | Config valid. Build 11 s (cached dependency layer), 48.72 MB context, 433 MB image. |
| DEP-06 | 503 at 3 s, 200 at 8 s, Docker `healthy` at 12 s. The served stylesheet carries `color-scheme: only light`. |
| DEP-03, DEP-04 | Same pinned graph versions and counts, both sites `available`. |
| DEP-02, DEP-05 | All 8 presets and both error cases JSON-identical to in-process responses. Headless Chrome: 144 requests, all to the container, all 200. No console problems and no hidden element rendered on any preset. All four README `curl` lines returned 200. |
| DEP-07 | `--network none`, read-only: interfaces `['lo']`, DNS fails, ready in 7 s, 8 of 8 presets and `GET /` 200. |
| DEP-08 | `docker stop` refuses connections; `docker start` is back to 200 and `healthy` in 12 s. |
| Least privilege | `uid=10001(jaunt)`; writes to `/app/data` fail with "Read-only file system". |

These checks bind to Docker tree digest `3c9608bb3bdf875ef01cb9115069fbbd1368a645e96960547bde2e2f53c3a734`. The M5 final clean-checkout run (M5-T04) still repeats the full deployment check.

## M5 final release candidate (M5-T04, 2026-12-21)

M5-T04 pinned the Linux-only `uvloop 0.24.0` wheel in `constraints.txt`. That file is a build input, so the digest changed.

The full deployment check was repeated from a pure `git archive` export of runtime commit `6dd9144`. Docker started from a clean state, with no prior Jaunt image or container, and the exact `docker compose up` ran on port 8000. Every step passed:
- the cold build;
- 503, then 200, then `healthy`;
- 16 of 16 JSON-identical responses (presets, non-preset requests, negative codes);
- the four README `curl` lines;
- the browser pass with screenshots;
- stop and start, and down and up without a rebuild;
- `--network none`;
- the non-root, read-only checks.

The full record is in [the M5 hardening and deployment record](m5-hardening-and-deployment.md).

These checks bind to Docker tree digest `7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c`.

## Automated guards

`tests/test_m4_docker.py` checks the packaging files without running Docker:

- **Dockerfile:** base tag, environment, binding, healthcheck, non-root user, no network fetches at runtime.
- **Compose:** port, environment, healthcheck start period of at least 45 s, read-only, no `.env` or volumes.
- **`.dockerignore`:** evaluated against `git ls-files`. Every tracked file under `app/` and `data/` is included, including vendor, map context and every data input. `work/`, `.git`, `tests/`, `docs/` and caches are excluded.
- **Constraints:** `constraints.txt` agrees with the `pyproject.toml` pins.
- **README:** the four endpoint examples are present, and the S5 and S2B bodies are exactly the preset requests.
