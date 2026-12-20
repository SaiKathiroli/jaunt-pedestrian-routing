#!/usr/bin/env python3
"""Capture USGS terrain samples at audited NYC pedestrian features."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from osm_audit import read_osm

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
EPQS_URL = "https://epqs.nationalmap.gov/v1/json"
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class Sample:
    id: str
    site: str
    label: str
    surface_at_route: str
    lat: float
    lon: float
    osm_refs: tuple[str, ...]


def sample_points(manifest):
    high = "high-line"
    bridge = "brooklyn-bridge"
    high_audit = json.loads((DATA / "audit-high-line.json").read_text(encoding="utf-8"))
    bridge_audit = json.loads((DATA / "audit-brooklyn-bridge.json").read_text(encoding="utf-8"))
    paths = {site: ROOT / manifest[site]["file"] for site in (high, bridge)}
    audit_digests = {high: high_audit["source"]["sha256"], bridge: bridge_audit["input_sha256"]}
    for site, path in paths.items():
        if sha256(path.read_bytes()).hexdigest() != manifest[site]["sha256"] or (
            audit_digests[site] != manifest[site]["sha256"]
        ):
            raise ValueError(f"{site} extract, manifest and audit must refer to the same snapshot")
    high_nodes, _, _, _ = read_osm(paths[high])
    bridge_nodes, _, bridge_ways, _ = read_osm(paths[bridge])

    def high_crossing(street, deck_way):
        row = next(row for row in high_audit["crossings"]
                   if row["street"] == street and row["deck_way"] == deck_way)
        return (*row["lat_lon"], (f"way/{deck_way}", f"way/{row['street_way']}"))

    portals = {entry["key"]: entry["trace"] for entry in bridge_audit["portals"]}
    pearl = next(row for row in bridge_audit["crossings"] if row["street"] == "Pearl Street")
    span = bridge_audit["span_witness"]["promenade_way"]
    midspan_node = 1390643953
    if midspan_node not in bridge_ways[span].nodes:
        raise ValueError("The selected midspan sample is no longer on the audited wooden span")
    centre = portals["centre_street"]["start_node"]
    dumbo_street, dumbo_deck = (portals["dumbo"][key] for key in ("start_node", "end_node"))
    tillary_street, tillary_landing = (portals["tillary"][key] for key in ("start_node", "end_node"))
    return [
        Sample("hl_gansevoort_street", high, "Gansevoort Street stair approach", "ground",
               *high_nodes[8262308738], ("node/8262308738", "way/888695585")),
        Sample("hl_w19_crossing", high, "West 19th Street under the viaduct", "elevated-path",
               *high_crossing("West 19th Street", 350563861)),
        Sample("hl_w23_crossing", high, "West 23rd Street under the viaduct", "elevated-path",
               *high_crossing("West 23rd Street", 350563861)),
        Sample("hl_w30_crossing", high, "West 30th Street under the park", "elevated-path",
               *high_crossing("West 30th Street", 1239197097)),
        Sample("hl_w34_street", high, "West 34th Street outside the northern gate", "ground",
               *high_nodes[11511554789], ("node/11511554789", "way/1239156642")),
        Sample("bb_centre_street", bridge, "Centre Street sidewalk anchor", "ground",
               *bridge_nodes[centre], (f"node/{centre}", "way/779745482")),
        Sample("bb_pearl_crossing", bridge, "Pearl Street under the Manhattan approach", "elevated-path",
               *pearl["lat_lon"], (f"way/{pearl['promenade_way']}", f"way/{pearl['street_way']}")),
        Sample("bb_midspan", bridge, "Wooden promenade near midspan over the East River", "bridge",
               *bridge_nodes[midspan_node], (f"node/{midspan_node}", f"way/{span}")),
        Sample("bb_dumbo_street", bridge, "DUMBO stairway at Washington and Prospect streets", "ground",
               *bridge_nodes[dumbo_street], (f"node/{dumbo_street}",)),
        Sample("bb_dumbo_deck", bridge, "Promenade at the upper DUMBO stair connection", "elevated-path",
               *bridge_nodes[dumbo_deck], (f"node/{dumbo_deck}",)),
        Sample("bb_tillary_street", bridge, "Tillary and Adams street-side kerb", "ground",
               *bridge_nodes[tillary_street], (f"node/{tillary_street}",)),
        Sample("bb_tillary_landing", bridge, "Tillary and Adams at the foot of the ramp", "ground",
               *bridge_nodes[tillary_landing], (f"node/{tillary_landing}",)),
    ]


def fetch_json(request):
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as response:
                return json.load(response)
        except HTTPError as exc:
            if exc.code not in RETRYABLE_STATUS or attempt == 2:
                raise
            retry_after = exc.headers.get("Retry-After", "")
            delay = min(30, int(retry_after)) if retry_after.isdecimal() else 2 ** attempt
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
            delay = 2 ** attempt
        time.sleep(delay)


def query_sample(sample):
    params = urlencode({
        "x": sample.lon, "y": sample.lat, "wkid": 4326, "units": "Meters", "includeDate": "true",
    })
    request = Request(f"{EPQS_URL}?{params}", headers={"User-Agent": "Jaunt-T07-Elevation-Samples/1.0"})
    try:
        payload = fetch_json(request)
        value = float(payload["value"])
        resolution = float(payload["resolution"])
        location = payload["location"]
        if (not math.isfinite(value) or value <= -9999 or not math.isfinite(resolution) or resolution <= 0
                or not math.isclose(float(location["x"]), sample.lon, abs_tol=1e-7, rel_tol=0)
                or not math.isclose(float(location["y"]), sample.lat, abs_tol=1e-7, rel_tol=0)):
            raise ValueError("missing terrain value, invalid resolution or mismatched location")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"EPQS sample {sample.id} failed: {exc}") from exc
    return {
        **asdict(sample),
        "request_url": request.full_url,
        "terrain_elevation_m": value,
        "source_resolution_m": resolution,
        "epqs_response": payload,
    }


def main():
    started = datetime.now(timezone.utc)
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))["datasets"]
    points = sample_points(manifest)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(query_sample, points))
    report = {
        "service": EPQS_URL,
        "product": "USGS 3DEP dynamic elevation service, best available DEM at each point",
        "request_horizontal_crs": "EPSG:4326",
        "elevation_units": "metres",
        "vertical_reference": "NAVD88 expected for these USGS NYC samples, not returned by EPQS",
        "retrieval_started_at_utc": started.isoformat(timespec="seconds"),
        "osm_extracts": {site: {key: info[key] for key in ("file", "sha256", "osm_base_timestamp")}
                         for site, info in manifest.items()},
        "samples": results,
    }
    output = DATA / "elevation-samples.json"
    # Publish only when the whole batch has returned usable observations.
    temp_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=DATA, delete=False) as handle:
            temp_path = Path(handle.name)
            json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
            handle.write("\n")
        temp_path.replace(output)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    for sample in results:
        print(f"{sample['id']:<24} {sample['terrain_elevation_m']:>7.2f} m "
              f"(grid {sample['source_resolution_m']:g} m)")
    print(f"Saved {len(results)} samples to {output.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
