"""Reopen GLB in a blank Blender process. Fit orthographic studio and scale radiometry to the asset."""

from pathlib import Path

import bpy
from mathutils import Vector


def render(source, dest, front_axis="-Y"):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=source)
    s = bpy.context.scene
    objects = [o for o in s.objects if o.type == "MESH" and o.data.polygons]
    assert objects, "empty mesh"
    pts = [o.matrix_world @ Vector(p) for o in objects for p in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    c = (hi + lo) / 2
    d = max(hi - lo)
    assert 1e-6 < d < 1e6
    s.world = bpy.data.worlds.new("Studio")
    s.world.use_nodes = True
    s.world.node_tree.nodes.get("Background").inputs[0].default_value = (0.42, 0.45, 0.5, 1)

    def aim(o, pos):
        o.location = c + Vector(pos) * d
        o.rotation_euler = (c - o.location).to_track_quat("-Z", "Y").to_euler()

    for pos, power, size, col in [
        ((-1.4, -1.7, 2.1), 110, 1.8, (1, 0.9, 0.82)),
        ((2, -0.7, 1), 50, 1.6, (0.75, 0.87, 1)),
        ((-0.5, 1.2, 1.8), 130, 1.3, (1, 0.98, 0.92)),
    ]:
        bpy.ops.object.light_add(type="AREA")
        o = bpy.context.object
        aim(o, pos)
        o.data.size = size * d
        o.data.energy = power * d * d
        o.data.color = col
    bpy.ops.object.camera_add()
    cam = s.camera = bpy.context.object
    aim(cam, (1.6, -3.6, 1.25))
    cam.data.type = "ORTHO"
    cam.data.clip_start = d * 0.001
    cam.data.clip_end = d * 100
    bpy.context.view_layer.update()
    q = [cam.matrix_world.inverted() @ p for p in pts]
    for i in [0, 1]:
        cam.location += cam.matrix_world.to_3x3().col[i] * (
            (max(p[i] for p in q) + min(p[i] for p in q)) * 0.5
        )
    cam.data.ortho_scale = 1.13 * max(max(p[i] for p in q) - min(p[i] for p in q) for i in [0, 1])
    s.render.engine = "CYCLES"
    s.cycles.samples = 6
    s.cycles.max_bounces = 4
    s.cycles.use_denoising = True
    s.render.film_transparent = True
    s.render.resolution_x = s.render.resolution_y = 896
    s.render.resolution_percentage = 100
    s.render.image_settings.file_format = "PNG"
    s.render.image_settings.color_mode = "RGBA"
    s.render.filepath = dest
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Medium High Contrast"
    bpy.ops.render.render(write_still=True)
    print(
        "Studio render",
        len(objects),
        sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in objects),
        tuple(hi - lo),
    )
    # Keep studio.png and render four orthographic views for technical inspection.
    # Pair the views into two review inputs within the existing VLM image limit.
    import numpy as np

    s.cycles.samples = 2
    s.cycles.max_bounces = 2
    s.render.resolution_x = s.render.resolution_y = 480
    front = {"-Y": (0, -3, 0), "+X": (3, 0, 0), "+Y": (0, 3, 0), "-X": (-3, 0, 0)}[front_axis]
    side = (-front[1], front[0], 0) if front[1] else (0, -front[0], 0)
    rear = tuple(-x for x in front)
    for left, right in [(("front", front), ("side", side)), (("rear", rear), ("top", (0, 0, 3)))]:
        panels = []
        for label, direction in (left, right):
            aim(cam, direction)
            if label == "top":
                cam.rotation_euler = (0, 0, 0)
            bpy.context.view_layer.update()
            q = [cam.matrix_world.inverted() @ p for p in pts]
            cam.data.ortho_scale = 1.09 * max(
                max(p[i] for p in q) - min(p[i] for p in q) for i in [0, 1]
            )
            s.render.filepath = str(Path(dest).with_name(label + ".png"))
            bpy.ops.render.render(write_still=True)
            im = bpy.data.images.load(s.render.filepath)
            buf = np.empty(480 * 480 * 4, np.float32)
            im.pixels.foreach_get(buf)
            panels.append(buf.reshape(480, 480, 4))
        sheet = bpy.data.images.new("Review " + left[0], 960, 480, alpha=True)
        sheet.pixels.foreach_set(np.concatenate(panels, axis=1).ravel())
        sheet.filepath_raw = str(Path(dest).with_name(left[0] + "-" + right[0] + ".png"))
        sheet.file_format = "PNG"
        sheet.update()
        sheet.save()
