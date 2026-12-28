"""Options for an offline asset export."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

import constraints as catalog

Family = r"(metal|glass|plastic|rubber|concrete|masonry|wood|composite|fabric|ceramic|other)"
Group = Annotated[str, Field(pattern="^" + Family + r"\.[a-z][a-z0-9_-]{0,23}$")]
Selector = Annotated[str, Field(pattern="^" + Family + r"(\.[a-z][a-z0-9_-]{0,23})?$")]
Profile = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$")]


class RFBase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    bindings: dict[Selector, Profile] = Field(default_factory=dict, max_length=64)
    strict: bool = False


class Dimension(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    part: str = Field(default="*", min_length=1, max_length=64)
    axis: Literal["X", "Y", "Z"]
    size_mm: float = Field(gt=0, le=1e7)
    tolerance_mm: float = Field(ge=0, le=1e7)


class MeshOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    adaptive_tessellation: bool = False
    preserve_sharp_edges: bool = True
    max_chord_error_mm: float = Field(default=0.25, gt=0, le=1e5)
    min_triangle_height_mm: float | None = Field(default=None, ge=0, le=10000)
    max_edge_mm: float | None = Field(default=None, gt=0, le=1e7)
    max_aspect_ratio: float | None = Field(default=None, ge=1.1547, le=1e7)
    visual_lod_ratio: float | None = Field(default=None, ge=0.05, lt=1)

    @model_validator(mode="after")
    def sizes(self):
        if self.max_edge_mm and self.max_edge_mm < (self.min_triangle_height_mm or 0) * 2 / (
            3**0.5
        ):
            raise ValueError("Edge limit is incompatible with the triangle altitude floor.")
        return self


class QualityOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    reference_fidelity: Literal["off", "report", "high"] = "report"
    reference_fit: Literal["plan", "radial"] = "plan"
    min_view_iou: float | None = Field(default=None, ge=0, le=1)
    max_normalized_p95: float | None = Field(default=None, ge=0, le=2)
    min_silhouette_iou: float = Field(default=0.70, ge=0, le=1)
    max_normalized_rms: float = Field(default=0.08, ge=0, le=2)
    require_visible: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(
        default_factory=list, max_length=64
    )


class Options(RFBase):
    quality: QualityOptions = Field(default_factory=QualityOptions)
    mesh: MeshOptions = Field(default_factory=MeshOptions)
    mates: list[catalog.Mate] = Field(default_factory=list, max_length=64)
    motions: list[catalog.Motion] = Field(default_factory=list, max_length=8)
    relations: list[catalog.Relation] = Field(default_factory=list, max_length=64)
    touches: list[
        Annotated[
            list[Annotated[str, Field(min_length=1, max_length=64)]],
            Field(min_length=2, max_length=2),
        ]
    ] = Field(default_factory=list, max_length=64)
    dimensions: list[Dimension] = Field(default_factory=list, max_length=32)
    bevel_segments: int = Field(default=5, ge=0, le=12)
    bevel_min_radius_mm: float = Field(default=0, ge=0, le=10000)
    min_triangle_height_mm: float = Field(default=0, ge=0, le=10000)
    max_overlap_fraction: float = Field(default=0.10, ge=0, le=1)
    max_overlap_cm3: float = Field(default=5, ge=0, le=1e12)
    overlap_policy: Literal["error", "report"] = "error"
    wire_below_mm: float = Field(default=10, ge=0, le=100)
    width_m: float | None = Field(default=None, ge=0.01, le=2000)
    required_groups: list[Group] = Field(default_factory=list, max_length=32)
    min_parts: int = Field(default=1, ge=1, le=400)
