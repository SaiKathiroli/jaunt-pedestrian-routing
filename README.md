# Jaunt: elevation-aware pedestrian routing

Jaunt routes walkers through two New York City study areas: the High Line and the Brooklyn Bridge. It can follow elevated structures, enter and leave them at mapped access points, and profile the walking surface along the way. One container serves the HTTP API and a local comparison interface (map, elevation profile, segments and navigation cues).

## Run it

Requirements: Docker with Compose v2. Nothing else is needed: no downloads, API keys, `.env` file or Python setup.

```sh
docker compose config
docker compose up --build
```

Open <http://localhost:8000>. The graphs load in the background for about 10–30 seconds. During that time the page shows *Initializing*, then switches to *Ready*, and `docker compose ps` reports `health: starting`, then `healthy`. Stop it with:

```sh
docker compose down
```

The image already contains the pinned OpenStreetMap extracts, terrain caches, structural anchors and fixtures under `/app/data`, plus a local copy of Leaflet 1.9.4 and Chart.js 4.4.9. After the build, the running service makes no external requests. It runs as a non-root user on a read-only filesystem.

## API examples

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

In Windows PowerShell, write `curl.exe` instead of `curl`. Errors use the shape `{"error": {"code", "message", "details"}}`. [API reference](docs/m3-api.md)

## Local development without Docker

```sh
pip install -e ".[dev]"
uvicorn app.api.main:app --host 127.0.0.1 --port 8000
python -m pytest -q
```

Use Python 3.11. Set `JAUNT_DATA_DIR` to read the data from a directory other than `data/`.

## Scope and limits

- **Coverage:** two pinned study areas only. A request outside them returns `outside_coverage`.
- **Static data:** connectors and lifts come from static offline OSM extracts, not live status. A mapped lift does not show that it is operating now.
- **Modelled heights:** heights are estimates from the cited sources (USGS 3DEP terrain, NOAA 2017 lidar deck returns), not field surveys.
- **Brooklyn Bridge gap:** the main promenade, way `375157261`, has no qualified walking-surface heights. It is shown as an uninterpolated gap, and ascent and descent totals for routes across it are incomplete.

## Data and licences

- **Map data:** © OpenStreetMap contributors, available under the Open Database License (ODbL 1.0). <https://www.openstreetmap.org/copyright>. The pinned extracts and their hashes are listed in `data/manifest.json`.
- **Terrain:** USGS 3D Elevation Program (3DEP), 1 m DEM, project NY_CMPG_2013 (public domain).
- **Structural heights:** the 2017 USACE NCMP topobathymetric lidar of New York City, distributed through NOAA Digital Coast (dataset 9306). Only class 17 bridge-deck returns are used.
- **Libraries:** Leaflet 1.9.4 (BSD-2-Clause) and Chart.js 4.4.9 (MIT). Their licence files ship with the image under `app/static/vendor/`, and `app/static/vendor/VERSIONS.json` records their hashes.

[Architecture](docs/architecture.md) · [Interface](docs/m4-frontend.md) · [Deployment evidence](docs/m4-deployment.md)
