"""Raw OSM primitives and snapshot metadata without routing policy."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, Field, NonNegativeInt, PlainSerializer

from app.models.common import BoundingBox, Coordinate, Model, NonEmptyString, OsmId, Sha256, SiteId

OsmTags = Annotated[
    Mapping[str, str],
    AfterValidator(MappingProxyType),
    PlainSerializer(dict, return_type=dict[str, str]),
]


class OSMNode(Coordinate):
    osm_id: OsmId
    tags: OsmTags = Field(default_factory=dict)


class OSMWay(Model):
    osm_id: OsmId
    node_ids: Annotated[tuple[OsmId, ...], Field(min_length=2)]
    tags: OsmTags = Field(default_factory=dict)


class OSMRelationMember(Model):
    member_type: Literal["node", "way", "relation"]
    ref: OsmId
    role: str = ""


class OSMRelation(Model):
    osm_id: OsmId
    members: tuple[OSMRelationMember, ...] = ()
    tags: OsmTags = Field(default_factory=dict)


class DatasetSnapshotMetadata(Model):
    site: SiteId
    file_path: NonEmptyString
    sha256: Sha256
    osm_base_timestamp: AwareDatetime | None
    bounds: BoundingBox
    node_count: NonNegativeInt
    way_count: NonNegativeInt
    relation_count: NonNegativeInt = 0
    attribution: str = "Data © OpenStreetMap contributors (ODbL 1.0)"
