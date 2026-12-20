"""Hard eligibility and nonnegative costs in equivalent horizontal metres."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
import re
from types import MappingProxyType

from app.graph.builder import PedestrianGraph
from app.graph.traversal import edge_is_eligible, reverse_twin
from app.models import CostPolicyConfig, DirectedEdge, RoutePreference, RoutingMode, SegmentClass

_PERCENT_GRADE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*%")
_TRANSITION_CLASSES = frozenset({SegmentClass.STAIRS, SegmentClass.RAMP})


def signed_ramp_grade(edge: DirectedEdge) -> float | None:
    if edge.grade_pct is not None:
        return edge.grade_pct
    match = _PERCENT_GRADE.fullmatch((edge.incline_raw or "").strip())
    if match is None:
        return None
    grade = float(match[1])
    if not isfinite(grade):
        return None
    return -grade if edge.edge_id.endswith(":r") else grade


@dataclass(frozen=True, slots=True)
class CostPolicy:
    graph: PedestrianGraph
    config: CostPolicyConfig
    _way_lengths: Mapping[str, float]
    _connector_lengths: Mapping[tuple[str, SegmentClass], float]

    @classmethod
    def for_graph(cls, graph: PedestrianGraph, config: CostPolicyConfig | None = None) -> "CostPolicy":
        ways, connectors = defaultdict(float), defaultdict(float)
        for edge in graph.edges.values():
            if edge.segment_class not in _TRANSITION_CLASSES:
                continue
            twin = reverse_twin(graph, edge)
            if twin is not None and twin.edge_id < edge.edge_id:
                continue
            ways[edge.osm_way_id] += edge.length_m
            if edge.connector_id is not None:
                connectors[edge.connector_id, edge.segment_class] += edge.length_m
        return cls(graph, config or CostPolicyConfig(), MappingProxyType(ways), MappingProxyType(connectors))

    def _fallback(self, edge: DirectedEdge, allowance: float) -> float:
        length = self._connector_lengths.get((edge.connector_id, edge.segment_class))
        if length is None:
            length = self._way_lengths.get(edge.osm_way_id, edge.length_m)
        return allowance * (edge.length_m / length) if length else 0.0

    def _aware_cost(self, edge: DirectedEdge, preference: RoutePreference) -> float:
        config, kind, length = self.config, edge.segment_class, edge.length_m
        if kind == SegmentClass.ELEVATOR:
            return config.elevator_fixed_cost_m
        if kind == SegmentClass.STAIRS:
            if edge.vertical_delta_m is not None:
                up, down = config.stairs_ascent_multiplier, config.stairs_descent_multiplier
                effort = max(edge.vertical_delta_m, 0.0) * up + max(-edge.vertical_delta_m, 0.0) * down
            elif edge.step_count is not None:
                # The representative riser is a cost heuristic. It creates no walking height.
                way_length = self._way_lengths.get(edge.osm_way_id, length)
                effort = config.stairs_ascent_multiplier * (edge.step_count * 0.17) * (length / way_length)
            else:
                effort = self._fallback(edge, config.stairs_fallback_transition_cost_m)
            return config.stairs_length_multiplier * length + effort
        if kind == SegmentClass.RAMP:
            grade = signed_ramp_grade(edge)
            if edge.vertical_delta_m is not None:
                delta = edge.vertical_delta_m
                effort = max(delta, 0.0) * config.ramp_ascent_multiplier + max(-delta, 0.0) * config.ramp_descent_multiplier
            elif grade is not None:
                effort = length * (max(grade, 0.0) / 100.0) * config.ramp_ascent_multiplier
            else:
                effort = self._fallback(edge, config.ramp_fallback_transition_cost_m)
            return config.ramp_length_multiplier * length + effort
        if kind == SegmentClass.ELEVATED_PATH:
            weight = {
                RoutePreference.AUTO: config.elevated_weight_auto,
                RoutePreference.ELEVATED: config.elevated_weight_elevated_pref,
                RoutePreference.STREET: config.elevated_weight_street_pref,
            }[preference]
        elif kind == SegmentClass.BRIDGE:
            weight = {
                RoutePreference.AUTO: config.bridge_weight_auto,
                RoutePreference.ELEVATED: config.bridge_weight_elevated_pref,
                RoutePreference.STREET: config.bridge_weight_street_pref,
            }[preference]
        else:
            weight = config.street_weight_elevated_pref if preference == RoutePreference.ELEVATED else config.street_weight
        return length * weight

    def compute_edge_cost(
        self, edge: DirectedEdge, mode: RoutingMode, preference: RoutePreference = RoutePreference.AUTO, *,
        step_free: bool = False, fraction: float = 1.0,
    ) -> float | None:
        """Return the cost of an eligible edge or traversed fraction of its length."""
        if not 0 < fraction <= 1 or (edge.segment_class == SegmentClass.ELEVATOR and fraction != 1):
            raise ValueError("invalid traversal fraction")
        if not edge_is_eligible(self.graph, edge, step_free=step_free):
            return None
        if mode == RoutingMode.STANDARD_2D:
            cost = self.config.baseline_elevator_cost_m if edge.segment_class == SegmentClass.ELEVATOR else edge.length_m
        else:
            cost = self._aware_cost(edge, preference)
        cost *= fraction
        if not isfinite(cost) or cost < 0 or (edge.segment_class == SegmentClass.ELEVATOR and cost <= 0):
            raise ValueError(f"invalid route cost for {edge.edge_id}")
        return cost
