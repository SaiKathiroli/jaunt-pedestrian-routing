# M6-T04 release audit and clean-checkout run

Date: 2026-12-21. Audited revision: `f366b3220e7f17c0b114f33eef51794ede2b3eea` (`f366b32`), the remote `main` at the time of the clean checkout. Runtime candidate: `6dd9144fc0805ceb5ed93cee9942918570778709`. Docker build-tree digest: `7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c`.

This file records what was run and observed. M6-T05 carries it into the M6 validation report.

## Gate summary

| Gate | Status | Basis |
| --- | --- | --- |
| M6-V03 Release candidate preserved | PASS | No runtime or build-input change since `6dd9144`; digest unchanged; M2–M4 reports byte-identical to the M5 baseline |
| M6-V04 Repository complete and accessible | PASS | Contents, hygiene and anonymous access pass. The repository failed the first access probe because it was private; the owner made it public and the recheck passed (section 3). Item 15, the demo link, was added on 2026-12-22 |
| M6-V05 Starts with `docker compose up` | PASS | Clean checkout, README commands verbatim |
| M6-V06 API reproducible | PASS | All README examples return 200 in bash, PowerShell 7 and Windows PowerShell 5.1 |
| M6-V07 Regression integrity | PASS | Clean checkout: 407 passed, 0 skipped, after one checkout defect was fixed (below) |
| M6-V08 README independently usable | PASS | Every step works as written, including the anonymous HTTPS `git clone`. The demo link was added to section 10 on 2026-12-22 |

## 1. Release candidate (M6-V03)

| Check | Result |
| --- | --- |
| Runtime and build-input diff | `git diff 6dd9144..f366b32 -- app data Dockerfile docker-compose.yml constraints.txt .dockerignore pyproject.toml` lists only `data/m5-validation-results.json`. The digest excludes that report |
| Docker build-tree digest | `7c1d6a9a…bf1c`, unchanged |
| M2–M4 reports | Last changed in `c018f10`, `bf05f19` and `f893b8a`. Their bytes match the SHA-256 values in `docs/m5-release-baseline.md` |
| M5 report | Last changed in `9cfae3d` |
| M4 screenshots | Last changed in `f893b8a` |
| M5 screenshots | Last changed in `0352abc` |
| Cold-build evidence | Reused from `0352abc` (cold build and `--network none`), because the digest is unchanged. A live run from the clean checkout was still made (section 4) |

## 2. Repository contents and hygiene (M6-V04, part 1)

All 15 required items are tracked:

- **Code and frontend:** `app/` (api, graph, routing, snapping, elevation, classification, navigation, models, static). The vendored Leaflet 1.9.4 and Chart.js 4.4.9 sit under `app/static/vendor/`, with their licences and `VERSIONS.json`.
- **Build and dependencies:** `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `constraints.txt` and `pyproject.toml`.
- **Data:** both OSM extracts, the corridor audits, the manifest, the terrain caches, the structural anchors and the scenario fixtures.
- **Tests:** `tests/` (42 files).
- **Documents:** `README.md` and `docs/research.md`; `docs/architecture.md` with 5 files under `docs/decisions/`; the elevation methodology and its follow-up; the failure analysis and the limitations list; the traceability matrix; the M2–M5 reports and the M5 audit documents.
- **Write-up and demo:** `docs/engineering-writeup.pdf`, and the demo link in README section 10 (added 2026-12-22).

Hygiene results:

| # | Check | Result |
| --- | --- | --- |
| 1 | Secrets | 0 hits for token, key or private-key patterns in tracked files, and 0 across all 44 commits |
| 2 | Host paths | 0 absolute user paths (`C:\Users`, `/home/`, `/Users/`) in tracked files |
| 3 | Datasets | Only OSM (ODbL), USGS 3DEP-derived caches, USACE NCMP (NOAA Digital Coast 9306)-derived anchors and NOAA bench marks, as credited in the README |
| 4 | Required files ignored | None. Both files referenced by the manifest are tracked, and the clean checkout ran the full suite and the container |
| 5 | Size | 187 tracked files, 52.49 MB, `git archive` 52.68 MB. Largest file: `data/terrain-cache-high-line.json` at 25.28 MB, under GitHub's 50 MB warning. No `.mp4`, `.las`/`.laz` or `.tif` in the tree or in history |
| 6 | Caches and venvs | None tracked (`__pycache__`, `.pytest_cache`, `.venv`, `node_modules`, `work/`, logs) |
| 7 | Names | `docker-compose.yml`, the folder `jaunt-pedestrian-routing` and every `docs/` path in the README match the clone |
| 8 | Links | 37 relative links in `README.md`, `docs/requirements-traceability.md` and `docs/m5-handoff.md` resolve, with 0 broken. External links are the repository itself, its `blob/main/docs/…` pages and openstreetmap.org/copyright |

## 3. Reviewer access (M6-V04, part 2)

### First probe: failed

| Probe (no credentials, no cookies) | Result |
| --- | --- |
| `GIT_TERMINAL_PROMPT=0 git -c credential.helper= ls-remote https://github.com/SaiKathiroli/jaunt-pedestrian-routing.git` | `could not read Username`, so authentication is required |
| `GET https://github.com/SaiKathiroli/jaunt-pedestrian-routing` | 404 |
| `GET …/blob/main/README.md` and `…/blob/main/docs/engineering-writeup.pdf` | 404 |
| `GET raw.githubusercontent.com/…/main/docs/engineering-writeup.pdf` | 404 |

The repository is private. The M6-T02 note that it was public was wrong: that probe must have used stored credentials. Until the owner makes it public, or grants reviewers access:

- the README's `git clone` fails for a reviewer;
- the six repository links in the write-up PDF fail for a reviewer.

The clean checkout below therefore cloned over the owner's SSH remote.

### Recheck after the owner made the repository public: passed

Remote `main` was then `25ae973`, which adds only this record and its guards to the audited `f366b32`.

| Probe (no credentials, no cookies) | Result |
| --- | --- |
| `git ls-remote` (same command as above) | `25ae973754cc98dbfbe9f435d6253c9ef00a8e55 refs/heads/main` |
| Repository page, `blob/main/README.md` and `blob/main/docs/engineering-writeup.pdf` | 200 |
| The write-up's five `blob/main/docs/…` links, and openstreetmap.org/copyright | 200 |
| Raw `docs/engineering-writeup.pdf` | 200, with the same SHA-256 as the committed file |
| The README's `git clone https://…/jaunt-pedestrian-routing.git` | Cloned `25ae973` (188 files) with no prompt. Runtime inputs and `.gitattributes` identical to `f366b32`; `docker compose config` exits 0; the six historical report hashes match the baseline |

The commit history is now public too, including the author name and email on each commit.

## 4. Clean checkout

The checkout went into a new temporary folder, `git clone` of the remote `main`, with no files carried over.

**Defect found and fixed.** The first clean run (of `94e6718`) gave 406 passed and 1 failed: `test_historical_reports_match_the_release_baseline`.

- **Cause:** Git for Windows defaults to `core.autocrlf=true`. `.gitattributes` pinned LF for `data/*.json` but not for `docs/m*-validation-results.md`, so a Windows clone checked out those three reports with CRLF, and their byte hashes no longer matched the baseline. The LF-normalised hashes matched exactly.
- **Fix:** `f366b32` adds `docs/m*-validation-results.md text eol=lf`. `.gitattributes` is not a digest input, so the digest is unchanged.

The whole run was then repeated from a fresh clone of `f366b32`:

| Step (README wording) | Observed |
| --- | --- |
| Python setup | New Python 3.11.9 venv, then `pip install -e ".[dev]"`. Installed versions match all 20 pins in `constraints.txt` (uvloop is skipped on Windows by its marker). `app` imported from the clone |
| `python -m pytest -q` | **407 passed, 0 skipped**, in 7 min 45 s; `git status` clean afterwards (no files written) |
| Port check | Port 8000 free before the run |
| `docker compose config` | Exit 0, nothing on stderr. One service; image `jaunt-pedestrian-routing:local`; `8000:8000`; `JAUNT_DATA_DIR=/app/data`; `read_only: true`; tmpfs; no `.env` file or volumes |
| `docker compose up --build` | Built in about 45 s. The dependency layer was rebuilt because this Windows clone checks `pyproject.toml` out with CRLF, which changes the `COPY` layer; installation is unaffected. User `jaunt`, read-only root filesystem. `/api/health` returned 200 at 75 s after the command, build included; the first healthcheck, 22 s after container start, passed |
| README `sh` examples in bash | health 200 (`ready`, `verified`, `88b520b2` and `4628016f`, elevation `available`); scenarios 200 (S1, S2A, S2B, S3, S4A, S4B, S5, S6); route 200 (198.22 m, 13 response keys); compare 200 (two arms, delta −282.77 m) |
| The same examples in PowerShell 7.6 with `curl.exe` | All four exit 0, with the same values |
| README PowerShell 5.1 block | Health, the 8 presets, route 198.22 m, compare −282.77 m |
| Browser (headless Chrome, all 8 presets) | All compute. S1 1,021.66 m (both arms); S2B 1,021.34 m and 738.57 m; S3 1,857.95 m; S5 198.22 m with the lift marker; S6 2,372.93 m. 144 requests, all to `localhost:8000`, with 0 console problems |
| M5 UI audit, main phase (`tests/js/ui_audit_m5.mjs`) against the container | 204 requests, all to `localhost:8000`, with 0 HTTP errors and 0 console problems |
| `docker compose down` | Container and network removed; port 8000 closed; the unrelated `retrievaldb-db-1` still up; temporary clone, venv and browser profile deleted |

## 5. Open items

1. **Reviewer access:** closed. The repository is public and the anonymous recheck passed (section 3).
2. **Demo link (M6-T03):** closed on 2026-12-22. It closed M6-V04 item 15, M6-V08 and traceability rows 18 and 19.
