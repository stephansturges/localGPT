"""Build, reimport and audit an offline JSON asset plan with Blender."""

import argparse
import json
import struct
import subprocess
import sys
from pathlib import Path

from pydantic import TypeAdapter

import planner
from settings import Group, Options


def example():
    return {
        "materials": {
            "timber": {"group": "wood.base", "rgb": [0.37, 0.16, 0.08]},
            "steel": {"group": "metal.post", "rgb": [0.46, 0.5, 0.56]},
        },
        "rows": [
            ["base", "box", "timber", [0, 0, 10], [160, 100, 20]],
            ["post", "cylinder", "steel", [0, 0, 80], [30, 30, 120]],
        ],
        "relations": [{"kind": "seat", "part": "post", "target": "base", "axis": "Z"}],
    }


def prepare(data, settings, patch=None, has_reference=False):
    opt = Options.model_validate(settings).model_dump(exclude_none=True)
    plan = planner.patch(None, data)
    if patch is not None:
        plan = planner.patch(plan, patch)
    validate_group = TypeAdapter(Group).validate_python
    groups = {validate_group(plan["materials"][p["material"]]["group"]) for p in plan["parts"]}
    missing = set(opt["required_groups"]) - groups
    if missing:
        raise ValueError("Missing required groups " + ", ".join(sorted(missing)))
    bindings = opt["bindings"]
    selected = {g if g in bindings else g.split(".")[0] for g in groups}
    if opt["strict"] and selected - bindings.keys():
        raise ValueError(
            "Strict mode needs bindings for " + ", ".join(sorted(selected - bindings.keys()))
        )
    if bindings.keys() - selected:
        raise ValueError("Unused bindings " + ", ".join(sorted(bindings.keys() - selected)))
    if "min_triangle_height_mm" in opt["mesh"]:
        floor = opt["mesh"]["min_triangle_height_mm"]
        if opt["min_triangle_height_mm"] not in (0, floor):
            raise ValueError("Inconsistent triangle altitude limits")
        opt["min_triangle_height_mm"] = floor
    elif opt["min_triangle_height_mm"]:
        opt["mesh"]["min_triangle_height_mm"] = opt["min_triangle_height_mm"]
        Options.model_validate(opt)
    if opt["quality"]["reference_fidelity"] == "high" and not has_reference:
        raise ValueError("High fidelity checks require --reference")
    if opt["quality"]["reference_fit"] == "radial":
        if not (has_reference and opt.get("width_m") and len(opt["required_groups"]) == 1):
            raise ValueError("Radial fitting needs --reference, width_m and one required group")
        if any(opt[k] for k in ("mates", "motions", "relations", "touches")):
            raise ValueError("Radial fitting requires a single unconstrained part")
    planner.validate_reference_plan(plan, opt)
    opt["resolved_relations"] = planner.resolved(plan, opt)
    opt.update(planner.joints(plan, opt))
    return plan, opt


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def reference_bytes(path):
    """Only accept self-contained binary glTF input from a trusted source."""
    raw = path.read_bytes()
    if len(raw) < 20:
        raise ValueError("Expected a binary glTF file")
    magic, version, length, size, kind = struct.unpack_from("<4sIII4s", raw)
    if (magic, version, length, kind) != (b"glTF", 2, len(raw), b"JSON") or size > length - 20:
        raise ValueError("Expected a binary glTF 2 file")
    document = json.loads(raw[20 : 20 + size])
    for key in ("buffers", "images"):
        if any("uri" in resource for resource in document.get(key, [])):
            raise ValueError("Use a GLB with embedded buffers and images only")
    return raw


def evaluate(out, plan, opt):
    report = read(out / "geometry.json")
    report["required_contacts"] = planner.inspect_joints(plan, report, opt["touches"])
    report["relation_checks"] = planner.check_relations(report, opt["resolved_relations"])
    report["assembly_faults"] = planner.relation_errors(report["relation_checks"])
    report["opening_checks"] = read(out / "construction.json").get("opening_checks", [])
    write(out / "geometry.json", report)
    issues = planner.problems(report, opt) + report["assembly_faults"]
    issues.extend(planner.extra_checks(report, opt))
    for row in report["required_contacts"]:
        if not row["passed"]:
            issues.append("Missing contact " + planner.compact(row["pair"]))
    for row in report["opening_checks"]:
        if row["passed"] is False:
            issues.append("Opening cover undersized or misaligned " + planner.compact(row))
    if opt["mates"] or opt["motions"]:
        audit = read(out / "joints.json")
        if not audit["passed"]:
            issues.append("Joint faults " + planner.compact(audit["faults"]))
    reference_review = False
    if (out / "fidelity.json").is_file():
        fidelity = read(out / "fidelity.json")
        planner.check_fidelity(fidelity, opt["quality"])
        write(out / "fidelity.json", fidelity)
        reference_review = not fidelity["within_target"]
        if opt["quality"]["reference_fidelity"] == "high" and not fidelity["within_target"]:
            issues.append("Reference mismatch " + planner.compact(fidelity["threshold_faults"]))
    radar = read(out / "radar.json")
    if radar["triangles"] != report["totals"]["faces"]:
        issues.append("Radar and geometry face counts differ")
    if set(opt["required_groups"]) - radar["groups"].keys():
        issues.append("Required radar groups missing after reimport")
    for key in ("unresolved_triangles", "inferred_triangles", "degenerate_triangles"):
        if radar[key]:
            issues.append(f"{key}={radar[key]}")
    return {
        "passed": not issues,
        "needs_review": bool(issues or radar["needs_review"] or reference_review),
        "findings": issues,
        "simulation_validated": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", nargs="?", type=Path)
    parser.add_argument("--example", action="store_true", help="Use a two-part test fixture")
    parser.add_argument("--output", type=Path, required=True, help="New directory for all outputs")
    parser.add_argument("--options", type=Path, help="JSON export settings")
    parser.add_argument("--patch", type=Path, help="JSON changes to an existing plan")
    parser.add_argument("--reference", type=Path, help="Trusted self-contained GLB")
    parser.add_argument(
        "--render", action="store_true", help="Render a studio image and four views"
    )
    parser.add_argument("--blender", default="blender", help="Blender executable")
    args = parser.parse_args()
    if bool(args.plan) == args.example:
        parser.error("Supply one JSON plan or --example")
    out = args.output.resolve()
    try:
        settings = read(args.options) if args.options else {}
        plan, opt = prepare(
            example() if args.example else read(args.plan),
            settings,
            read(args.patch) if args.patch else None,
            args.reference is not None,
        )
        reference = reference_bytes(args.reference) if args.reference else None
        out.mkdir(mode=0o700, parents=True, exist_ok=False)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        parser.error(str(exc))
    write(out / "plan.json", plan)
    write(out / "options.json", settings)
    write(out / "resolved.json", opt)
    if reference:
        (out / "trellis.glb").write_bytes(reference)
    command = [
        args.blender,
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "1",
        "--python",
        str(Path(__file__).with_name("worker.py").resolve()),
        "--",
        str(out),
    ]
    if args.render:
        command.append("--render")
    try:
        subprocess.run(command, check=True)
        quality = evaluate(out, plan, opt)
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as exc:
        print(exc, file=sys.stderr)
        quality = {
            "passed": False,
            "needs_review": True,
            "simulation_validated": False,
            "findings": ["Export failed. See the terminal output for details."],
        }
    write(out / "quality.json", quality)
    print(json.dumps(quality, indent=2))
    return 0 if quality["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
