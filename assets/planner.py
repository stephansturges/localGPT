"""Expand a plan and evaluate independent measurements of its exported mesh."""

import copy
import json

import constraints as catalog


def compact(v):
    return json.dumps(v, separators=(",", ":"), allow_nan=False)


def expand_rows(data):
    """Planner-only compact encoding. Keep plan.json in the original API format."""
    if not isinstance(data, dict):
        raise ValueError("Expected object")
    if "rows" in data:
        if "parts" in data:
            raise ValueError("Provide only rows")
        data["parts"] = data.pop("rows")

    def part(row):
        if isinstance(row, dict):
            return row
        if not isinstance(row, list) or not 5 <= len(row) <= 7:
            raise ValueError("Rows need [name,shape,material,center,size,rotation?,options?]")
        name, shape, mat, center, size, *tail = row
        p = dict(name=name, shape=shape, material=mat, center=center, size=size)
        if tail and isinstance(tail[0], list):
            p["rotation"] = tail.pop(0)
        if tail and tail[0] is None:
            tail.pop(0)
        if tail:
            if len(tail) != 1 or not isinstance(tail[0], dict):
                raise ValueError("Invalid options")
            p.update(tail[0])
        return p

    for field in ("parts", "add"):
        if field in data:
            data[field] = [part(row) for row in data[field]]
    return data


def inspect_joints(plan, report, requested):
    found = []
    for item in plan["parts"]:
        for name in item.get("touches", []):
            found.append((item["name"], name))
    found.extend(tuple(p) for p in plan.get("touches", []))
    found.extend(tuple(p) for p in requested)
    if len(found) > 400:
        raise ValueError("Too many named contacts")
    pairs = {frozenset((a, b)) for a, b, n in report["contact_pairs"]}

    def select(name):
        return {p["name"] for p in report["parts"] if name in (p["template"], p["name"])}

    rows = []
    for a, b in dict.fromkeys(found):
        left, right = select(a), select(b)
        rows.append(
            dict(
                pair=[a, b],
                passed=bool(
                    left
                    and right
                    and all(any(x != y and frozenset((x, y)) in pairs for y in right) for x in left)
                ),
            )
        )
    return rows


def joints(plan, opt):
    return catalog.joint_options(
        list(opt.get("mates", [])) + plan.get("mates", []),
        list(opt.get("motions", [])) + plan.get("motions", []),
    )


def extra_checks(report, opt):
    issues = []
    for field in ("max_edge_mm", "max_aspect_ratio"):
        limit = opt.get("mesh", {}).get(field)
        if limit and report["totals"][field] > limit + 0.00001:
            issues.append(
                field
                + " limit "
                + str(limit)
                + " exceeded by "
                + compact(
                    [(p["name"], p[field]) for p in report["parts"] if p[field] > limit + 0.00001][
                        :12
                    ]
                )
            )
    visibility = report["visibility"]
    if visibility["conflicting_triangles"]:
        issues.append(
            "Conflicting coincident material faces "
            + compact(visibility["conflicting_triangles"][:10])
        )
    for name in opt.get("quality", {}).get("require_visible", []):
        members = [p["name"] for p in report["parts"] if name in (p["name"], p["template"])]
        if not members or not all(
            visibility["parts"][n]["status"] == "exterior_seen" for n in members
        ):
            issues.append("Missing or occluded " + name)
    return issues


def patch(original, change):
    change = expand_rows(change)
    if not isinstance(change, dict):
        raise ValueError("Expected JSON object")
    if not original:
        plan = change
        if "design" in plan and not isinstance(plan["design"], dict):
            raise ValueError("Invalid design metadata")
    else:
        if set(change) - {
            "change",
            "add",
            "remove",
            "move",
            "materials",
            "assumptions",
            "touches",
            "relations",
            "front_axis",
            "mates",
            "motions",
            "instances",
        }:
            raise ValueError("Use a patch object only. No full replacement plan.")
        plan = copy.deepcopy(original)
        parts = {p["name"]: p for p in plan["parts"]}
        for name in change.get("remove", []):
            del parts[name]
        for name, fields in change.get("change", {}).items():
            if "name" in fields:
                raise ValueError("Cannot rename in place")
            for k, v in fields.items():
                if v is None:
                    parts[name].pop(k, None)
                else:
                    parts[name][k] = v
        for p in change.get("add", []):
            if p["name"] in parts:
                raise ValueError("Duplicate part")
            parts[p["name"]] = p
        for op in change.get("move", []):
            names = op.get("names", [])
            selection = [
                p
                for p in parts.values()
                if p["name"] in names or ("assembly" in op and p.get("assembly") == op["assembly"])
            ]
            if not selection or set(names) - set(parts):
                raise ValueError("Unknown moved part or assembly")
            for p in selection:
                for target in [p] + ([p["orbit"]] if p.get("orbit") else []):
                    target["center"] = [target["center"][i] + op["delta_mm"][i] for i in range(3)]
        plan["materials"].update(change.get("materials", {}))
        plan["parts"] = list(parts.values())
        for k in ["relations", "front_axis", "mates", "motions", "instances"]:
            if k in change:
                plan[k] = change[k]
        if "touches" in change:
            plan["touches"] = change["touches"]
        if "assumptions" in change:
            plan["assumptions"] = change["assumptions"]
    plan = catalog.expand_instances(plan)
    if (
        not isinstance(plan.get("parts"), list)
        or not isinstance(plan.get("materials"), dict)
        or not 1 <= len(plan["parts"]) <= 400
    ):
        raise ValueError("A plan needs a materials map and 1..400 parts")
    names = set()
    for part in plan["parts"]:
        n = part["name"]
        if not isinstance(n, str) or not n or len(n.encode()) > 55 or n in names:
            raise ValueError("Use unique part names of at most 55 bytes")
        names.add(n)
        if part["material"] not in plan["materials"]:
            raise ValueError("Unknown material for " + n)
    if len(compact(plan)) > 64000:
        raise ValueError("Use compact arrays and mirrors")
    return plan


def joint_advice(report, opt):
    """Offer the planner measured axis candidates. Never silently impose inferred contacts."""
    parts = {p["name"]: p for p in report["parts"]}
    singles = {}
    for p in parts.values():
        key = p["template"]
        singles[key] = p if key not in singles else None
    blocked = set()
    for r in opt.get("resolved_relations", opt.get("relations", [])):
        if r["kind"] == "no_contact":
            blocked.add(frozenset((r["part"], r["target"])))
    links = [
        f["pair"]
        for f in report["intersections"]["faults"]
        if f.get("reason") in ("material_overlap", "intersection_unverified")
    ]
    links.extend((b["source"], b["target"]) for b in report["bridges"])
    links.extend((a, b) for a, b, n in report["contact_pairs"])
    seen = set()
    rows = []
    for a, b in links:
        if a not in parts or b not in parts:
            continue
        first, second = parts[a], parts[b]
        low, high = first["template"], second["template"]
        pair = frozenset((low, high))
        if pair in blocked or pair in seen or not singles[low] or not singles[high]:
            continue
        seen.add(pair)
        first_min, first_max = first["bounds_mm"]
        second_min, second_max = second["bounds_mm"]
        overlaps = [
            min(first_max[i], second_max[i]) - max(first_min[i], second_min[i]) for i in range(3)
        ]
        i = min(range(3), key=overlaps.__getitem__)
        if any(overlaps[j] <= 0 for j in range(3) if j != i):
            continue
        if first_min[i] > second_min[i]:
            low, high = high, low
            first_min, first_max, second_min, second_max = (
                second_min,
                second_max,
                first_min,
                first_max,
            )
        # Exclude nesting and deep crossings. Positive means separation.
        gap = second_min[i] - first_max[i]
        if not (first_min[i] < second_min[i] and first_max[i] < second_max[i]) or abs(
            gap
        ) > 0.35 * min(first_max[i] - first_min[i], second_max[i] - second_min[i]):
            continue
        axis = "XYZ"[i]
        if any(
            r["part"] == high and (r.get("axis") or "").endswith(axis)
            for r in opt.get("resolved_relations", opt.get("relations", []))
        ):
            continue
        rows.append(
            dict(
                gap_mm=round(gap, 5),
                candidate=dict(kind="seat", part=high, target=low, axis=axis, mm=0.01),
            )
        )
        if len(rows) >= 12:
            break
    if not rows:
        return ""
    return (
        "\nCandidate face joints from actual bounds. Negative gap_mm is penetration. For intended butt joints put the candidate objects in patch.relations together as a chain. Include all existing required plan relations. Do not copy gap_mm or candidate keys. Omit false matches, preserve deliberate gaps and check other axes.\n"
        + compact(rows)
    )


def problems(report, opt):
    t = report["totals"]
    issues = []
    if t["parts"] < opt["min_parts"]:
        issues.append("Need at least " + str(opt["min_parts"]) + " solids")
    if t["faults"] or t["components"] != t["parts"]:
        details = [
            dict(
                name=p["name"],
                **{
                    k: p[k]
                    for k in (
                        "edges",
                        "vertices_nonmanifold",
                        "winding",
                        "degenerate",
                        "crossings",
                        "components",
                        "volume_cm3",
                    )
                    if k in p
                },
            )
            for p in report["parts"]
            if p["name"] in t["faults"] or p.get("components", 1) != 1
        ]
        issues.append(
            "Defective solids. Remove self-crossings, duplicate profile points or open seams. "
            + compact(details[:24] or t["faults"])
        )
    if t.get("welded_face_loss"):
        issues.append(
            "Exported triangles collapse at the 0.0001 mm seam tolerance. Avoid near-coincident cuts, tiny radii and tangent tools. Lost faces by part "
            + compact(
                [
                    (p["name"], p["welded_face_loss"])
                    for p in report["parts"]
                    if p.get("welded_face_loss")
                ]
            )
        )
    if t["islands"] > 1:
        issues.append(
            "Disconnected assemblies. Vectors in exported world mm point from source to target. Move the entire group or adjust the joint."
        )
        for b in report["bridges"][:32]:
            issues.append(
                f"{b['parts']} parts around {b['source']} to {b['target']}: {b['gap_mm']} mm XYZ {b['delta_mm']}"
            )
        if len(report["bridges"]) > 32:
            issues.append(str(len(report["bridges"]) - 32) + " more connections in geometry.json")
    if opt.get("width_m") and abs(t["dimensions_m"][0] / opt["width_m"] - 1) > 0.005:
        issues.append("Incorrect X extent. Check rotated parts and scale.")
    for d in report["dimensions"]:
        if not d["passed"]:
            issues.append(
                f"{d['part']} {d['axis']} {d['actual_mm']} mm needs {d['size_mm']} +/- {d['tolerance_mm']} mm"
            )
    if t["undersized_triangles"]:
        tiny = sorted(
            (p for p in report["parts"] if p["undersized_triangles"]),
            key=lambda p: -p["undersized_triangles"],
        )
        issues.append(
            "Minimum triangle altitude failed. Increase features or remove bevels: "
            + compact([(p["name"], p["min_triangle_height_mm"]) for p in tiny[:10]])
        )
    faults = report["intersections"]["faults"]
    if faults and opt.get("overlap_policy", "error") == "error":
        issues.append(
            str(len(faults))
            + " volume faults. Check wall thickness, through-cuts, shared volumes and how deeply parts are seated."
        )
        for f in sorted(faults, key=lambda x: (x["reason"] != "enclosed", -x.get("cm3", 0)))[:30]:
            detail = (
                str(f["cm3"]) + " cm3"
                if "cm3" in f
                else f.get("detail", "unable to measure shared volume")
            )
            issues.append(f["reason"] + " " + compact(f.get("pair")) + " " + detail)
    if t["islands"] > 1 or (faults and opt.get("overlap_policy", "error") == "error"):
        advice = joint_advice(report, opt)
        if advice:
            issues.append(advice)
    return issues


def validate_reference_plan(plan, opt):
    if opt.get("quality", {}).get("reference_fit") != "radial":
        if any(p.get("shape") == "radial" for p in plan["parts"]):
            raise ValueError("Reference fitting must be requested explicitly")
        return
    if len(plan["parts"]) != 1 or any(
        plan.get(k) for k in ("mates", "motions", "relations", "touches", "instances")
    ):
        raise ValueError("Use one radial part and no constraints")
    p = plan["parts"][0]
    if (
        p.get("shape") != "radial"
        or plan["materials"][p["material"]]["group"] != opt["required_groups"][0]
    ):
        raise ValueError("Set shape to radial and use the exact requested group")
    if (
        set(p) - {"name", "material", "shape", "center", "shading", "size", "rotation"}
        or any(p.get("rotation", []))
        or any(p.get("center", []))
    ):
        raise ValueError(
            "Use only name, material, shape radial and center [0,0,0]. No geometry operations."
        )
    p.pop("size", None)
    p["center"] = [0, 0, 0]


def check_fidelity(fidelity, policy):
    fidelity["worst_view_iou"] = min(v["iou"] for v in fidelity["views"].values())
    fidelity["worst_normalized_p95"] = max(
        fidelity[k] for k in ("asset_to_reference_p95", "reference_to_asset_p95")
    )
    checks = [
        ("mean_iou", "min_silhouette_iou", 0.7),
        ("normalized_rms", "max_normalized_rms", 0.08),
        ("worst_view_iou", "min_view_iou", None),
        ("worst_normalized_p95", "max_normalized_p95", None),
    ]
    faults = []
    for metric, key, default in checks:
        limit = policy.get(key, default)
        if limit is None:
            continue
        obs = fidelity[metric]
        if obs < limit if key.startswith("min") else obs > limit:
            faults.append(dict(metric=metric, actual=obs, rule=key, limit=limit))
    fidelity.update(within_target=not faults, threshold_faults=faults)


def check_relations(report, rules):
    """Measure exported vertices and contacts independently of placement."""
    records = {}
    for p in report["parts"]:
        records.setdefault(p["template"], []).append(p)
    hits = {frozenset((a, b)) for a, b, n in report["contact_pairs"]}

    def contact(group, target):
        return [
            any(frozenset((a["name"], b["name"])) in hits for b in records[target])
            for a in records[group]
        ]

    checks = []
    for rule in rules:
        kind = rule["kind"]
        src = rule["part"]
        dst = rule["target"]
        row = dict(rule=rule, passed=False)
        checks.append(row)
        names = [src, dst] + ([rule["end"]] if "end" in rule else [])
        if any(n not in records for n in names):
            row["error"] = "Missing template"
            continue
        if kind == "no_contact":
            row.update(passed=not any(contact(src, dst)))
            continue
        k = "XYZ".index(rule["axis"][-1])

        def bounds(name):
            return min(p["bounds_mm"][0][k] for p in records[name]), max(
                p["bounds_mm"][1][k] for p in records[name]
            )

        a, b = bounds(src)
        c, d = bounds(dst)
        if kind == "span":
            measured = [d - a, b - bounds(rule["end"])[0]]
        elif kind == "align":
            measured = [(a + b - c - d) / 2]
        else:
            gap = c - b if rule["axis"].startswith("-") else a - d
            measured = [-gap if kind == "seat" else gap]
        row.update(
            measured_mm=[round(v, 5) for v in measured],
            passed=all(abs(v - rule["mm"]) <= 0.005 for v in measured),
        )
        if kind in ("seat", "span"):
            row["contacts_passed"] = all(all(contact(src, n)) for n in names[1:])
            row["passed"] &= row["contacts_passed"]
        if kind == "gap":
            row["passed"] &= measured[0] > 0 and not any(contact(src, dst))
    return checks


def relation_errors(rows):
    return ["Unmet relation " + compact(row) for row in rows if not row["passed"]]


def resolved(plan, opt):
    rules = catalog.ordered_relations(opt.get("relations", []), plan.get("relations", []))
    names = {p["name"] for p in plan["parts"]}
    missing = {r[k] for r in rules for k in ("part", "target", "end") if k in r} - names
    if missing:
        raise ValueError("Missing relation templates: " + ", ".join(sorted(missing)))
    return rules
