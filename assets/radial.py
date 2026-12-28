"""Generate one radial manifold from a static GLB in a fresh Blender process."""

import hashlib
import json
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree


def _radial_require(ok, text):
    if not ok:
        raise ValueError("Radial fit: " + text)


def _radial_sphere():
    """Each split retains the previous level as a prefix for coarse tests."""
    t = (1 + math.sqrt(5)) / 2
    v = np.array(
        [
            [-1, t, 0],
            [1, t, 0],
            [-1, -t, 0],
            [1, -t, 0],
            [0, -1, t],
            [0, 1, t],
            [0, -1, -t],
            [0, 1, -t],
            [t, 0, -1],
            [t, 0, 1],
            [-t, 0, -1],
            [-t, 0, 1],
        ],
        float,
    )
    v /= np.linalg.norm(v, axis=1)[:, None]
    f = np.array(
        [
            [0, 11, 5],
            [0, 5, 1],
            [0, 1, 7],
            [0, 7, 10],
            [0, 10, 11],
            [1, 5, 9],
            [5, 11, 4],
            [11, 10, 2],
            [10, 7, 6],
            [7, 1, 8],
            [3, 9, 4],
            [3, 4, 2],
            [3, 2, 6],
            [3, 6, 8],
            [3, 8, 9],
            [4, 9, 5],
            [2, 4, 11],
            [6, 2, 10],
            [8, 6, 7],
            [9, 8, 1],
        ],
        np.int32,
    )
    for _ in range(5):
        edge = np.stack((f, np.roll(f, -1, axis=1)), axis=2).reshape(-1, 2)
        edge.sort(axis=1)
        pairs, idx = np.unique(edge, axis=0, return_inverse=True)
        a, b, c = f.T
        x, y, z = idx.reshape(-1, 3).T + len(v)
        mid = v[pairs[:, 0]] + v[pairs[:, 1]]
        v = np.vstack((v, mid / np.linalg.norm(mid, axis=1)[:, None]))
        f = np.vstack((np.c_[a, x, z], np.c_[b, y, x], np.c_[c, z, y], np.c_[x, y, z]))
    # Directed edges in consistent outward winding visit each neighbor once.
    i = f.ravel()
    j = np.roll(f, -1, axis=1).ravel()
    order = np.argsort(i)
    count = np.bincount(i)
    neighbors = np.full((len(v), 6), -1, dtype=np.int32)
    neighbors[i[order], np.arange(len(i)) - np.repeat(np.cumsum(count) - count, count)] = j[order]
    return v, f, neighbors


def _radial_source(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(path), merge_vertices=False)
    bpy.context.view_layer.update()
    objects = []
    points = []
    faces = []
    nv = nt = 0
    for o in bpy.context.scene.objects:
        if o.type != "MESH" or not len(o.data.polygons):
            continue
        mesh = o.data
        mesh.calc_loop_triangles()
        _radial_require(
            nt + len(mesh.loop_triangles) <= 1000000 and nv + len(mesh.vertices) <= 3000000,
            "reference exceeds geometry budget",
        )
        p = np.empty((len(mesh.vertices), 3), np.float32)
        mesh.vertices.foreach_get("co", p.ravel())
        matrix = np.array(o.matrix_world, dtype=np.float64)
        points.append(p @ matrix[:3, :3].T + matrix[:3, 3])
        f = np.empty((len(mesh.loop_triangles), 3), np.int32)
        mesh.loop_triangles.foreach_get("vertices", f.ravel())
        faces.append(f + nv)
        objects.append((mesh, nt, nt + len(f)))
        nv += len(p)
        nt += len(f)
    _radial_require(nt > 0, "empty mesh")
    v = np.concatenate(points)
    f = np.concatenate(faces)
    _radial_require(np.isfinite(v).all(), "invalid coordinates")
    lo, hi = v.min(0), v.max(0)
    width = float(max(hi - lo))
    _radial_require(
        width > 1.0e-9 and min(hi - lo) > 0.10 * width, "flat or excessively elongated source"
    )
    v = (v - (lo + hi) * 0.5) / width
    return v, f, objects, (hi - lo) / width


def _radial_cast(tree, origin, dirs):
    radii = np.zeros(len(dirs))
    indices = np.full(len(dirs), -1, dtype=int)
    for i, (p, d) in enumerate(zip((origin + 2 * dirs).tolist(), (-dirs).tolist())):
        _, _, j, distance = tree.ray_cast(p, d, 2.0)
        if j is not None and distance < 1.999999:
            radii[i] = 2.0 - distance
            indices[i] = j
    return radii, indices


def _radial_center(tree, dirs, size, samples):
    mid = np.clip(np.median(samples, axis=0), -0.18 * size, 0.18 * size)
    candidates = [np.zeros(3), mid, mid * 0.5]
    for axis in np.eye(3):
        for sign in (-1, 1):
            candidates.append(mid + sign * size * 0.10 * axis)
    best = None
    for center in candidates:
        clearance = tree.find_nearest(center)[3]
        if clearance < 0.025 * min(size):
            continue
        radii, _ = _radial_cast(tree, center, dirs)
        seen = radii > 0
        if seen.mean() < 0.60:
            continue
        # Prefer broad coverage, then favor centers with room to sample
        # small details. A ray crossing separated layers can hide concavities.
        inner = np.array([tree.ray_cast(center, d)[3] or 0.0 for d in dirs.tolist()])
        multi = ((radii - inner) > np.maximum(0.018, 0.1 * radii)).mean()
        score = (
            seen.mean()
            - 0.45 * multi
            + 0.22 * clearance / min(size)
            - 0.07 * np.linalg.norm(center / size)
        )
        if best is None or score > best[0]:
            best = (score, center, float(multi))
    _radial_require(best is not None, "insufficient radial coverage around a central point")
    _radial_require(best[2] < 0.24, "too many rays crossing multiple separated surfaces")
    return best[1], best[2]


def _radial_caps(samples, center, dirs, axes):
    # Every projected point is bounded by the supporting halfspaces of the
    # source. Limit unobserved lengths to that envelope, avoiding bulging caps.
    support = np.max(np.einsum("ij,kj->ik", samples - center, axes), axis=0)
    _radial_require(support.min() > 1e-4, "sampling center is outside reference support")
    caps = np.empty(len(dirs))
    for k in range(0, len(dirs), 1024):
        dot = np.einsum("ij,kj->ik", dirs[k : k + 1024], axes)
        caps[k : k + 1024] = (support / np.maximum(dot, 1.0e-8)).min(1)
    return caps


def _radial_fill(data, known, neighbors):
    """Propagate only into gaps. Keep all observed values fixed."""
    missing = np.flatnonzero(~known)
    if not len(missing):
        return data
    values = data.copy()
    ok = known.copy()
    table = neighbors[missing]
    valid = table >= 0
    for _ in range(128):
        mask = valid & ok[table]
        count = mask.sum(1)
        ready = (count > 0) & ~ok[missing]
        if not ready.any():
            break
        ids = missing[ready]
        values[ids] = (values[table[ready]] * mask[ready, :, None]).sum(1) / count[ready, None]
        ok[ids] = True
        if ok.all():
            break
    _radial_require(ok.all(), "unreachable hole in sampled surface")
    meanweights = valid / valid.sum(1)[:, None]
    for _ in range(64):
        values[missing] = np.einsum("ij,ijk->ik", meanweights, values[table])
    return values


def _radial_barycentric(tri, loc):
    a = tri[:, 1] - tri[:, 0]
    b = tri[:, 2] - tri[:, 0]
    p = loc - tri[:, 0]

    def dot(left, right):
        return np.einsum("ij,ij->i", left, right)

    aa = dot(a, a)
    ab = dot(a, b)
    bb = dot(b, b)
    ap = dot(a, p)
    bp = dot(b, p)
    det = np.maximum(aa * bb - ab * ab, 1e-28)
    u = (bb * ap - ab * bp) / det
    v = (aa * bp - ab * ap) / det
    weights = np.clip(np.c_[1 - u - v, u, v], 0, 1)
    return weights / weights.sum(1)[:, None]


def _radial_texture(image, uv, extension):
    w, h = image.size
    _radial_require(0 < w * h <= 16777216 and image.channels == 4, "unsupported base-color image")
    pixels = np.empty(w * h * 4, np.float32)
    image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(h, w, 4)
    # Byte images expose encoded values through pixels.foreach_get.
    # Convert sRGB samples to scene-linear RGB *before* bilinear filtering.
    decode = not image.is_float and image.colorspace_settings.name == "sRGB"
    xy = uv * [w, h] - 0.5
    i, j = np.floor(xy).astype(np.int64).T
    fx, fy = (xy - np.floor(xy)).T

    def read(x, y):
        rgb = (
            pixels[y % h, x % w, :3]
            if extension == "REPEAT"
            else pixels[np.clip(y, 0, h - 1), np.clip(x, 0, w - 1), :3]
        )
        if decode:
            return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
        return rgb

    return (1 - fy[:, None]) * ((1 - fx[:, None]) * read(i, j) + fx[:, None] * read(i + 1, j)) + fy[
        :, None
    ] * ((1 - fx[:, None]) * read(i, j + 1) + fx[:, None] * read(i + 1, j + 1))


def _radial_colors(objects, indices, weights, neighbors, report):
    rgb = np.zeros((len(indices), 3))
    known = np.zeros(len(indices), bool)
    ntex = nvert = 0
    for mesh, start, end in objects:
        ids = np.flatnonzero((indices >= start) & (indices < end))
        if not len(ids):
            continue
        tri = [mesh.loop_triangles[int(indices[i] - start)] for i in ids]
        materials = np.array([f.material_index for f in tri])
        loops = np.array([f.loops[:] for f in tri])
        for number in np.unique(materials):
            if number >= len(mesh.materials):
                continue
            material = mesh.materials[int(number)]
            if not material or not material.node_tree:
                continue
            bsdf = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if not bsdf or not bsdf.inputs["Base Color"].is_linked:
                continue
            node = bsdf.inputs["Base Color"].links[0].from_node
            which = materials == number
            dest = ids[which]
            if node.type == "TEX_IMAGE" and node.image and node.extension in ("EXTEND", "REPEAT"):
                layer = mesh.uv_layers.active
                if node.inputs["Vector"].is_linked:
                    uv_node = node.inputs["Vector"].links[0].from_node
                    if uv_node.type != "UVMAP":
                        continue
                    if uv_node.uv_map:
                        layer = mesh.uv_layers.get(uv_node.uv_map)
                if layer is None:
                    continue
                uv = np.empty((len(layer.data), 2), np.float32)
                layer.data.foreach_get("uv", uv.ravel())
                xy = np.einsum("ij,ijk->ik", weights[dest], uv[loops[which]])
                if not np.isfinite(xy).all():
                    continue
                rgb[dest] = _radial_texture(node.image, xy, node.extension)
                ntex += len(dest)
            elif node.type in ("VERTEX_COLOR", "ATTRIBUTE"):
                key = getattr(node, "layer_name", None) or getattr(node, "attribute_name", None)
                attr = mesh.color_attributes.get(key) if key else mesh.color_attributes.active_color
                if attr is None or attr.domain not in ("POINT", "CORNER"):
                    continue
                col = np.empty((len(attr.data), 4), np.float32)
                attr.data.foreach_get("color", col.ravel())
                keys = (
                    loops[which]
                    if attr.domain == "CORNER"
                    else np.array([face.vertices[:] for face in tri])[which]
                )
                rgb[dest] = np.einsum("ij,ijk->ik", weights[dest], col[keys, :3])
                nvert += len(dest)
            else:
                continue
            known[dest] = True
    report.update(texture_hits=ntex, vertex_color_hits=nvert, interpolated_colors=0)
    if not known.any() or not np.isfinite(rgb).all() or np.any((indices >= 0) & ~known):
        report["warnings"].append(
            "Incomplete or absent source base color. No RGB attribute generated."
        )
        return None
    if not known.all():
        report["interpolated_colors"] = int((~known).sum())
        report["warnings"].append("Unseen colors are interpolated from neighboring measured hits.")
    return np.round(np.clip(_radial_fill(rgb, known, neighbors), 0, 1), 6).tolist()


def radial_fit(base_dir):
    """Read trellis.glb, emit radial.json, return a compact measurement report."""
    base = Path(base_dir)
    source = base / "trellis.glb"
    hasher = hashlib.sha256()
    with source.open("rb") as f:
        for chunk in iter(lambda: f.read(262144), b""):
            hasher.update(chunk)
    v, faces, objects, size = _radial_source(source)
    tree = BVHTree.FromPolygons(v, faces, all_triangles=True)
    # Stable area-distributed sample for center estimation and fit evidence.
    a, b, c = (v[faces[:, k]] for k in range(3))
    cdf = np.cumsum(np.linalg.norm(np.cross(b - a, c - a), axis=1))
    _radial_require(cdf[-1] > 1.0e-10, "zero-area reference")
    ids = np.searchsorted(cdf, (np.arange(4096) + 0.5) * cdf[-1] / 4096)
    r, t = np.random.default_rng(116).random((2, 4096, 1))
    r = np.sqrt(r)
    samples = a[ids] * (1 - r) + r * (b[ids] * (1 - t) + c[ids] * t)
    del a, b, c, cdf
    unit, triangles, neighbors = _radial_sphere()
    dirs = unit * size
    dirs /= np.linalg.norm(dirs, axis=1)[:, None]
    center, multi = _radial_center(tree, dirs[:642], size, samples)
    radii, indices = _radial_cast(tree, center, dirs)
    hit = indices >= 0
    _radial_require(hit.mean() >= 0.68, "fewer than 68% of surface rays hit")
    _radial_require(
        np.percentile(radii[hit], 1) > 0.035 * min(size), "inadequate interior clearance"
    )
    loc = center + radii[:, None] * dirs
    weights = np.zeros((len(unit), 3))
    weights[hit] = _radial_barycentric(v[faces[indices[hit]]], loc[hit])
    warnings = [
        "One opaque outer surface. Hidden cavities and overhangs cannot be reconstructed by radial sampling."
    ]
    if not hit.all():
        warnings.append(
            "Filled "
            + str(int((~hit).sum()))
            + " missing radial samples by neighbor interpolation bounded by measured support planes."
        )
        caps = _radial_caps(np.vstack((samples, loc[hit])), center, dirs, unit[:642])
        fraction = _radial_fill((radii / caps)[:, None], hit, neighbors)[:, 0]
        radii[~hit] = caps[~hit] * np.clip(fraction[~hit], 0.05, 1.0)
    # Suppress isolated radial outliers without blurring the whole profile.
    idx = np.where(neighbors < 0, np.arange(len(unit))[:, None], neighbors)
    corrected = np.zeros(len(unit), bool)
    for _ in range(3):
        near = radii[idx]
        med = np.median(near, axis=1)
        mad = np.median(abs(near - med[:, None]), axis=1)
        bad = abs(radii - med) > np.maximum(0.012, 4 * mad)
        radii[bad] = med[bad]
        corrected |= bad
    if corrected.any():
        warnings.append(
            "Clamped " + str(int(corrected.sum())) + " isolated radial outliers to a local median."
        )
    # Blend radial lengths only in the two rings either side of observed
    # coverage transitions. A fixed direction and positive lengths retain
    # the manifold topology even at high curvature.
    seam = (hit[idx] != hit[:, None]).any(axis=1)
    delta = np.zeros(len(unit))
    if seam.any():
        near = seam[idx].any(axis=1)
        strength = np.select([seam, near, near[idx].any(axis=1)], [0.65, 0.42, 0.12])
        initial = radii.copy()
        for _ in range(5):
            radii += strength * (radii[idx].mean(axis=1) - radii)
        radii = np.clip(radii, initial - 0.035, initial + 0.035)
        radii[~hit] = np.minimum(caps[~hit], radii[~hit])
        delta = np.abs(radii - initial)
        warnings.append(
            "Softened the coverage transition and two adjacent rings. Distances are in units of the longest reference extent."
        )
    points = center + radii[:, None] * dirs
    lo, hi = points.min(0), points.max(0)
    fit_size = hi - lo
    _radial_require(np.all(fit_size / size > 0.72), "surface misses significant reference extents")
    result_tree = BVHTree.FromPolygons(points, triangles, all_triangles=True)
    errors = np.asarray([result_tree.find_nearest(p)[3] for p in samples.tolist()])
    p95 = float(np.percentile(errors, 95))
    _radial_require(
        p95 < 0.085, "reference surface contains substantial hidden, branched or hollow regions"
    )
    report = dict(
        method="outside-in icosphere with aspect-scaled directions and support-bounded gap filling",
        source_sha256=hasher.hexdigest(),
        source_triangles=len(faces),
        vertices=len(unit),
        triangles=len(triangles),
        rays=len(unit),
        hits=int(hit.sum()),
        coverage=round(float(hit.mean()), 6),
        filled_samples=int((~hit).sum()),
        multiple_layer_fraction=round(multi, 6),
        clamped_outliers=int(corrected.sum()),
        transition_vertices=int((delta > 1e-8).sum()),
        transition_adjusted_hits=int((hit & (delta > 1e-8)).sum()),
        transition_max_displacement=round(float(delta.max()), 7),
        transition_mean_displacement_all_vertices=round(float(delta.mean()), 7),
        reference_to_fit_p95=round(p95, 7),
        reference_extent_fractions=np.round(fit_size / size, 6).tolist(),
        warnings=warnings,
    )
    colors = _radial_colors(objects, indices, weights, neighbors, report)
    vertices = np.round((points - (lo + hi) / 2) / fit_size[0], 8)
    payload = json.dumps(
        dict(vertices=vertices.tolist(), faces=triangles.tolist(), colors=colors, report=report),
        separators=(",", ":"),
        allow_nan=False,
    )
    _radial_require(len(payload.encode()) <= 7000000, "JSON budget exceeded")
    (base / "radial.json").write_text(payload)
    return report
