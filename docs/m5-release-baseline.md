# M5 release baseline (M5-T01, M5-V01)

Milestone 5 starts from the verified M4 exit. Any later M5 change is traced against this record. Recorded 2026-12-21. Rating: **PASS**.

## Starting identity

| Item | Value | Check |
| --- | --- | --- |
| Starting verified runtime commit | `f893b8a0540e1e1de7d7ce29d39c27655d4e428d` | `git rev-parse HEAD`, which equals `origin/main` |
| Working tree | Clean | `git status --porcelain` is empty |
| M4 report's 9 uncommitted paths | All in `f893b8a` | The M4 run recorded `4c716d4` plus 9 paths; each one is in `git show --name-only f893b8a` |
| Tracked runtime files | Complete | `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `constraints.txt`, `pyproject.toml` and `README.md` are tracked; `git ls-files --others` lists nothing under `app/` or `data/` |
| Docker tree digest | `0312e3d7444148303df49cb6b46b21d171b9221a0a9b5283d885666cbf51b624` | Equals the last live Docker run in [the deployment record](m4-deployment.md). Any M5 change under `app/` or `data/`, or to the build files, changes it and needs a new live Docker check (M5-T04). |

This record names the commit M5 started from. It never names the commit that adds it.

## Assets, against their pinned references

| File | SHA-256 (prefix) | Reference | Result |
| --- | --- | --- | --- |
| `data/high-line.osm` | `ce826cad926f` | `data/manifest.json` | Match |
| `data/brooklyn-bridge.osm` | `c999da61c25c` | `data/manifest.json` | Match |
| `data/terrain-cache-high-line.json` | `e2de6e41b4d1` | `data/terrain-cache-report.json` | Match |
| `data/terrain-cache-brooklyn-bridge.json` | `c34208b791a5` | `data/terrain-cache-report.json` | Match |
| `data/structural-anchors.json` | `25cad0152890` | M3 provenance lock | Match |
| `data/scenarios-fixtures.json` | `14d41b4b0f4e` | M3 provenance lock | Match |
| `data/manifest.json` | `8d1ac1e2c54d` | M3 provenance lock | Match |
| `data/elevation-samples.json` | `8e27d49dcdc0` | M3 provenance lock | Match |

## Graphs, presets and expected outputs

A live `uvicorn app.api.main:app` run returned 200 `ready` / `verified`, with both sites `elevation_status: available`:

| Site | Graph version | Nodes | Directed edges |
| --- | --- | ---: | ---: |
| high-line | `88b520b2ebd0c36962321d1361de55a19a6a1bc25788d95c351063996fe48aee` | 6,737 | 15,885 |
| brooklyn-bridge | `4628016fc082137d14d16ceddf6bac15c583f9097f241923db17c5a5c31b5f8d` | 15,920 | 35,447 |

`/api/scenarios` lists 8 presets, S1 to S6, on those two graph versions.

The expected-outputs baseline is the 45 staged assertions in `data/scenarios-fixtures.json` (schema 1.0):

| Stage | Assertions | Status at the start of M5 |
| --- | ---: | --- |
| M2 routing | 35 | All pass |
| M3 elevation | 5 | All pass: 11.309, 1.715, −1.620, null, null |
| M4 cues | 5 | All pass: M4-C01 to M4-C05, on API and DOM |

Any change-controlled update to elevations or access is diffed against these.

## Preserved evidence

These six reports are historical evidence. `git diff HEAD` is empty for all of them.

| Report | SHA-256 |
| --- | --- |
| `data/m2-validation-results.json` | `467d050dbb1ae5655bfcf12c93d8754bd12632f51eb1016d37cb0a69442dc0f7` |
| `docs/m2-validation-results.md` | `f0ec0f67b0ee693453a9a89399f8f189d88d754d89a3f67345d51056ce1beb0f` |
| `data/m3-validation-results.json` | `34798f85ffcc37d979edfbad9e29eebf300299b22bcb78bbb8c67cd19a0271b0` |
| `docs/m3-validation-results.md` | `7dc78d562c281f9104f2db63eab8c2b6ad951ab55c66fecd6c1d05ba3506e419` |
| `data/m4-validation-results.json` | `88785e45f1da2e1871734e69a47116a6bfae2d49ea9df8ab12e20749aafce992` |
| `docs/m4-validation-results.md` | `72f2b1ef0ad411a9e478ae2070908e95de3c25182eafb0ee9a90cebcb41cc58c` |

M5-T01 changes no runtime file, so the plain suite and the Docker tree digest stay as recorded above.
