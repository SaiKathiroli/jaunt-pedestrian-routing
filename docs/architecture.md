# System architecture specification

This design covers an offline pedestrian-routing prototype for the High Line and Brooklyn Bridge. Both routing modes share one audited pedestrian network per site. The standard mode chooses routes using horizontal distance. The elevation-aware mode adds surface-aware endpoints, vertical effort and a walking-surface profile. This specification is the implementation contract for M2–M4. [Routing engine evaluation](research.md#3-routing-engine-evaluation--integration-analysis), [Site audits](data-audit.md), [Elevation methodology](elevation-methodology.md)

## 1. System and data flow

```mermaid
flowchart LR
    OSM["Pinned OSM and audited access evidence"] --> PRE["Prepare pedestrian graph and surface index"]
    SOURCES["Pinned terrain cache and structural anchors"] --> PRE
    PRE --> GRAPH["Versioned graph and elevation observations"]
    GRAPH --> BASE["Standard 2D snap and distance routing"]
    GRAPH --> AWARE["Surface-aware snap and weighted routing"]
    BASE --> OUT["Profiles, segment labels and cues"]
    AWARE --> OUT
    GRAPH --> OUT
    OUT --> API["FastAPI route, compare, scenarios and health"]
    API --> UI["Local map, profile and cue comparison"]
```

The offline preparation step produces a versioned directed graph, a geometry index and referenced terrain and structural observations. Available structural heights and connector deltas feed costing before search. Enrichment after search uses those same observations on the ordered directed edges. A line on the map carries geometry for display and never creates a graph junction.

The service loads both shipped sites at startup. The build packages the pinned OSM extracts, reviewed access overrides, graph preparation inputs, elevation assets and UI dependencies. Derive the per-site `graph_version` from the versioned build policy and the hashes of the extract, access evidence, elevation inputs and cost configuration. T07's [elevation sample](../data/elevation-samples.json) demonstrates acquisition. M3 supplies the route-wide cache `data/elevation-cache.json` and `data/structural-anchors.json`. Any gap in an otherwise valid cache remains visible in the profile.

## 2. Graph and provenance

Use a NetworkX `MultiDiGraph` per site. Node and edge IDs are strings. Each routable direction has its own keyed edge, direction-specific access and grade. Adjacent OSM references in each way establish topology, and each edge retains its original node order and source way. Preserve parallel edges and edge keys in the solver output. A sequence of node IDs alone is insufficient to identify which parallel path was used. [NetworkX directed multigraph](https://networkx.org/documentation/stable/reference/classes/multidigraph.html)

| Node fields | Type and meaning |
| --- | --- |
| `node_id`, `osm_node_id`, `site` | Stable graph ID, original OSM ID or null for a query-local node, and `high-line` or `brooklyn-bridge`. A verified elevator can split one source node into distinct landing IDs such as `2823300832:ground` and `2823300832:elevated`. |
| `lat`, `lon` | WGS84 decimal degrees. A point elevator can have two distinct node IDs at identical coordinates. |
| `surface_id`, `surface_kind`, `effective_layer` | Local surface identity, `ground`, `elevated`, `below_ground` or `unknown`, and normalized routing layer 0, 1, −1 or null. Separate surface identities can share a normalized layer. |
| `osm_level`, `landing_ref` | Original floor or served-level tags and a stable landing identifier when known. OSM floor numbering and routing-surface category are independent. |
| `ground_z`, `walking_z` | Nullable elevation observations. Each observation carries `elevation_m`, `datum`, `method`, `source_ref` and nullable `range_m` as `[low, high]`. Ground and walking values can differ at the same point. |

| Directed edge fields | Type and meaning |
| --- | --- |
| `edge_id`, `from_node`, `to_node`, `site` | Stable edge identity and ordered endpoints. Derive ordinary IDs from site, OSM way, source node-pair index and direction. Give connectors stable IDs from the source element and ordered landing IDs. |
| `osm_way_id`, `osm_node_ids`, `original_tags`, `name` | Source way or null for a point lift, source node references in traversal order, source tags, and display name or null. Keep the source OSM IDs on synthetic transfers and virtual splits. |
| `geometry_lonlat`, `length_m` | Ordered WGS84 positions and horizontal length in metres, measured consistently in the local metric projection. Point elevators have zero horizontal length and one position. |
| `surface_id`, `surface_kind`, `raw_layer`, `effective_layer`, `layer_evidence` | Source and inferred level information. `layer_evidence` records `explicit`, `propagated`, `audited`, or `unknown` plus the cited witness. Connectors carry both endpoint surfaces and can have null effective layer along their interior. |
| `segment_class`, `connector_id`, `from_surface_id`, `to_surface_id`, `under_structure_id` | Semantic class, nullable physical connector identity, ordered surface identities if applicable, and named overhead structure when evidence supports an underpass. |
| `access`, `step_free_status`, `conditions` | Pedestrian eligibility in this direction, `eligible`, `blocked` or `unknown` for modeled step-free traversal, and the source tags/condition evidence. |
| `incline_raw`, `step_count`, `vertical_delta_m`, `grade_pct` | Original or derived directional values. Delta and grade are null without suitable endpoint heights. A zero-run lift always has null grade. |

Keep the immutable graph and its projected geometry index shared across requests. Use a per-query overlay for split edges and temporary endpoints. Reuse the audits' local planar metre projection for both NYC indexes and lengths. Keep source coordinates in WGS84 and inverse-project virtual endpoints for display. A projected intersection or a nearby line is spatial evidence only. [Shapely spatial index](https://shapely.readthedocs.io/en/stable/strtree.html)

## 3. Routing, classification and cues

### 3.1 Prepare the pedestrian graph

1. **Import and filter.** Validate input hashes, complete way-node references and override IDs. Consider linear footways, pedestrian ways, paths, steps, living streets and walkable local streets, including service, residential, unclassified, tertiary, secondary, and primary roads subject to their pedestrian tags. Block `foot=no`, `foot=private`, `foot=use_sidepath`, motorways, trunks and their links, and the audited Brooklyn Bridge vehicle deck. Honor an explicit walk permission over a generic access restriction where supported. Include a cycleway only with explicit legal foot access. Use separately mapped sidewalks where the carriageway tags require them. An area contributes only through evidenced access connections or a reviewed walkable path through it. Respect foot direction, barriers and mapped crossings. Preserve unsupported conditional access for diagnostics and exclude it when it could change legal entry. Resolve audited access changes only with documented evidence.
2. **Infer surface continuity.** Start from explicit structure tags and reviewed evidence scoped to each corridor. Propagate surface identity only on continuous, compatible named or audited structure edges. Stop at a stair, lift, verified ramp portal, sidewalk, gate or conflicting tag. Preserve raw OSM layer separately. Keep ambiguous transitions unresolved. The normalized layer records stacking, with no fixed conversion to metres.
3. **Verify vertical links.** Identify both interfaces of a stair, ramp or lift. For a point elevator touching supported surfaces, split the source node into landing vertices and create a directed edge for each permitted direct ride between evidenced landings. Gansevoort's mapped elevator area uses its verified entrances. The West 14th Street point is a candidate with both mapped approaches. The isolated West 23rd Street elevator supplies no transfer in the snapshot. Preserve restricted and unresolved access in the audit trail. [High Line access traces](data-audit-high-line-evidence.md#access-traces)
4. **Record underpasses.** Search within 12 m for candidate street/deck overlap. Confirm a crossing or documented passage beneath the identified elevated span, compatible vertical order and no direct junction at the overlap. Split labels at the supported extent without changing connectivity. A nearby parallel street and an elevated covered building passage retain their own classifications. [Verified crossings](data-audit-brooklyn-bridge-evidence.md#projected-crossings)
5. **Apply the optional step-free policy.** On both modes, exclude stairs, raised or rolled kerbs, wheelchair-prohibited links, unresolved vertical transfers and other `blocked` or `unknown` step-free edges. Ordinary on-grade eligible footways can use pedestrian/access evidence when kerb restrictions are absent. A ramp needs a continuous reviewed approach, and a lift needs verified landing access. A missing measured grade or live outage status is exposed as uncertainty. The policy reports modeled step-free connectivity. It makes no accessibility certification.

### 3.2 Snap endpoints and preserve direction

Use one walkable directed graph, one projected candidate index and the same radius schedule. Search eligible edges within 60 m and expand once to 150 m when that endpoint has no eligible candidate. Compute orthogonal projection onto each edge, merge duplicate forward/reverse positions as candidates, and apply the route permissions before ranking. Virtual cuts affect only the selected parent edge and its matching reverse direction when available. In-range projections at endpoints reuse the existing graph node. For two cuts on one directed edge, preserve the intervening arc and its single traversal cost.

| Mode | Endpoint choice |
| --- | --- |
| `standard_2d` | Rank by horizontal edge distance, then stable edge ID and fraction. Surface intent is ignored and reported in `ignored_fields`. Shared-node topology and legal transfers remain in force. |
| `elevation_aware`, explicit `ground` or `elevated` | Filter to that verified surface kind before ranking by distance. Connector interiors are eligible for `auto`, except zero-run lifts which snap only at their landing vertices via adjacent eligible geometry. Explicit hints can match valid connector landings. If there is no compatible candidate, return `no_snap`. |
| `elevation_aware`, `auto` | Apply a 25 m score penalty to non-ground candidates if an eligible ground candidate is within 25 m. Otherwise rank by horizontal distance. Break remaining ties with stable edge identity. The penalty is a heading-independent prototype prior. |

Return each selected edge ID, position, surface kind, effective layer, horizontal distance, nearest eligible ground and elevated distances and ambiguity. Set `vertical_ambiguity_detected` when both types are within 20 m before applying the level hint. A ground choice at an overlap is a default with diagnostics. On Brooklyn Bridge midspan with only the walkable promenade nearby, `auto` remains on that surface. A disconnected pair returns `no_path`. The service does not switch to another surface just to find a route.

### 3.3 Search and cost

Use Dijkstra on nonnegative costs with deterministic outgoing edge order and stable queue tie-breaking. Keep the exact directed edge key for each winning predecessor and use strict improvement when settling zero-cost edges. `standard_2d` minimizes horizontal length on the eligible graph, including physically connected lifts that have zero horizontal length. For `elevation_aware`, cost is `horizontal length × class weight + vertical effort` in equivalent metres. Hard access constraints filter edges before costing.

| Class | `auto` weight | `elevated` weight | `street` weight | Additional effort |
| --- | ---: | ---: | ---: | --- |
| `street`, `underpass` | 1.00 | 1.15 | 1.00 | 0 |
| `elevated-path` | 0.85 | 0.55 | 4.00 | 0 |
| `bridge` | 1.00 | 0.70 | 1.50 | 0 |
| `stairs` | 1.20 | 1.20 | 1.20 | `6.0 × up_m + 2.5 × down_m` |
| `ramp` | 1.05 | 1.05 | 1.05 | `3.0 × up_m + 1.0 × down_m` |
| `elevator` | 0.00 | 0.00 | 0.00 | 45 m equivalent per modeled direct landing-to-landing traversal |

For a supported signed walking-height delta `dz`, `up_m = max(dz, 0)` and `down_m = max(-dz, 0)`. Reverse arcs reverse the sign. Use that penalty only for known connector deltas. For unresolved deltas on legal connectors, use a provisional 12 equivalent metres per unknown stair flight and 4 per unknown ramp run, prorated by horizontal distance over that physical link so subdividing a way does not change its cost. Use an explicit warning when this rule is used. If an unknown zero-length horizontal connector lacks a verified link, leave it unresolved in graph preparation. These coefficients and thresholds are prototype configuration, separate from observed heights and elapsed time. Street and elevated weights are preferences. A short ground trip should usually avoid the cost of climbing onto the deck, and an isolated bridge can remain the only legal crossing.

### 3.4 Assign one elevation-aware segment class

Use the first matching rule, then retain the original OSM tags for audit. The baseline returns OSM highway labels and generic cues while sharing the topology and access rules.

| Order | Class | Evidence required |
| ---: | --- | --- |
| 1 | `elevator` | Verified point or area elevator transfer between modeled landings. |
| 2 | `stairs` | A walkable `highway=steps` flight. A bicycle channel does not make it a step-free ramp. |
| 3 | `ramp` | A verified graded link between surfaces. Use an audited ramp, explicit compatible ramp tags, or a signed incline/grade supporting a known connector. Grade magnitude of 2.5% can support the inference when measured. |
| 4 | `bridge` | Verified walked deck on the bridge corridor. Classify an approach as a ramp only where there is connector evidence. |
| 5 | `elevated-path` | Verified elevated pedestrian path including elevated portions through buildings. Chelsea Market stays in this class. |
| 6 | `underpass` | Ground path through an independently supported passage beneath a named structure, or an audited pedestrian tunnel. |
| 7 | `street` | Ordinary footways, crossings and plazas, and unresolved context for otherwise legal pedestrian edges. Expose unknown surface identity separately. |

### 3.5 Produce profiles and ordered navigation cues

Sample the routed geometry by cumulative horizontal distance at edge endpoints, at all verified transitions and at intervals no larger than 5 m. Use raw ground values for `standard_2d` and the three-case walking model for `elevation_aware`. A lift contributes two distinct successive samples at one distance and a discrete, signed delta when both elevations are known. Record null for missing samples and refrain from interpolating across unresolved gaps. Preserve source, method, datum and uncertainty in the profile. Calculate ascent/descent with the documented ground-only hysteresis and preserve measured connector changes. Leave overall totals null for incomplete profiles and report covered distance and unknown transfers. [Elevation model and fallback policy](elevation-methodology.md#4-three-case-walking-surface-model)

Aggregate contiguous edges into segments by class, normalized name, surface and connector identity, splitting when any changes or a meaningful turn requires a cue. Baseline segments group by original highway class and name. Preserve segment indexes, exact edge sequence and original geometry so profile, segments, map and cues agree. The elevation-aware cue generator advances in route order using previous/current surface and connector state.

| Event | Trigger and output |
| --- | --- |
| `start`, `arrival` | Once at each end. Use the endpoint name and, in elevation-aware mode, supported level context. A zero-distance trip still reports both. |
| `vertical_entry`, `vertical_exit` | Once at the start of each connector that enters or leaves an elevated structure. Use the connector action, verified direction and portal name when known. A transfer between other levels uses `vertical_transfer`. Include a rounded height change only when both landings support it. |
| `sustained_grade` | Fire once per continuous uphill or downhill interval of at least 80 m with supported grade magnitude of at least 2.5%. Unknown samples and point lifts break the interval. Announce it at interval start. |
| `pass_under` | On entering a verified underpass, use the structure name only when supported. |
| `turn` | Turn of at least 40° on a continuous walking surface, using nonzero neighboring legs. Skip a turn cue at the same decision point when a connector cue already describes the action. |

Return cues with distance, order and plain-language text. At the same distance, order cues by underlying edge traversal, then `start`, transfer, underpass, grade, turn and `arrival` for events on the same edge. The local UI shows cues in sequence. Text playback can use available on-device speech. Core API behavior and visual comparison do not depend on a speech service.

## 4. HTTP API contract

Requests and responses use JSON. Locations in requests use named `lat` and `lon`. Public GeoJSON uses [longitude, latitude] positions without a third ordinate. Report NAVD88 heights in the separate profile and feature properties. A segment feature is a `LineString` for a path with horizontal movement or a `Point` for a point lift. All response numbers are finite or explicitly null where indicated below. [RFC 7946 positions and geometry](https://www.rfc-editor.org/rfc/rfc7946#section-3.1.1)

| Method and path | Result |
| --- | --- |
| `POST /api/route` | Runs one route computation and returns `RouteResponse`. |
| `POST /api/compare` | Runs one comparison on an identical graph snapshot and returns two named route outcomes plus a diff. |
| `GET /api/scenarios` | Returns graph-versioned presets with complete request bodies for the route or compare endpoint. |
| `GET /api/health` | Reports readiness, manifest status and per-site version and graph counts. |
| `GET /` | Serves the same-origin, offline-capable comparison interface. |

### 4.1 Route request

```json
{
  "site": "brooklyn-bridge",
  "origin": {"lat": 40.6963927, "lon": -73.9890042},
  "destination": {"lat": 40.6963871, "lon": -73.9887865},
  "mode": "elevation_aware",
  "origin_level": "ground",
  "destination_level": "ground",
  "preference": "auto",
  "step_free": false
}
```

| Field | Accepted values and default |
| --- | --- |
| `site` | Optional `high-line` or `brooklyn-bridge`. Otherwise resolve the common site whose manifest bounds expanded by 150 m contain both endpoints. Multiple matching sites require an explicit site. Endpoints in different sites return `outside_coverage`. |
| `origin`, `destination` | Required objects. Finite latitude from −90 to 90 and longitude from −180 to 180. |
| `mode` | Required `standard_2d` or `elevation_aware`. |
| `origin_level`, `destination_level` | `auto` by default, or `ground` or `elevated`. Independent endpoint fields. The baseline lists explicitly supplied non-default hints in `ignored_fields`. |
| `preference` | `auto` by default, or `street` or `elevated`. The baseline reports a non-default value as ignored and returns null preference. |
| `step_free` | Optional boolean, false by default. Same eligibility filter in both modes. |

### 4.2 Route success

On success return HTTP 200. The example uses the audited Tillary crosswalk geometry. It illustrates a partial profile with the captured origin terrain height and the destination height absent. Version and edge IDs represent the contract.

```json
{
  "site": "brooklyn-bridge",
  "graph_version": "example-graph-v1",
  "mode": "elevation_aware",
  "preference": "auto",
  "step_free": false,
  "ignored_fields": [],
  "summary": {
    "distance_m": 18.36,
    "cost_equiv_m": 18.36,
    "estimated_duration_s": null,
    "total_ascent_m": null,
    "total_descent_m": null,
    "min_elevation_m": 18.91,
    "max_elevation_m": 18.91,
    "profile_complete": false,
    "profile_covered_distance_m": 0,
    "unknown_vertical_transitions_count": 0,
    "elevation_datum": "NAVD88",
    "elevation_model": "structural_fusion_v1",
    "classification_model": "semantic",
    "vertical_transitions_count": 0,
    "uses_elevated_structure": false,
    "segment_class_breakdown_m": {"street": 18.36}
  },
  "snapping_diagnostics": {
    "origin": {
      "requested_level": "ground",
      "snapped_latlon": [40.6963927, -73.9890042],
      "snap_distance_m": 0,
      "selected_edge_id": "brooklyn-bridge:607096788:0:f",
      "surface_kind": "ground",
      "effective_layer": 0,
      "nearest_ground_m": 0,
      "nearest_elevated_m": null,
      "vertical_ambiguity_detected": false
    },
    "destination": {
      "requested_level": "ground",
      "snapped_latlon": [40.6963871, -73.9887865],
      "snap_distance_m": 0,
      "selected_edge_id": "brooklyn-bridge:607096788:2:f",
      "surface_kind": "ground",
      "effective_layer": 0,
      "nearest_ground_m": 0,
      "nearest_elevated_m": null,
      "vertical_ambiguity_detected": false
    }
  },
  "geometry": {
    "type": "FeatureCollection",
    "features": [{
      "type": "Feature",
      "geometry": {
        "type": "LineString",
        "coordinates": [[-73.9890042, 40.6963927], [-73.9889785, 40.696392], [-73.9888607, 40.6963891], [-73.9887865, 40.6963871]]
      },
      "properties": {
        "segment_index": 0,
        "segment_class": "street",
        "name": null,
        "length_m": 18.36,
        "effective_layer": 0,
        "elevation_start_m": 18.91,
        "elevation_end_m": null,
        "grade_pct": null,
        "osm_way_ids": ["607096788"]
      }
    }]
  },
  "elevation_profile": [
    {"distance_m": 0, "segment_index": 0, "elevation_m": 18.91, "ground_dtm_m": 18.91, "grade_pct": null, "confidence": "terrain", "source_ref": "bb_tillary_street", "range_m": null},
    {"distance_m": 18.36, "segment_index": 0, "elevation_m": null, "ground_dtm_m": null, "grade_pct": null, "confidence": "unknown", "source_ref": null, "range_m": null}
  ],
  "segments": [{
    "segment_index": 0,
    "segment_class": "street",
    "name": null,
    "distance_m": 18.36,
    "ascent_m": null,
    "descent_m": null,
    "avg_grade_pct": null,
    "effective_layer": 0,
    "connector_id": null,
    "edge_ids": ["brooklyn-bridge:607096788:0:f", "brooklyn-bridge:607096788:1:f", "brooklyn-bridge:607096788:2:f"]
  }],
  "navigation_cues": [
    {"cue_index": 0, "distance_from_start_m": 0, "cue_type": "start", "segment_class": "street", "elevation_change_m": null, "instruction": "Start at the Tillary Street crossing."},
    {"cue_index": 1, "distance_from_start_m": 18.36, "cue_type": "arrival", "segment_class": "street", "elevation_change_m": null, "instruction": "You have reached the end of the crossing."}
  ],
  "warnings": ["partial_elevation_profile"]
}
```

The example shows the profile endpoints. An implemented nonzero route also emits intermediate samples at the spacing in Section 3.5, including null samples over unsupported intervals.

| Object | Type and completeness rules |
| --- | --- |
| Top-level metadata | Strings for site, graph version and mode. Elevation-aware preference is an enum and baseline preference is null. `ignored_fields` and `warnings` are arrays of stable strings. Warnings include `partial_elevation_profile`, `unknown_connector_cost`, `auto_level_ambiguity` and `step_free_data_limited` when applicable. |
| `summary` | Distances, cost, counts and booleans as shown. `estimated_duration_s` remains null until an explicit time model is applied. Overall ascent and descent are null for incomplete profiles. Extrema are of known samples and null only if none exist. `profile_covered_distance_m` sums supported horizontal intervals, and `unknown_vertical_transitions_count` counts missing transfer deltas. `elevation_datum` is the reference of known output heights or null. `elevation_model` is `terrain_dtm_v1` or `structural_fusion_v1`. `classification_model` is `osm_raw` or `semantic`. Breakdown keys follow that model. |
| `snapping_diagnostics` | Objects for origin and destination. `snapped_latlon` explicitly uses [latitude, longitude]. Distances to absent candidates and unknown effective layer are null. The baseline echoes the supplied hint for diagnostics without using it. |
| `geometry` and `segments` | One feature per segment, ordered by matching zero-based index. `segment_class` is the raw highway value in the baseline or one of the seven semantic classes. `osm_way_ids` lists distinct ordered way sources. Source-only lift transfers can have an empty way list. `segments.edge_ids` lists all directed source edges in traversal order. Null height endpoints, grade, name, layer and connector ID represent unavailable or inapplicable fields. Sum of segment distances equals route distance before presentation rounding. |
| `elevation_profile` | Ordered `distance_m` allowing equal distances for a lift. `segment_index` can be null on a zero-distance route with no traversed edge. `confidence` is `terrain`, `structural_anchor`, `osm_ele`, `connector_inferred`, `bounded_estimate` or `unknown`. An interval-only estimate can carry `range_m` with null point height. Lift grades and any unsupported point heights are null. |
| `navigation_cues` | Ordered objects as shown, using the event names in Section 3.5. The baseline produces start, turn and arrival. Cue indices are zero-based. `elevation_change_m` is nullable. `segment_class` can be null when no segment was traversed. |

### 4.3 Comparisons

```json
{
  "site": "high-line",
  "origin": {"lat": 40.7454371, "lon": -74.0064434},
  "destination": {"lat": 40.7480171, "lon": -74.0046596},
  "origin_level": "ground",
  "destination_level": "ground",
  "step_free": false,
  "comparison_type": "elevated_vs_street"
}
```

The example illustrates request shape. The reviewed, runnable presets and expected outcomes are T09 evidence.

| `comparison_type` | Keys in `routes`, first then second | Variables held constant |
| --- | --- | --- |
| `baseline_vs_elevation_aware` | `baseline` (`standard_2d`) and `elevation_aware` (`elevation_aware` with auto preference) | Coordinates, site data, legal graph, search radius, shared preprocessing and step-free setting. Explicit hints are passed to both modes. The baseline ignores them. |
| `elevated_vs_street` | `elevated` and `street`, both elevation-aware with the named preference | Coordinates, resolved snaps, hints, graph, step-free setting and profile method. Preselect the same compatible endpoints for both preference arms. |

A valid comparison returns HTTP 200 with `site`, `graph_version`, `comparison_type`, `routes` and `diff`. Each named arm is either `{"route": RouteResponse, "error": null}` or `{"route": null, "error": ErrorObject}`. Return null `diff` when either arm fails. Include second-minus-first `distance_delta_m`, `ascent_delta_m` and `max_elevation_delta_m` when comparable data is available. For comparisons of terrain against structural heights, label the profile models. Include `snapping_layer_changed` as an origin/destination map of booleans or null for unknown, `valid_access_connectors_used` as a map keyed by route role with ordered connector ID lists, and `key_differences` as plain-language result strings. Keep absolute geometry/diagnostics in each arm. A result can legitimately have the same route or a partial profile.

### 4.4 Scenarios, health and errors

`GET /api/scenarios` returns `{"scenarios": [...] }`. Each row has `id`, `title`, `description`, `site`, `graph_version`, `endpoint` (`/api/route` or `/api/compare`) and `request` (full JSON body for that endpoint). Report an empty list before presets are loaded. The UI submits the same preset request bodies available to API callers.

`GET /api/health` returns `status` (`ready` or `not_ready`), `manifest_status` (`verified`, `unchecked` or `failed`) and `sites`, a map keyed by site containing `graph_version`, `node_count`, `directed_edge_count` and `elevation_status` (`available`, `partial` or `unavailable`). Use HTTP 200 when both topology graphs and the required asset manifest are ready. Use HTTP 503 during loading or on an invalid required build asset. Unloaded site values may be null.

`ErrorObject` is `{"code": string, "message": string, "details": object}`. A failed single route returns `{"error": ErrorObject}`. Responses avoid stale or synthetic routes.

| HTTP status | Stable code | Details |
| --- | --- | --- |
| 422 | `invalid_request` | Missing or invalid fields, unsupported values, or ambiguous site selection. Return field names where known. |
| 404 | `outside_coverage` | No shared site for both endpoints. |
| 404 | `no_snap` | Origin, destination or both have no compatible candidate within the limit. Identify endpoints, requested levels and final radius. |
| 404 | `no_path` | Eligible snapped positions are disconnected under the request constraints. Include available snap diagnostics. |
| 503 | `graph_unavailable` | The requested graph or required manifest has not loaded. |

When a comparison has per-arm snap or path errors, return their codes inside those outcomes. Reject a whole invalid request, coverage failure or unavailable shared graph with its normal HTTP error status.

## 5. Component boundaries, deployment and limitations

| Planned path | Responsibility |
| --- | --- |
| `app/graph_builder.py`, `app/graph.py` | OSM import, vertical access checks, evidence-bearing graph model and immutable geometry index. |
| `app/router.py`, `app/classifier.py` | Snapping, per-query edge splits, stable directed routing and semantic edge classes. |
| `app/elevation.py`, `app/cues.py` | Offline lookup and surface fusion, profile/totals with gaps, ordered cues. |
| `app/main.py`, `app/api_models.py`, `app/scenarios.py` | FastAPI endpoints, validated schemas and T09 fixtures. |
| `static/`, `Dockerfile`, `docker-compose.yml` | Local UI and one container serving API and static files on port 8000. |
| `data/`, `scripts/`, `tests/` | Versioned real input and evidence, offline preparation commands, unit and scenario checks. |

Target Python 3.11 with FastAPI, Pydantic v2, NetworkX and Shapely, with versions pinned during implementation. Package Leaflet and Chart.js locally with their licenses and serve local corridor GeoJSON for background context. The map can draw the graph and route with no tile server. Display both routes, profile method and gaps, access connectors and cue order. The image build may fetch pinned build dependencies. Once the image is built or loaded, `docker compose up` starts without service credentials, external runtime data requests, a browser CDN, or manual asset downloads. If interactive OpenAPI docs ship, serve their assets locally. Measure cold build, warm graph readiness and route latency in validation. [Docker Compose startup](https://docs.docker.com/reference/cli/docker/compose/up/), [FastAPI local docs assets](https://fastapi.tiangolo.com/how-to/custom-docs-ui-assets/)

**Known limits.** Two pinned network extracts constrain coverage. Current closures and elevator outages need separate sources. The T07 spot checks support local High Line deck heights and a provisional DUMBO candidate. Brooklyn Bridge crown height remains unresolved. Elevation, grade cues and ascent totals can therefore be incomplete even when topology is valid. Horizontal positioning can place ground and elevated candidates at the same location, so explicit level hints coexist with an inspectable auto default. Initial cost parameters express product preferences and need scenario checks before treating them as calibrated behavior.

## 6. Assignment coverage and implementation evidence

| Assignment outcome | Design responsibility and required check |
| --- | --- |
| Travel along elevated structures and enter or leave at legal access points | Shared-node graph, surface-aware snapping and verified transfers. Check West 19th Street and a legal nearby High Line portal, plus Park Row and both Brooklyn exits as applicable. |
| Profile ascents, descents and changes in height | Ground, deck and connector models with provenance, null gaps and zero-run lift deltas. Check raw DTM and walking profile on the same geometry to isolate elevation-source effects. |
| Segment classes and useful vertical announcements | Seven ordered semantic classes and cue state transitions. Check an enclosed elevated passage, stairs, step-free ramps, a lift and a verified underpass. |
| High Line versus the street below | Preference comparison with identical snaps. Separately demonstrate explicit ground and elevated endpoint hints on comparable coordinates. |
| Self-contained Docker, HTTP API and visible comparison | Verify readiness and all four API endpoints and serve the map/profile/cue comparison locally. |
| Real data and reusable routing with meaningful failure analysis | Build both graphs from verified snapshots, exercise the assignment's four to five scenario types and show at least one diagnosed, fixed issue. T09 defines fixtures and expected evidence. |

[ADR-01 engine and integration](decisions/ADR-01.md) · [ADR-02 fair baseline](decisions/ADR-02.md) · [ADR-03 elevation](decisions/ADR-03.md) · [ADR-04 graph and routing](decisions/ADR-04.md) · [ADR-05 API and packaging](decisions/ADR-05.md)
