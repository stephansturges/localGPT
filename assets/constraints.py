"""Directed assembly relationships and bounded plan expansion."""

import copy
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

JointName = Annotated[str, Field(min_length=1, max_length=55)]
JointVec = Annotated[
    list[Annotated[float, Field(ge=-1e7, le=1e7)]], Field(min_length=3, max_length=3)
]


class Mate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    kind: Literal["parallel", "angle", "concentric", "tangent", "clearance"]
    part: JointName
    target: JointName
    axis: JointVec = Field(default_factory=lambda: [0.0, 0.0, 1.0])
    target_axis: JointVec | None = None
    angle_deg: float | None = Field(default=None, ge=0, le=180)
    mm: float | None = Field(default=None, ge=0, le=1e6)

    @model_validator(mode="after")
    def coherent(self):
        if self.part == self.target:
            raise ValueError("A mate must reference two distinct parts")
        if min(math.hypot(*self.axis), math.hypot(*(self.target_axis or [1.0]))) < 1e-8:
            raise ValueError("Mate axes cannot be zero")
        if (self.kind == "angle") != (self.angle_deg is not None):
            raise ValueError("Only angle needs angle_deg")
        if self.kind in ("tangent", "clearance"):
            if self.target_axis is not None:
                raise ValueError("Use one world vector for a support plane")
            if self.kind == "clearance" and not self.mm:
                raise ValueError("Clearance needs positive mm")
            if self.mm is None:
                self.mm = 0.01
        else:
            if self.mm is not None:
                raise ValueError("Use mm only for clearance or tangent")
            if self.target_axis is None:
                self.target_axis = [0.0, 0.0, 1.0]
        return self


class Motion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    kind: Literal["hinge", "slider"]
    parts: list[JointName] = Field(min_length=1, max_length=32)
    against: list[JointName] = Field(min_length=1, max_length=32)
    axis: JointVec
    pivot: JointVec | None = None
    start: float = Field(default=0, ge=-1e6, le=1e6)
    end: float = Field(ge=-1e6, le=1e6)
    samples: int = Field(default=9, ge=2, le=65)

    @model_validator(mode="after")
    def coherent(self):
        if len(set(self.parts + self.against)) != len(self.parts) + len(self.against):
            raise ValueError("Each motion name must appear only once")
        if (self.kind == "hinge") != (self.pivot is not None):
            raise ValueError("Only hinge needs world pivot in mm")
        if math.hypot(*self.axis) < 1e-8 or self.start == self.end:
            raise ValueError("Motion needs a direction and a nonzero range")
        if self.kind == "hinge" and max(abs(self.start), abs(self.end)) > 360:
            raise ValueError("Hinge angles must lie within ±360 degrees")
        return self


def joint_options(mates=(), motions=()):
    """Validate both user and model records. Targets precede their dependents."""
    for rows, limit in ((mates, 64), (motions, 8)):
        if not isinstance(rows, (list, tuple)) or len(rows) > limit:
            raise ValueError("Use at most 64 mates and 8 motions")
    edges = {}
    ordered = []
    active = set()
    seen = set()
    for data in mates:
        m = Mate.model_validate(data).model_dump(exclude_none=True)
        slots = edges.setdefault(m["part"], {})
        for slot in (
            ("turn", "shift")
            if m["kind"] == "concentric"
            else (("turn",) if m["kind"] in ("parallel", "angle") else ("shift",))
        ):
            if slot in slots and slots[slot] != m:
                raise ValueError("Conflicting mates for " + m["part"])
            slots[slot] = m

    def visit(name):
        if name in seen:
            return
        if name in active:
            raise ValueError("Cyclic mates for " + name)
        active.add(name)
        slots = edges.get(name, {})
        for slot in ("turn", "shift"):
            if slot in slots:
                visit(slots[slot]["target"])
                if slots[slot] not in ordered:
                    ordered.append(slots[slot])
        active.remove(name)
        seen.add(name)

    for name in edges:
        visit(name)
    moves = [Motion.model_validate(d).model_dump(exclude_none=True) for d in motions]
    if sum(m["samples"] * len(m["parts"]) * len(m["against"]) for m in moves) > 2048:
        raise ValueError("Maximum 2048 sampled motion pairs")
    return {"mates": ordered, "motions": moves}


class PlanInstance(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    name: JointName
    sources: list[JointName] = Field(min_length=1, max_length=128)
    offset: JointVec = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    pivot: JointVec = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    rotation: JointVec = Field(default_factory=lambda: [0.0, 0.0, 0.0])


def _joint_matrix(angles):
    x, y, z = map(math.radians, angles)
    a, b, c = map(math.cos, (x, y, z))
    d, e, f = map(math.sin, (x, y, z))
    return [
        [c * b, c * e * d - f * a, c * e * a + f * d],
        [f * b, f * e * d + c * a, f * e * a - c * d],
        [-e, b * d, b * a],
    ]


def _joint_rotation(m):
    c = math.hypot(m[0][0], m[1][0])
    x = math.atan2(m[2][1], m[2][2]) if c > 1e-8 else math.atan2(-m[1][2], m[1][1])
    y = math.atan2(-m[2][0], c)
    z = math.atan2(m[1][0], m[0][0]) if c > 1e-8 else 0
    return [round(math.degrees(a), 9) for a in (x, y, z)]


def _joint_vec_check(v):
    if (
        not isinstance(v, list)
        or len(v) != 3
        or any(type(x) not in (int, float) or not abs(x) <= 1e7 for x in v)
    ):
        raise ValueError("Invalid instance center or rotation")
    return v


def expand_instances(plan):
    """Expand authored local geometry once, keeping a stable name and parent path per copy."""
    if "instances" not in plan:
        return plan
    entries = plan["instances"]
    if not isinstance(entries, list) or len(entries) > 128:
        raise ValueError("Use up to 128 instances")
    parts = list(plan.get("parts", []))
    by_name = {p["name"]: [p] for p in parts}
    if len(by_name) != len(parts):
        raise ValueError("Duplicate part")
    for data in entries:
        inst = PlanInstance.model_validate(data)
        if inst.name in by_name:
            raise ValueError("Duplicate instance " + inst.name)
        matrix = _joint_matrix(inst.rotation)

        def rotate(v):
            return [sum(a * b for a, b in zip(row, v)) for row in matrix]

        copies = []
        for src in inst.sources:
            if src not in by_name:
                raise ValueError("Unknown source or forward instance reference " + src)
            for original in by_name[src]:
                if len(parts) >= 400:
                    raise ValueError("Instance expansion exceeds 400 parts")
                if (
                    any(k in original for k in ("attach", "mirror", "orbit", "touches"))
                    or original.get("count", 1) != 1
                    or any(
                        o.get("cover") for o in original.get("openings", []) if isinstance(o, dict)
                    )
                ):
                    raise ValueError(
                        "Instance source must use standalone local geometry without links or repeated transforms"
                    )
                name = inst.name + "_" + original["name"]
                if len(name.encode()) > 55 or name in by_name:
                    raise ValueError("Instance name collision or too long " + name)
                source = copy.deepcopy(original)
                origin = _joint_vec_check(original["center"])
                coord = rotate([x - y for x, y in zip(origin, inst.pivot)])
                rotation = _joint_matrix(_joint_vec_check(original.get("rotation", [0, 0, 0])))
                result = [list(col) for col in zip(*(rotate(col) for col in zip(*rotation)))]
                source.update(
                    name=name,
                    center=[round(a + b + c, 9) for a, b, c in zip(coord, inst.pivot, inst.offset)],
                    rotation=_joint_rotation(result),
                    assembly=inst.name,
                    instance_path=[inst.name] + original.get("instance_path", []),
                )
                by_name[name] = [source]
                copies.append(source)
                parts.append(source)
        by_name[inst.name] = copies
    plan["parts"] = parts
    del plan["instances"]
    return plan


class Relation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    kind: Literal["align", "seat", "span", "gap", "no_contact"]
    part: str = Field(min_length=1, max_length=55)
    target: str = Field(min_length=1, max_length=55)
    axis: Literal["X", "Y", "Z", "-X", "-Y", "-Z", "+X", "+Y", "+Z"] | None = None
    end: str | None = Field(default=None, min_length=1, max_length=55)
    mm: float | None = Field(default=None, ge=-1e6, le=1e6)

    @model_validator(mode="after")
    def coherent(self):
        if self.part == self.target or self.end in (self.part, self.target):
            raise ValueError("Reference distinct templates in each relation.")
        if (self.kind == "span") != (self.end is not None):
            raise ValueError("Only span requires end.")
        if self.kind == "no_contact":
            if self.axis or self.mm is not None:
                raise ValueError("no_contact needs only part and target.")
            return self
        if not self.axis:
            raise ValueError("An axis is required for placement.")
        self.axis = self.axis.lstrip("+")
        if self.kind in ("align", "span") and self.axis.startswith("-"):
            raise ValueError("Use X, Y or Z for align and span.")
        if self.kind == "gap" and (self.mm is None or self.mm <= 0):
            raise ValueError("gap needs a positive mm.")
        if self.mm is None:
            self.mm = 0.0 if self.kind == "align" else 0.01
        if self.kind in ("seat", "span") and self.mm < 0:
            raise ValueError("Seating depth must be nonnegative.")
        return self


def ordered_relations(requested, planned=()):
    """Dependency order per world axis. Request edges always take priority."""
    if not isinstance(planned, (list, tuple)) or len(planned) > 128:
        raise ValueError("Plan relations need an array of up to 128 records.")
    edges = {}
    exclusions = {}
    locked = set()
    for source, items in enumerate((requested, planned)):
        for row in items:
            r = Relation.model_validate(row).model_dump(exclude_none=True)
            if r["kind"] == "no_contact":
                exclusions[frozenset((r["part"], r["target"]))] = r
                continue
            key = (r["part"], r["axis"][-1])
            if source and key in locked:
                continue
            if key in edges and edges[key] != r:
                raise ValueError(f"Conflicting placements for {key}")
            edges[key] = r
            if not source:
                locked.add(key)
    ordered = []
    seen = set()
    active = set()

    def visit(key):
        if key in seen or key not in edges:
            return
        if key in active:
            raise ValueError(f"Cyclic placements for {key}")
        active.add(key)
        r = edges[key]
        for ref in [r["target"]] + ([r["end"]] if "end" in r else []):
            if r["kind"] in ("seat", "span") and frozenset((ref, key[0])) in exclusions:
                raise ValueError(f"Contact and no_contact conflict on {key[0]} and {ref}")
            visit((ref, key[1]))
        active.remove(key)
        seen.add(key)
        ordered.append(r)

    for key in edges:
        visit(key)
    return ordered + list(exclusions.values())
