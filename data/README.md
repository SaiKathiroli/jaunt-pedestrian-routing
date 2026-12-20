# NYC OpenStreetMap extracts

The committed XML snapshots cover the High Line and Brooklyn Bridge, including their approaches and nearby streets. The manifest records the source endpoint, OSM snapshot time, query, bounding boxes, counts, and exact file hashes. [Manifest](manifest.json)

| Extract | Requested bounds (south, west, north, east) |
| --- | --- |
| `high-line.osm` | `40.7365, -74.0120, 40.7585, -73.9935` |
| `brooklyn-bridge.osm` | `40.6930, -74.0100, 40.7160, -73.9830` |

From the repository root, use Python 3.10 or newer. The default command checks the committed files and the manifest offline. A refresh queries public Overpass instances in sequence and validates both responses before replacing the snapshots.

```sh
python scripts/acquire_data.py
python scripts/acquire_data.py --force
```

The Overpass query fetches local highway and structure ways, adds their referenced nodes, and keeps element tags with `out body`. Selected parent relations provide context and may reference members outside the extract. Every included way must have all of its nodes. Complete ways can extend beyond the requested box. Each landmark check finds a candidate pedestrian way vertex within 150 metres of an approximate coordinate. This checks network presence near the scenarios. Entrance connectivity and access still require a site audit. [Overpass QL reference](https://wiki.openstreetmap.org/wiki/Overpass_API/Overpass_QL)

## Geofabrik fallback

If the Overpass instances are unavailable, download one New York State PBF from Geofabrik and clip both boxes with Osmium’s `complete_ways` strategy. Use the exact source URL and the replication timestamp from that PBF when importing. This regional snapshot includes additional OSM features and may be larger than the Overpass extracts. [Geofabrik New York downloads](https://download.geofabrik.de/north-america/us/new-york/), [Osmium extract reference](https://docs.osmcode.org/osmium/latest/osmium-extract.html), [Osmium fileinfo reference](https://docs.osmcode.org/osmium/latest/osmium-fileinfo.html)

```sh
mkdir -p work/osm-import
curl -fL -w '%{url_effective}\n' \
  https://download.geofabrik.de/north-america/us/new-york-latest.osm.pbf \
  -o work/osm-import/new-york.osm.pbf

osmium extract -s complete_ways -b -74.0120,40.7365,-73.9935,40.7585 \
  work/osm-import/new-york.osm.pbf -o work/osm-import/high-line.osm
osmium extract -s complete_ways -b -74.0100,40.6930,-73.9830,40.7160 \
  work/osm-import/new-york.osm.pbf -o work/osm-import/brooklyn-bridge.osm
osmium fileinfo -g header.option.osmosis_replication_timestamp work/osm-import/new-york.osm.pbf

python scripts/acquire_data.py --import-dir work/osm-import \
  --source-url '<effective URL printed by curl>' \
  --source-timestamp '<replication timestamp printed by osmium>'
```

Data © OpenStreetMap contributors, licensed under the Open Database License 1.0. [OpenStreetMap copyright and licence](https://www.openstreetmap.org/copyright)
