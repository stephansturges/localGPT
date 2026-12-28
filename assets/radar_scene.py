"""Static GLB -> material-first Blender and glTF views. Run only inside isolated Blender."""

import hashlib
import json
import re
import struct
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

PALETTE = {
    "metal": (0.38, 0.51, 0.69),
    "glass": (0.04, 0.65, 0.82),
    "plastic": (0.88, 0.34, 0.045),
    "rubber": (0.035, 0.045, 0.055),
    "concrete": (0.49, 0.48, 0.42),
    "masonry": (0.49, 0.115, 0.065),
    "wood": (0.4, 0.21, 0.08),
    "composite": (0.35, 0.15, 0.65),
    "fabric": (0.095, 0.4, 0.22),
    "ceramic": (0.78, 0.76, 0.61),
    "other": (0.35, 0.4, 0.4),
    "unknown": (1, 0.01, 0.46),
}


def check(ok, why):
    if not ok:
        raise ValueError(why)


def label(value):
    return " ".join(str(value).split())[:160]


def auto(mat, node):
    match = re.match(r"^RF__([a-z]+)__([a-z][a-z0-9_-]{0,23}?)(?:__|\.|$)", mat)
    if match and match[1] in PALETTE:
        return match[1] + "." + match[2], "authored"
    words = set(re.findall("[a-z]+", mat.lower()))
    found = [
        k
        for k, v in {
            "metal": "metal metallicsteel steel stainless aluminum aluminium copper brass iron nickel bronze titanium zinc chrome alloy",
            "glass": "glass glazing",
            "plastic": "plastic abs polyethylene polypropylene acrylic polycarbonate nylon pvc polymer",
            "rubber": "rubber elastomer",
            "wood": "wood timber oak",
            "concrete": "concrete cement",
            "masonry": "brick masonry",
            "fabric": "fabric cloth textile",
            "composite": "composite fiberglass",
            "ceramic": "ceramic porcelain",
        }.items()
        if words.intersection(v.split())
    ]
    if len(found) != 1:
        return "unknown.review", "unresolved"
    family = found[0]
    names = set(re.findall("[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", mat + " " + node).lower()))
    role = "general"
    if family == "glass" and names.intersection(
        "window windows windshield windscreen glazing pane panes".split()
    ):
        role = "windows"
    if family == "metal" and names.intersection(
        "beam beams girder girders steelwork structure structural frame column columns".split()
    ):
        role = "structure"
    return family + "." + role, "inferred"


def field(a, i):
    check(type(i) is int and 0 <= i < len(a), "Invalid GLB index")
    return a[i]


def parse(data):
    magic, version, length, n, tag = struct.unpack_from("<4sIII4s", data)
    check(
        (magic, version, length, tag) == (b"glTF", 2, len(data), b"JSON"),
        "Expected binary glTF 2.0",
    )
    j = json.loads(data[20 : 20 + n])
    size, tag = struct.unpack_from("<I4s", data, 20 + n)
    check(
        tag == b"BIN\0"
        and size + 28 + n == length
        and len(j["buffers"]) == 1
        and "uri" not in j["buffers"][0],
        "Expected one embedded GLB buffer",
    )
    check(
        not j.get("animations") and not j.get("skins"),
        "Bake animated or skinned meshes to a static GLB first",
    )
    check(not any("uri" in i for i in j.get("images", [])), "Embed all GLB resources")
    buf = memoryview(data)[28 + n :]

    def array(i, position):
        a = field(j["accessors"], i)
        v = field(j["bufferViews"], a["bufferView"])
        check(
            v.get("buffer", 0) == 0
            and not a.get("sparse")
            and not a.get("normalized")
            and "EXT_meshopt_compression" not in v.get("extensions", {}),
            "Unsupported compressed or sparse accessor",
        )
        k = a["componentType"]
        count = a["count"]
        width = 3 if position else 1
        check(
            (k == 5126 and a["type"] == "VEC3")
            if position
            else (k in (5121, 5123, 5125) and a["type"] == "SCALAR"),
            "Expected float32 positions or unsigned indices",
        )
        dt = np.dtype({5126: "<f4", 5121: "u1", 5123: "<u2", 5125: "<u4"}[k])
        stride = v.get("byteStride", width * dt.itemsize)
        start = v.get("byteOffset", 0)
        offset = a.get("byteOffset", 0)
        check(
            0 < count <= 3000000
            and offset >= 0
            and start >= 0
            and stride >= width * dt.itemsize
            and offset + (count - 1) * stride + width * dt.itemsize
            <= v["byteLength"]
            <= size - start,
            "Invalid GLB buffer dimensions",
        )
        return np.ndarray(
            (count, width), dt, buffer=buf, offset=start + offset, strides=(stride, dt.itemsize)
        )

    seen = set()

    def visit(i, parent, depth):
        check(i not in seen and depth <= 100, "Invalid or repeated node")
        seen.add(i)
        node = field(j["nodes"], i)
        if "matrix" in node:
            local = Matrix(np.array(node["matrix"]).reshape(4, 4).T.tolist())
        else:
            x, y, z, w = node.get("rotation", [0, 0, 0, 1])
            local = Matrix.LocRotScale(
                Vector(node.get("translation", [0] * 3)),
                Quaternion((w, x, y, z)),
                Vector(node.get("scale", [1] * 3)),
            )
        world = parent @ local
        if "mesh" in node:
            check(
                not set(node.get("extensions", {})).intersection(("EXT_mesh_gpu_instancing",))
                and world.determinant() != 0,
                "Bake instances and nonzero scales first",
            )
            mesh = field(j["meshes"], node["mesh"])
            name = label(node.get("name", mesh.get("name", "Part")))
            for k, prim in enumerate(mesh["primitives"]):
                check(
                    prim.get("mode", 4) == 4
                    and not prim.get("targets")
                    and "KHR_draco_mesh_compression" not in prim.get("extensions", {}),
                    "Use uncompressed static triangles",
                )
                mat = field(j.get("materials", []), prim["material"]) if "material" in prim else {}
                xyz = array(prim["attributes"]["POSITION"], True)
                ids = (
                    array(prim["indices"], False).reshape(-1)
                    if "indices" in prim
                    else np.arange(len(xyz))
                )
                check(len(ids) % 3 == 0 and ids.max() < len(xyz), "Invalid triangle indices")
                tri = ids.reshape(-1, 3)
                if world.determinant() < 0:
                    tri = tri[:, [0, 2, 1]]
                m = np.array(world, dtype=np.float64)
                pts = (xyz @ m[:3, :3].T + m[:3, 3])[:, [0, 2, 1]] * [1, -1, 1]
                check(np.isfinite(pts).all(), "Invalid coordinates")
                yield f"n{i}p{k}", name, label(mat.get("name", "")), pts, tri
        for child in node.get("children", []):
            yield from visit(child, world, depth + 1)

    for i in field(j["scenes"], j.get("scene", 0))["nodes"]:
        yield from visit(i, Matrix.Identity(4), 0)


def enrich_generated(stats, out, opt):
    audit = json.loads((Path(out) / "geometry.json").read_text())
    parts = {p["name"]: p for p in audit["parts"]}
    visibility = audit["visibility"]
    required = set(opt.get("required_groups", []))
    interior = set(opt.get("internal_parts", []))
    for sid, fields in stats["surfaces"].items():
        name = fields["node"]
        p = parts[name]
        key = p["template"]
        fields.update(
            template=key,
            visibility=visibility["parts"][name],
            internal_declared=key in interior or name in interior,
            visual_roughness=opt.get("roughness", {}).get(key),
            surface_class="layered" if fields.get("layers") else p["surface_class"],
            max_edge_mm=p["max_edge_mm"],
            max_aspect_ratio=p["max_aspect_ratio"],
        )
    # Distinguish a required group name from the model's per-part decision.
    for block in stats["parts"]:
        fields = stats["surfaces"][block["surface"]]
        block["group_provenance"] = "required" if block["group"] in required else "inferred"
        block["assignment_source"] = "planner"
        fields["group_provenance"] = block["group_provenance"]
    contacts = []
    for a, b, n in audit["contact_pairs"]:
        ga, gb = parts[a]["group"], parts[b]["group"]
        if ga != gb:
            contacts.append(dict(parts=[a, b], groups=[ga, gb], triangle_intersections=n))
    stats["boundaries"] = dict(
        material_contact_count=len(contacts),
        material_contacts=contacts[:1024],
        conflicting_triangles=visibility["conflicting_triangles"],
        conflicting_triangle_count=visibility["conflicting_triangle_count"],
        checked_volume_pairs=audit["intersections"]["checked_pairs"],
        volume_fault_count=len(audit["intersections"]["faults"]),
        volume_faults=audit["intersections"]["faults"][:128],
        visibility_method=visibility["method"],
    )
    stats["needs_review"] |= bool(
        visibility["conflicting_triangle_count"] or audit["intersections"]["faults"]
    )
    stats["limits"] = [
        "Visibility samples treat all materials as opaque. An unseen surface can be occluded or internal.",
        "Visual roughness is a rendering parameter. Profile identifiers refer to external simulator data.",
        "A requested group specifies a role. Assignment of a specific generated part to it remains a model decision.",
    ]


def run(source, out, opt):
    meta = {}
    if opt.get("generated"):
        meta = json.loads((Path(out) / "construction.json").read_text())["surfaces"]
    raw = Path(source).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    check(
        not opt.get("expected_sha256") or digest == opt["expected_sha256"],
        "Source SHA-256 mismatch",
    )
    material = opt.get("material_groups", {})
    surface = opt.get("surface_groups", {})
    bindings = opt.get("bindings", {})
    ranges = opt.get("regions", [])
    stats = {
        "schema": "localgpt.radar/1",
        "source_sha256": digest,
        "axes": "Blender XYZ, Z up, metres. GLB Y up, metres.",
        "scale_factor": opt.get("scale_factor", 1.0),
        "groups": {},
        "surfaces": {},
        "parts": [],
        "triangles": 0,
        "unresolved_triangles": 0,
        "inferred_triangles": 0,
        "degenerate_triangles": 0,
        "missing_profile_groups": [],
        "verification": {},
    }
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.scene.unit_settings.system = "METRIC"

    def branch(name, parent, col):
        dest = bpy.data.collections.new(name)
        col.children.link(dest)
        o = bpy.data.objects.new(name, None)
        dest.objects.link(o)
        o.parent = parent
        o.empty_display_type = "PLAIN_AXES"
        o.empty_display_size = 0.001
        return o, dest

    root, col = branch("Radar", None, bpy.context.scene.collection)
    root["source_sha256"] = digest
    root["schema"] = stats["schema"]
    families = {}
    groups = {}
    by_leaf = {}
    used = set()

    def resource(g):
        if g in groups:
            return groups[g]
        fam, role = g.split(".")
        check(fam in PALETTE and re.fullmatch("[a-z][a-z0-9_-]{0,23}", role), "Invalid family.role")
        if fam not in families:
            families[fam] = branch(fam, root, col)
            families[fam][0]["radar_family"] = fam
        parent, c = branch(g, *families[fam])
        m = bpy.data.materials.new("RF." + g)
        color = (*PALETTE[fam], 1)
        m.diffuse_color = color
        m.use_nodes = True
        m.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = color
        key = g if g in bindings else fam
        profile = bindings.get(key)
        if profile:
            used.add(key)
        if not profile:
            stats["missing_profile_groups"].append(g)
        for obj in [parent, m]:
            obj["radar_group"] = g
            obj["radar_family"] = fam
            if profile:
                obj["profile_ref"] = profile
        stats["groups"][g] = dict(
            family=fam, role=role, material=m.name, profile_ref=profile, triangles=0, parts=0
        )
        stats["groups"][g].update(
            binding_source=("group" if key == g else "family") if profile else "unbound",
            binding_selector=key if profile else None,
        )
        groups[g] = parent, c, m
        return groups[g]

    lo = np.full(3, np.inf)
    hi = -lo
    names = set()
    for sid, name, mat, xyz, faces in parse(raw):
        n = len(faces)
        stats["triangles"] += n
        check(stats["triangles"] <= 1000000, "Maximum one million triangles per scene")
        names.add(mat)
        if sid in surface:
            g, origin = surface[sid], "surface"
        elif mat in material:
            g, origin = material[mat], "material"
        else:
            g, origin = auto(mat, name)
        blocks = []
        a = 0
        for r in sorted([r for r in ranges if r["surface"] == sid], key=lambda r: r["start"]):
            check(
                a <= r["start"] < r["end"] <= n, "Overlapping or invalid triangle range for " + sid
            )
            if a < r["start"]:
                blocks.append((a, r["start"], g, origin))
            blocks.append((r["start"], r["end"], r["group"], "region"))
            a = r["end"]
        if a < n:
            blocks.append((a, n, g, origin))
        if opt.get("generated"):
            check(name in meta, "Missing surface metadata " + name)
        fields = meta.get(name, dict(shading="unspecified", representation="triangles"))
        stats["surfaces"][sid] = dict(node=name, material=mat, triangles=n, **fields)
        xyz = (xyz * stats["scale_factor"]).astype(np.float32)
        check(
            np.isfinite(xyz).all() and np.abs(xyz).max() < 1e9, "Coordinates exceed supported range"
        )
        for k, (a, b, group, method) in enumerate(blocks):
            check(len(by_leaf) < 2048, "Too many surface patches (maximum 2048)")
            parent, c, m = resource(group)
            indices, local = np.unique(faces[a:b].reshape(-1), return_inverse=True)
            points = xyz[indices]
            tri = local.reshape(-1, 3).astype(np.int32)
            lo = np.minimum(lo, points.min(0))
            hi = np.maximum(hi, points.max(0))
            # Do not silently drop faces. Report bad geometry on the exact payload.
            v = points[tri].astype(np.float64)
            area2 = np.linalg.norm(np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0]), axis=1)
            stats["degenerate_triangles"] += int((area2 <= 2e-12).sum())
            part_id = sid + "b" + str(k)
            leaf = part_id + " " + name.encode("utf-8")[:38].decode("utf-8", "ignore")
            mesh = bpy.data.meshes.new(leaf)
            mesh.vertices.add(len(points))
            mesh.vertices.foreach_set("co", points.ravel())
            mesh.loops.add(3 * len(tri))
            mesh.loops.foreach_set("vertex_index", tri.ravel())
            mesh.polygons.add(len(tri))
            mesh.polygons.foreach_set("loop_start", np.arange(0, 3 * len(tri), 3, dtype=np.int32))
            mesh.update(calc_edges=True)
            mesh.materials.append(m)
            obj = bpy.data.objects.new(leaf, mesh)
            c.objects.link(obj)
            obj.parent = parent
            obj["radar_group"] = group
            obj["source_surface"] = sid
            obj["part_id"] = part_id
            obj["source_start"] = a
            obj["source_end"] = b
            obj["assignment"] = method
            if group.startswith("unknown."):
                stats["unresolved_triangles"] += b - a
            if method == "inferred":
                stats["inferred_triangles"] += b - a
            stats["groups"][group]["parts"] += 1
            stats["groups"][group]["triangles"] += b - a
            stats["parts"].append(
                dict(
                    id=part_id,
                    object=obj.name,
                    surface=sid,
                    start=a,
                    end=b,
                    group=group,
                    assignment=method,
                )
            )
            block = stats["parts"][-1]
            block["group_provenance"] = (
                "unknown"
                if group.startswith("unknown.")
                else "inferred"
                if method == "inferred"
                else "explicit"
            )
            block["assignment_source"] = method
            block["binding_source"] = stats["groups"][group]["binding_source"]
            by_leaf[part_id] = (group, v)
    check(by_leaf, "No geometry in the selected scene")
    check(not set(material) - names, "No match for material selector")
    check(
        not (set(surface) | {r["surface"] for r in ranges}) - set(stats["surfaces"]),
        "No match for surface selector",
    )
    check(not set(bindings) - used, "Unused profile selector")
    stats["dimensions_m"] = (hi - lo).tolist()
    stats["needs_review"] = bool(
        stats["unresolved_triangles"]
        or stats["inferred_triangles"]
        or stats["degenerate_triangles"]
        or stats["missing_profile_groups"]
    )
    if opt.get("generated"):
        enrich_generated(stats, out, opt)
    stats["simulation_validated"] = False
    check(
        sum(v["triangles"] for v in stats["groups"].values()) == stats["triangles"],
        "Coverage mismatch",
    )
    if opt.get("strict"):
        violations = []
        for key in (
            "unresolved_triangles",
            "inferred_triangles",
            "degenerate_triangles",
            "missing_profile_groups",
        ):
            if stats[key]:
                violations.append(key + "=" + str(stats[key]))
        check(not violations, "Strict failure: " + ", ".join(violations))
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                sp = area.spaces.active
                sp.shading.color_type = "MATERIAL"
                sp.overlay.show_extras = False
                sp.region_3d.view_distance = max(max(hi - lo) * 2, 0.01)
                sp.region_3d.view_location = (hi + lo) / 2
                sp.clip_start = 0.0005
                sp.clip_end = max(1000, max(hi - lo) * 10)
    out = Path(out)
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "radar.blend"), compress=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out / "radar.glb"),
        export_format="GLB",
        export_extras=True,
        export_yup=True,
        export_normals=False,
        export_texcoords=False,
    )
    for ext in ["blend", "glb"]:
        path = out / ("radar." + ext)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if ext == "blend":
            bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        else:
            bpy.ops.import_scene.gltf(filepath=str(path), merge_vertices=False)
        seen = set()
        materials = {}
        for obj in bpy.context.scene.objects:
            if obj.type != "MESH":
                continue
            key = obj.get("part_id")
            check(key in by_leaf and key not in seen, "Lost or duplicate part ID")
            seen.add(key)
            g, wanted = by_leaf[key]
            p = obj.parent
            check(
                p
                and p.get("radar_group") == g
                and p.parent
                and p.parent.get("radar_family") == g.split(".")[0]
                and p.parent.parent
                and p.parent.parent.get("source_sha256") == digest,
                "Hierarchy mismatch",
            )
            check(len(obj.data.materials) == 1 and obj.get("radar_group") == g, "Wrong assignment")
            m = obj.data.materials[0]
            check(
                m == materials.setdefault(g, m)
                and m.name == "RF." + g
                and m.get("profile_ref") == stats["groups"][g]["profile_ref"],
                "Lost shared material or profile",
            )
            if ext == "blend":
                check(obj.users_collection[0].name == g, "Missing group collection")
            me = obj.data
            check(
                len(me.polygons) == len(wanted) and len(me.loops) == 3 * len(wanted),
                "Lost triangles",
            )
            data = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get("co", data)
            ids = np.empty(len(me.loops), np.int32)
            me.loops.foreach_get("vertex_index", ids)
            pos = data.reshape(-1, 3)[ids]
            transform = np.asarray(obj.matrix_world)
            actual = (pos @ transform[:3, :3].T + transform[:3, 3]).reshape(-1, 3, 3)
            check(
                np.allclose(actual, wanted, rtol=1e-6, atol=1e-7), "World triangles changed: " + key
            )
        check(len(seen) == len(by_leaf), "Lost parts")
        stats["verification"][ext] = dict(
            parts=len(seen),
            shared_materials=len(materials),
            world_triangles_checked=stats["triangles"],
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
    (out / "radar.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False))
    print("RADAR verified", stats["triangles"], len(stats["groups"]))
