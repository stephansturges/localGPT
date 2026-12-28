"""Blender entry point. The host runner prepares a new directory for each export."""

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def run(out, render):
    import build_scene
    import geometry_check
    import lod
    import motion
    import multiview
    import radar_scene

    plan = json.loads((out / "plan.json").read_text())
    opt = json.loads((out / "resolved.json").read_text())
    has_reference = (out / "trellis.glb").is_file()
    if has_reference:
        import reference

        reference.reference6_run("extract", out)
        if opt["quality"]["reference_fit"] == "radial":
            import radial

            radial.radial_fit(out)
    build_scene.output = out
    build_scene.options = opt
    build_scene.build(plan, opt["required_groups"], opt.get("width_m"))

    asset = out / "asset.glb"
    geometry_check.options = opt
    report = geometry_check.audit(asset)
    (out / "geometry.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    if opt["mates"] or opt["motions"]:
        motion.audit_joints(opt, out)
    if has_reference and opt["quality"]["reference_fidelity"] != "off":
        reference.reference6_run("compare", out)
    if render:
        multiview.render(str(asset), str(out / "studio.png"), plan.get("front_axis", "-Y"))
    radar_scene.run(
        asset,
        out,
        {
            "generated": True,
            "bindings": opt["bindings"],
            "strict": opt["strict"],
            "required_groups": opt["required_groups"],
            "internal_parts": [p["name"] for p in plan["parts"] if p.get("internal") is True],
            "roughness": {
                p["name"]: plan["materials"][p["material"]].get("roughness", 0.32)
                for p in plan["parts"]
            },
        },
    )
    ratio = opt["mesh"].get("visual_lod_ratio")
    if ratio:
        lod.generate(out, ratio)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1 :]
    run(Path(args[0]), "--render" in args[1:])
