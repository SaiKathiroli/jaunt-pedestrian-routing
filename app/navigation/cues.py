"""Ordered, plain-language navigation cues (architecture §3.5) and T08 route warnings.

The baseline emits `start`, `turn` and `arrival`. The elevation-aware engine also announces each
connector that enters or leaves an elevated structure, other level transfers, verified underpasses
and sustained grades. Connector names come from the traversed connector's audited record, never
from the destination. A height change is spoken only when both landings are known.
"""

import re

from pydantic import NonNegativeInt

from app.classification.segments import RouteSegment, SegmentedRoute
from app.elevation.statistics import ElevationStatistics
from app.graph.builder import PedestrianGraph
from app.graph.traversal import landing_surface
from app.models import LevelHint, RouteResult, RoutingMode, SegmentClass, SurfaceKind
from app.models.common import Distance, Model, NonEmptyString

SUSTAINED_GRADE_PCT = 2.5
SUSTAINED_LENGTH_M = 80.0
UNDERPASS_COALESCE_M = 20.0
CUE_TYPES = ("start", "arrival", "vertical_entry", "vertical_exit", "vertical_transfer", "sustained_grade",
             "pass_under", "turn")
WARNING_ORDER = ("partial_elevation_profile", "unknown_connector_cost", "auto_level_ambiguity", "step_free_data_limited")
_TYPE_RANK = {"start": 0, "vertical_entry": 1, "vertical_exit": 1, "vertical_transfer": 1, "pass_under": 2,
              "sustained_grade": 3, "turn": 4, "arrival": 5}
_ELEVATED = {SegmentClass.ELEVATED_PATH.value, SegmentClass.BRIDGE.value}
_CONNECTORS = {SegmentClass.STAIRS.value, SegmentClass.RAMP.value, SegmentClass.ELEVATOR.value}
_STRUCTURES = {"high-line:deck": "the High Line", "brooklyn-bridge:deck": "the Brooklyn Bridge promenade"}
_UNDER = {"high-line:deck": "the High Line", "brooklyn-bridge:deck": "the Brooklyn Bridge"}
_DISCLOSURE = re.compile(r"[^.]*\b(closure|closed|reconstruction|restricted)\b[^.]*\.", re.IGNORECASE)


class NavigationCue(Model):
    cue_index: NonNegativeInt
    distance_from_start_m: Distance
    cue_type: NonEmptyString
    segment_class: NonEmptyString | None
    elevation_change_m: float | None
    instruction: NonEmptyString
    edge_index: NonNegativeInt | None = None

    def to_public(self) -> dict:
        return {
            "cue_index": self.cue_index, "distance_from_start_m": round(self.distance_from_start_m, 2),
            "cue_type": self.cue_type, "segment_class": self.segment_class,
            "elevation_change_m": self.elevation_change_m, "instruction": self.instruction,
        }


# ---------------------------------------------------------------------------- wording

def _place(segment: RouteSegment | None, aware: bool) -> str:
    """Where a walker is on a segment, with level context only in the aware model."""
    if segment is None:
        return ""
    name = f" on {segment.name}" if segment.name else ""
    if not aware:
        return name
    if segment.segment_class in _ELEVATED:
        structure = _STRUCTURES.get(segment.corridor_id or "")
        if structure:
            return f" on {structure}"
        return " on the bridge" if segment.segment_class == SegmentClass.BRIDGE else " on the elevated walkway"
    if segment.surface_kind == SurfaceKind.BELOW_GROUND:
        return " on the lower-level walkway" + (f" along {segment.name}" if segment.name else "")
    if segment.surface_kind == SurfaceKind.GROUND:
        return f" at street level{name}"
    return name


def _structure(segment: RouteSegment | None) -> str:
    if segment is None:
        return "the elevated level"
    if segment.segment_class in _ELEVATED:
        return _STRUCTURES.get(segment.corridor_id or "") or (
            "the bridge" if segment.segment_class == SegmentClass.BRIDGE else "the elevated walkway")
    return "street level" if segment.surface_kind == SurfaceKind.GROUND else "the next level"


def _height(change: float | None, verb_up: str = "climbing", verb_down: str = "descending") -> str:
    if change is None or abs(change) < 0.05:
        return ""
    return f", {verb_up if change > 0 else verb_down} about {abs(change):.1f} m"


def _turn_words(angle: float) -> str:
    side = "left" if angle > 0 else "right"
    magnitude = abs(angle)
    if magnitude < 60:
        return f"Bear {side}"
    if magnitude > 135:
        return f"Make a sharp {side}"
    return f"Turn {side}"


# ---------------------------------------------------------------------------- events

def _is_elevated(segment: RouteSegment | None) -> bool | None:
    if segment is None:
        return None
    if segment.segment_class in _ELEVATED or segment.surface_kind == SurfaceKind.ELEVATED:
        return True
    return False


def _connector_cue(route: RouteResult, graph: PedestrianGraph, routed: SegmentedRoute, index: int) -> dict:
    segments = routed.segments
    segment = segments[index]
    before = segments[index - 1] if index > 0 else None
    after = segments[index + 1] if index + 1 < len(segments) else None
    connector = graph.connectors.get(segment.connector_id) if segment.connector_id else None
    first, last = route.edges[segment.edge_indexes[0]], route.edges[segment.edge_indexes[-1]]
    start_state = landing_surface(connector, first.from_node) if connector else None
    end_state = landing_surface(connector, last.to_node) if connector else None
    lower = _is_elevated(before) if before is not None else (start_state == SurfaceKind.ELEVATED if start_state else None)
    upper = _is_elevated(after) if after is not None else (end_state == SurfaceKind.ELEVATED if end_state else None)
    if lower is False and upper is True:
        cue_type = "vertical_entry"
    elif lower is True and upper is False:
        cue_type = "vertical_exit"
    else:
        cue_type = "vertical_transfer"
    transition = next((t for t in routed.profile.connector_transitions if t.edge_indexes[0] == segment.edge_indexes[0]), None)
    change = None
    if transition is not None and transition.elevation_delta_m is not None:
        change = round(transition.elevation_delta_m, 1)
    if change is not None and abs(change) >= 0.05:
        upward = change > 0
    elif start_state is not None and end_state is not None and start_state != end_state:
        upward = end_state == SurfaceKind.ELEVATED
    else:
        upward = cue_type == "vertical_entry" if cue_type != "vertical_transfer" else None
    direction = "" if upward is None else (" up" if upward else " down")
    if cue_type == "vertical_entry":
        target = f" to {_structure(after)}"
    elif cue_type == "vertical_exit":
        target = " to street level" if after is None or after.surface_kind == SurfaceKind.GROUND else f" to {_structure(after)}"
    else:
        target = f" to {_structure(after)}" if after is not None else ""
    portal = ""
    if connector is not None and connector.near_street:
        label = connector.near_street
        portal = f" via the {label}" if re.search(r"approach|plaza", label, re.IGNORECASE) else f" at {label}"
    action = {"elevator": "Take the elevator", "stairs": "Take the stairs", "ramp": "Follow the ramp"}[segment.segment_class]
    text = f"{action}{direction}{target}{portal}{_height(change)}."
    notes = []
    if connector is not None:
        notes.extend(m.group(0).strip() for m in _DISCLOSURE.finditer(connector.evidence_note))
    if segment.segment_class == SegmentClass.ELEVATOR:
        notes.extend(n for n in route.diagnostics.unresolved_notes if "lift" in n.lower() or "elevator" in n.lower())
    if route.step_free and segment.segment_class in {SegmentClass.ELEVATOR, SegmentClass.RAMP}:
        notes.append("This step-free link is mapped connectivity, not a check of live operation or wheelchair compliance.")
    if change is None and transition is not None:
        notes.append("The height change here is unknown.")
    instruction = " ".join([text, *dict.fromkeys(notes)])
    return {"cue_type": cue_type, "distance": segment.start_distance_m, "segment_class": segment.segment_class,
            "change": change, "instruction": instruction, "edge": segment.edge_indexes[0]}


def _grade_cues(routed: SegmentedRoute) -> list[dict]:
    """Continuous supported intervals of at least 80 m whose every step is at least 2.5% one way."""
    samples = routed.profile.samples
    cues, run = [], []

    def flush():
        if run and run[-1][1] - run[0][0] >= SUSTAINED_LENGTH_M:
            start_d, end_d, h0, h1, edge = run[0][0], run[-1][1], run[0][2], run[-1][3], run[0][4]
            change = round(h1 - h0, 1)
            grade = 100 * (h1 - h0) / (end_d - start_d)
            segment = routed.segment_for_edge(edge)
            direction = "uphill" if change > 0 else "downhill"
            cues.append({"cue_type": "sustained_grade", "distance": start_d, "segment_class": segment.segment_class,
                         "change": change, "edge": edge,
                         "instruction": f"Continue {direction} for about {end_d - start_d:.0f} m "
                                        f"(about {abs(grade):.0f}% grade)."})
        run.clear()

    for low, high in zip(samples, samples[1:]):
        step = high.distance_m - low.distance_m
        if (low.elevation_m is None or high.elevation_m is None or step <= 1e-6 or high.step == "lift_exit"
                or high.step == "discontinuity"):
            flush()
            continue
        grade = 100 * (high.elevation_m - low.elevation_m) / step
        sign = 1 if grade >= SUSTAINED_GRADE_PCT else -1 if grade <= -SUSTAINED_GRADE_PCT else 0
        if sign == 0 or (run and run[-1][5] != sign):
            flush()
        if sign:
            run.append((low.distance_m, high.distance_m, low.elevation_m, high.elevation_m, low.edge_index, sign))
    flush()
    return cues


def build_cues(route: RouteResult, graph: PedestrianGraph, routed: SegmentedRoute,
               statistics: ElevationStatistics | None = None) -> tuple[NavigationCue, ...]:
    aware = route.mode == RoutingMode.ELEVATION_AWARE
    segments = routed.segments
    first = segments[0] if segments else None
    last = segments[-1] if segments else None
    snap = route.diagnostics.origin_snap
    fallback = None
    if not segments and snap is not None and snap.selected_edge_id in graph.edges:
        parent = graph.edges[snap.selected_edge_id]
        fallback = parent.segment_class.value if aware else parent.original_tags.get("highway")
    events = [{"cue_type": "start", "distance": 0.0, "segment_class": first.segment_class if first else fallback,
               "change": None, "edge": 0 if first else None,
               "instruction": f"Start{_place(first, aware) or ' walking'}."}]
    if aware:
        for k, segment in enumerate(segments):
            if segment.segment_class in _CONNECTORS:
                events.append(_connector_cue(route, graph, routed, k))
        last_under = None
        for segment in segments:
            if segment.segment_class != SegmentClass.UNDERPASS:
                continue
            if last_under is not None and segment.start_distance_m - last_under.end_distance_m < UNDERPASS_COALESCE_M \
                    and segment.under_structure_id == last_under.under_structure_id:
                last_under = segment
                continue
            under = _UNDER.get(segment.under_structure_id or "")
            text = f"Pass under {under}." if under else "Continue through the underpass."
            events.append({"cue_type": "pass_under", "distance": segment.start_distance_m, "segment_class": "underpass",
                           "change": None, "instruction": text, "edge": segment.edge_indexes[0]})
            last_under = segment
        vertical = {e["distance"] for e in events if e["cue_type"].startswith("vertical")}
        events.extend(c for c in _grade_cues(routed) if all(abs(c["distance"] - d) > 1e-6 for d in vertical))
    for turn in routed.turn_points:
        target = routed.segment_for_edge(turn.edge_index)
        previous = segments[target.segment_index - 1] if target.segment_index else None
        same = previous is not None and target.name and (previous.name or "").casefold() == target.name.casefold()
        onto = (f" to stay on {target.name}" if same else f" onto {target.name}") if target.name else ""
        events.append({"cue_type": "turn", "distance": turn.distance_m, "segment_class": target.segment_class,
                       "change": None, "instruction": f"{_turn_words(turn.angle_deg)}{onto}.", "edge": turn.edge_index})
    events.append({"cue_type": "arrival", "distance": route.physical_distance_m,
                   "segment_class": last.segment_class if last else fallback, "change": None,
                   "edge": last.edge_indexes[-1] if last else None,
                   "instruction": f"Arrive at your destination{_place(last, aware)}."})
    if aware and statistics is not None:
        _attach_span_disclosures(events, routed, statistics)
    events.sort(key=lambda e: ({"start": 0, "arrival": 2}.get(e["cue_type"], 1), e["distance"],
                               -1 if e["edge"] is None else e["edge"], _TYPE_RANK[e["cue_type"]]))
    return tuple(NavigationCue(
        cue_index=i, distance_from_start_m=e["distance"], cue_type=e["cue_type"], segment_class=e["segment_class"],
        elevation_change_m=e["change"], instruction=e["instruction"], edge_index=e["edge"],
    ) for i, e in enumerate(events))


def _attach_span_disclosures(events: list[dict], routed: SegmentedRoute, statistics: ElevationStatistics) -> None:
    """Tell the walker before an unsupported structural span that its heights are unknown."""
    for interval in statistics.unknown_intervals:
        if not interval.reason or "tier4" not in interval.reason:
            continue
        earlier = [e for e in events if e["distance"] <= interval.start_distance_m and e["cue_type"] != "arrival"]
        cue = max(earlier, key=lambda e: (e["distance"], _TYPE_RANK[e["cue_type"]]))
        segment = next((s for s in routed.segments
                        if s.start_distance_m - 1e-6 <= interval.start_distance_m <= s.end_distance_m + 1e-6
                        and s.segment_class in _ELEVATED), None)
        where = _structure(segment) if segment is not None else "the structure ahead"
        note = f"Walking heights over the next {interval.length_m:.0f} m or so of {where} are not available."
        if note not in cue["instruction"]:
            cue["instruction"] = f"{cue['instruction']} {note}"


def route_warnings(route: RouteResult, statistics: ElevationStatistics) -> tuple[str, ...]:
    """Locked T08 warning codes in a fixed order."""
    found = set(statistics.warnings)
    for snap in (route.diagnostics.origin_snap, route.diagnostics.destination_snap):
        if snap is not None and snap.requested_level == LevelHint.AUTO and snap.ambiguity_detected:
            found.add("auto_level_ambiguity")
    if route.step_free:
        found.add("step_free_data_limited")
    return tuple(code for code in WARNING_ORDER if code in found)


def vertical_entry_action(cues: tuple[NavigationCue, ...]) -> str | None:
    """Gap G1: the action of the first `vertical_entry` cue is its segment class."""
    return next((c.segment_class for c in cues if c.cue_type == "vertical_entry"), None)
