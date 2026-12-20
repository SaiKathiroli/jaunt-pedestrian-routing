# M3 segments, features, navigation cues and warnings

M3-T04 turns an M2 route and its M3-T03 profile into T08 `segments[]`, GeoJSON features, `navigation_cues[]` and `warnings`. It reads the route, the shared graph and the profile, and writes to none of them. The rules follow [architecture §3.4–3.5](architecture.md#34-assign-one-elevation-aware-segment-class) and the [M3 contract lock](m3-contract-lock.md). [Classifier](../app/classification/segments.py) · [Turns](../app/navigation/turns.py) · [Cues and warnings](../app/navigation/cues.py)

## 1. Classification and grouping

| Model | `classification_model` | `segment_class` |
| --- | --- | --- |
| `standard_2d` | `osm_raw` | The source way's OSM `highway` value, such as `footway`, `steps`, `residential` or `secondary`. A point lift reports its node's `elevator`. |
| `elevation_aware` | `semantic` | The M2 seven-class ladder already on each traversed edge (§3.4). Every edge of a resolved connector, including the flat landings between flights, takes the connector's type. One staircase therefore stays one `stairs` segment. Unknown surfaces are listed in `unknown_surface_edge_ids`, never as an eighth class. |

Segments split where any of the following changes:

- class;
- normalized name (case and whitespace insensitive);
- surface kind;
- effective layer;
- `surface_id`;
- connector identity.

They also split at every turn that gets a cue. The baseline groups by raw highway value and name. A point lift is always its own zero-length segment, with a GeoJSON `Point` and a null grade. Other segments are `LineString`s of the traversed geometry without a third ordinate.

Segment and feature heights come from `summarize_profile_slice` on the remapped profile. A segment that shares a boundary with a point lift takes only the samples on its own side. Across all 14 fixture arms, segment distances and `segment_class_breakdown_m` each sum to the route distance, and the concatenated `edge_ids` reproduce the route trace.

Other summary fields:

- `uses_elevated_structure` is true when any traversed edge is on an elevated surface.
- `vertical_transitions_count` counts the physical connector runs in the profile.

## 2. Cues

| Cue | Rule |
| --- | --- |
| `start`, `arrival` | Once each, at 0 and at the route distance. The aware model adds level context only from the segment's verified surface: street level, the High Line, the Brooklyn Bridge promenade, the elevated walkway or the lower-level walkway. |
| `vertical_entry` / `vertical_exit` / `vertical_transfer` | At the start of each connector segment. Entry means the surface before is not elevated and the surface after is. Exit is the reverse. Anything else is a transfer. If the route starts or ends on the connector, the landing state stands in for the missing neighbour. `segment_class` is the connector type (`stairs`, `ramp` or `elevator`), and the first entry's class is the G1 `vertical_entry_action`. The height change is the M3-T03 delta rounded to 0.1 m. It is null, and never spoken, when either landing is unknown. |
| `pass_under` | On entering a verified `underpass` segment. A structure is named only from the edge's `under_structure_id`. Same-structure underpasses within 20 m are announced once. |
| `sustained_grade` | Once per run of known samples of at least **80 m** in which every step is at least **2.5%** in one direction. A null sample, a lift step or a discontinuity ends the run, so no grade is ever claimed across a Tier 4 span. A grade cue at the same distance as a connector cue is dropped. |
| `turn` | A joint between two non-connector edges whose 10 m legs differ by at least **40°**. A joint within 10 m of a connector belongs to the connector cue. Within 15 m only the sharpest turn is kept. Wording: bear below 60°, turn up to 135°, sharp beyond. The target name is added when known ("to stay on" when unchanged). |

At one distance, cues follow traversal order, then `start`, transfer, underpass, grade, turn and `arrival` (§3.5).

**Connector names** come only from the traversed connector's audited `near_street` (for example West 18th Street, West 26th Street, Washington and Prospect streets, and Tillary and Adams streets). They never come from the destination.

**Disclosures** from [contract lock §5](m3-contract-lock.md#5-fixture-staging) are carried in cue text, because T08 has no notes field:

- a closure sentence in the connector's audited evidence, such as the West 26th Street reconstruction closure;
- the M2 lift availability note;
- the static step-free caveat on lifts and ramps in step-free routes;
- "The height change here is unknown" on an unknown connector;
- an unavailable-heights note on the last cue before a Tier 4 span.

## 3. Warnings

Codes come only from the locked T08 enum and appear in its order:

| Code | Trigger |
| --- | --- |
| `partial_elevation_profile` | M3-T03 profile incomplete |
| `unknown_connector_cost` | An unknown connector delta in the fusion model |
| `auto_level_ambiguity` | An endpoint requested with `auto` whose snap reported vertical ambiguity |
| `step_free_data_limited` | `step_free` requested |

## 4. Fixture results (elevation-aware)

| Fixture | Segments | Cues and warnings |
| --- | --- | --- |
| S1 | 3 `elevated-path` (68 edges), Chelsea Market included | start on the High Line, 2 turns, arrival. `partial_elevation_profile` (deck lidar gap). |
| S2A | underpass, street, underpass, stairs, elevated-path | `vertical_entry` stairs at 399.0 m, +8.2 m, West 23rd Street (M4-C01) |
| S2B elevated | approach, stairs, deck, stairs, ground | `vertical_entry` West 18th Street +8.7 m, then `vertical_exit` West 26th Street with the closure note and an unknown height (M4-C02). No West 28th. |
| S2B street | underpass, street | `pass_under` the High Line. No vertical cues. |
| S3 | street, ramp, bridge, stairs (6 DUMBO ways), street, underpass | ramp `vertical_entry` +1.2 m. Grade cues only on supported side spans, plus the unavailable-heights note. `vertical_exit` DUMBO stairs −1.6 m (M4-C03). |
| S4A, S4B | street only | start, turns, arrival. No proximity underpass. |
| S5 | lower walkway, point `elevator`, elevated-path | `vertical_entry` elevator with null height, lift-availability and step-free notes (M4-C04, M4-C05). Warnings: partial, `unknown_connector_cost`, `step_free_data_limited`. |
| S6 | street, ramp, bridge, Tillary ramp, street | ramp entry +1.2 m, Tillary `vertical_exit` −5.4 m. Warnings: partial, `step_free_data_limited`. |

The M4 cue checks are unit-tested here and stay staged for M4 acceptance through the API.

## 5. Choices that differ from the task brief

The repository contract takes precedence over the brief in each case:

- turn threshold 40° (brief: 35°);
- sustained grade 80 m at 2.5% (brief: 50 m at 3%);
- turns only by angle, with no extra "continue onto" name-change cues;
- an unnamed edge is a name change for grouping (§3.5 splits on normalized name);
- the baseline also suppresses turns at connector joints, so a switchback staircase does not become a run of turn cues.
