"""Grades, ascent and descent, coverage and completeness for an elevation profile.

Only pairs of consecutive known samples contribute. A null sample breaks the profile: nothing is
invented across it, and the overall totals stay null unless every sample and every connector
transition is known (T08 §3.3). A point-lift step has zero run, a known delta and a null grade.
A zero-run jump between two non-connector surfaces is reported as a discontinuity and never counted.
Continuous terrain runs use a 0.3 m hysteresis that suppresses small reversals and keeps each run's
net change (elevation-methodology §4.1).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from pydantic import NonNegativeInt

from app.models import ElevationConfidence
from app.models.common import Distance, Fraction, Model, NonEmptyString

if TYPE_CHECKING:
    from app.elevation.profile import ElevationProfile, ProfileSample

GROUND_HYSTERESIS_M = 0.3
ZERO_RUN_M = 1e-6
FUSION_MODEL = "structural_fusion_v1"


def local_grade_pct(d0: float, h0: float | None, d1: float, h1: float | None) -> float | None:
    """Signed percentage grade over one sample interval, or None for a zero run or a missing height."""
    if h0 is None or h1 is None or d1 - d0 <= ZERO_RUN_M:
        return None
    return round(100 * (h1 - h0) / (d1 - d0), 2)


def _hysteresis(values: Sequence[float], threshold: float) -> tuple[float, float]:
    """Ascent and descent of one terrain run. Moves below the threshold wait for confirmation."""
    ascent = descent = 0.0
    reference = values[0]
    for value in values[1:]:
        if value - reference >= threshold:
            ascent, reference = ascent + value - reference, value
        elif reference - value >= threshold:
            descent, reference = descent + reference - value, value
    tail = values[-1] - reference
    return ascent + max(tail, 0.0), descent + max(-tail, 0.0)


class UnknownInterval(Model):
    start_distance_m: Distance
    end_distance_m: Distance
    length_m: Distance
    reason: str | None = None


class _Tally(Model):
    ascent_m: float
    descent_m: float
    covered_m: float
    unknown_intervals: tuple[UnknownInterval, ...]
    discontinuities: NonNegativeInt


def _tally(samples: Sequence[ProfileSample], hysteresis_m: float) -> _Tally:
    ascent = descent = covered = 0.0
    intervals: list[UnknownInterval] = []
    ground: list[float] = []
    discontinuities = 0

    def flush() -> None:
        nonlocal ascent, descent, ground
        if len(ground) > 1:
            up, down = _hysteresis(ground, hysteresis_m)
            ascent, descent = ascent + up, descent + down
        ground = []

    for low, high in zip(samples, samples[1:]):
        run = high.distance_m - low.distance_m
        if low.elevation_m is None or high.elevation_m is None:
            flush()
            if run > ZERO_RUN_M:
                reason = (high if high.elevation_m is None else low).note
                if (intervals and abs(intervals[-1].end_distance_m - low.distance_m) <= ZERO_RUN_M
                        and intervals[-1].reason == reason):
                    last = intervals.pop()
                    intervals.append(last.model_copy(update={
                        "end_distance_m": high.distance_m, "length_m": high.distance_m - last.start_distance_m,
                    }))
                else:
                    intervals.append(UnknownInterval(start_distance_m=low.distance_m, end_distance_m=high.distance_m,
                                                     length_m=run, reason=reason))
            continue
        if high.step == "discontinuity":
            flush()
            discontinuities += 1
            continue
        covered += max(run, 0.0)
        terrain = (low.confidence == high.confidence == ElevationConfidence.TERRAIN and run > ZERO_RUN_M
                   and high.step == "surface" and low.step in {"surface", "discontinuity"})
        if terrain:
            if not ground:
                ground.append(low.elevation_m)
            ground.append(high.elevation_m)
            continue
        flush()
        delta = high.elevation_m - low.elevation_m
        ascent, descent = ascent + max(delta, 0.0), descent + max(-delta, 0.0)
    flush()
    return _Tally(ascent_m=ascent, descent_m=descent, covered_m=covered, unknown_intervals=tuple(intervals),
                  discontinuities=discontinuities)


class ElevationStatistics(Model):
    elevation_model: NonEmptyString
    profile_complete: bool
    total_ascent_m: float | None
    total_descent_m: float | None
    known_ascent_m: float
    known_descent_m: float
    min_elevation_m: float | None
    max_elevation_m: float | None
    profile_covered_distance_m: Distance
    coverage_ratio: Fraction
    unknown_vertical_transitions_count: NonNegativeInt
    vertical_transitions_count: NonNegativeInt
    discontinuity_count: NonNegativeInt
    unknown_intervals: tuple[UnknownInterval, ...]
    elevation_datum: NonEmptyString | None
    warnings: tuple[NonEmptyString, ...]

    def to_summary_fields(self) -> dict:
        """The T08 `summary` elevation fields M3-T05 copies into a route response."""
        return {
            "total_ascent_m": self.total_ascent_m, "total_descent_m": self.total_descent_m,
            "min_elevation_m": None if self.min_elevation_m is None else round(self.min_elevation_m, 2),
            "max_elevation_m": None if self.max_elevation_m is None else round(self.max_elevation_m, 2),
            "profile_complete": self.profile_complete,
            "profile_covered_distance_m": round(self.profile_covered_distance_m, 2),
            "unknown_vertical_transitions_count": self.unknown_vertical_transitions_count,
            "elevation_datum": self.elevation_datum, "elevation_model": self.elevation_model,
        }


def compute_statistics(profile: ElevationProfile, *, hysteresis_m: float = GROUND_HYSTERESIS_M) -> ElevationStatistics:
    samples = profile.samples
    tally = _tally(samples, hysteresis_m)
    known = [s.elevation_m for s in samples if s.elevation_m is not None]
    unknown_transitions = sum(not t.is_known for t in profile.connector_transitions)
    complete = bool(samples) and len(known) == len(samples) and unknown_transitions == 0 and tally.discontinuities == 0
    distance = profile.route_distance_m
    ratio = min(tally.covered_m / distance, 1.0) if distance > ZERO_RUN_M else (1.0 if complete else 0.0)
    warnings = []
    if not complete:
        warnings.append("partial_elevation_profile")
    if profile.elevation_model == FUSION_MODEL and unknown_transitions:
        warnings.append("unknown_connector_cost")
    return ElevationStatistics(
        elevation_model=profile.elevation_model, profile_complete=complete,
        total_ascent_m=round(tally.ascent_m, 2) if complete else None,
        total_descent_m=round(tally.descent_m, 2) if complete else None,
        known_ascent_m=tally.ascent_m, known_descent_m=tally.descent_m,
        min_elevation_m=min(known) if known else None, max_elevation_m=max(known) if known else None,
        profile_covered_distance_m=tally.covered_m, coverage_ratio=ratio,
        unknown_vertical_transitions_count=unknown_transitions,
        vertical_transitions_count=len(profile.connector_transitions), discontinuity_count=tally.discontinuities,
        unknown_intervals=tally.unknown_intervals, elevation_datum=profile.elevation_datum if known else None,
        warnings=tuple(warnings),
    )


class SliceSummary(Model):
    distance_m: Distance
    elevation_start_m: float | None
    elevation_end_m: float | None
    ascent_m: float | None
    descent_m: float | None
    avg_grade_pct: float | None


def summarize_profile_slice(samples: Sequence[ProfileSample], *, hysteresis_m: float = GROUND_HYSTERESIS_M) -> SliceSummary:
    """Segment and feature statistics for M3-T04 and M3-T05, from one contiguous run of samples."""
    if not samples:
        return SliceSummary(distance_m=0.0, elevation_start_m=None, elevation_end_m=None, ascent_m=None,
                            descent_m=None, avg_grade_pct=None)
    first, last = samples[0], samples[-1]
    distance = max(last.distance_m - first.distance_m, 0.0)
    tally = _tally(samples, hysteresis_m)
    complete = all(s.elevation_m is not None for s in samples) and tally.discontinuities == 0
    grade = local_grade_pct(first.distance_m, first.elevation_m, last.distance_m, last.elevation_m)
    return SliceSummary(
        distance_m=distance, elevation_start_m=first.elevation_m, elevation_end_m=last.elevation_m,
        ascent_m=round(tally.ascent_m, 2) if complete else None, descent_m=round(tally.descent_m, 2) if complete else None,
        avg_grade_pct=grade,
    )
