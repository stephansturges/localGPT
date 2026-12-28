"""Generate a disposable visual proxy without changing either source mesh."""

import hashlib
import json
from pathlib import Path

import bmesh
import bpy


def generate(outdir, ratio):
    out = Path(outdir)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(out / "asset.glb"), merge_vertices=True)
    counts = {}
    for obj in list(bpy.context.scene.objects):
        if obj.type != "MESH":
            continue
        original = obj.data
        original.calc_loop_triangles()
        before = len(original.loop_triangles)
        used = before
        if before > 32:
            weld = bmesh.new()
            weld.from_mesh(original)
            bmesh.ops.remove_doubles(weld, verts=list(weld.verts), dist=1.0e-7)
            weld.to_mesh(original)
            weld.free()
            original.update()
            bpy.context.view_layer.update()
            mod = obj.modifiers.new("visual proxy", "DECIMATE")
            mod.ratio = ratio
            mod.use_collapse_triangulate = True
            dg = bpy.context.evaluated_depsgraph_get()
            me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
            obj.modifiers.remove(mod)
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1.0e-7)
            me.calc_loop_triangles()
            if (
                len(me.loop_triangles) >= 8
                and all(e.is_manifold and e.is_contiguous for e in bm.edges)
                and bm.calc_volume(signed=True) > 0
            ):
                obj.data = me
                used = len(me.loop_triangles)
            bm.free()
        counts[obj.name] = [before, used]
    p = out / "visual-lod.glb"
    bpy.ops.export_scene.gltf(filepath=str(p), export_format="GLB", export_extras=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(p))
    seen = {
        o.name: len(o.data.loop_triangles) for o in bpy.context.scene.objects if o.type == "MESH"
    }
    if seen != {k: v[1] for k, v in counts.items()}:
        raise ValueError("Visual proxy failed reimport")
    (out / "lod.json").write_text(
        json.dumps(
            dict(
                ratio_requested=ratio,
                triangles_before=sum(v[0] for v in counts.values()),
                triangles_after=sum(seen.values()),
                counts=counts,
                sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                simulation_validated=False,
                purpose="visual preview only",
            ),
            indent=2,
        )
    )
