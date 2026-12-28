"""Measure reference geometry and compare the finished GLB. Runs inside Blender."""

import hashlib
import json
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree


def r6_list(a):
    return np.round(a, 6).tolist()


def r6_digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(262144), b""):
            h.update(chunk)
    return h.hexdigest()


class RefSurface:
    def __init__(self, path):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(path))
        bpy.context.view_layer.update()
        points, faces = [], []
        count = ntri = 0
        for obj in bpy.context.scene.objects:
            if obj.type != "MESH" or not obj.data.polygons:
                continue
            mesh = obj.data
            mesh.calc_loop_triangles()
            ntri += len(mesh.loop_triangles)
            if ntri > 1000000 or count + len(mesh.vertices) > 3000000:
                raise ValueError(
                    "Reference measurements support up to 1M triangles and 3M vertices"
                )
            mat = np.array(obj.matrix_world, dtype=np.float64)
            vertices = np.empty((len(mesh.vertices), 3), np.float32)
            mesh.vertices.foreach_get("co", vertices.ravel())
            points.append(vertices @ mat[:3, :3].T + mat[:3, 3])
            indices = np.empty((len(mesh.loop_triangles), 3), np.int32)
            mesh.loop_triangles.foreach_get("vertices", indices.ravel())
            faces.append(indices + count)
            count += len(vertices)
        if not ntri:
            raise ValueError("Empty reference geometry")
        v = np.concatenate(points)
        f = np.concatenate(faces)
        if not np.isfinite(v).all():
            raise ValueError("Invalid reference vertices")
        lo, hi = v.min(0), v.max(0)
        self.center = (lo + hi) / 2
        self.scale = float((hi - lo).max())
        if self.scale < 1e-10:
            raise ValueError("Reference has zero extent")
        self.size = (hi - lo) / self.scale
        v = (v - self.center) / self.scale
        cross = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        area = np.linalg.norm(cross, axis=1)
        keep = area > 1e-14
        if not keep.any():
            raise ValueError("No valid triangles")
        self.vertices = v
        self.normals = cross[keep] / area[keep, None]
        self.area = area[keep] / 2
        self.faces = f[keep]
        self.tree = BVHTree.FromPolygons(v, self.faces, all_triangles=True)
        self.skipped = int(ntri - len(self.faces))
        self.sha256 = r6_digest(path)

    def sample(self, n):
        rng = np.random.default_rng(5503)
        cdf = np.cumsum(self.area, dtype=np.float64)
        idx = np.searchsorted(cdf, (np.arange(n) + 0.5) * cdf[-1] / n)
        tri = self.vertices[self.faces[idx]]
        a, b = rng.random((2, n, 1))
        a = np.sqrt(a)
        return tri[:, 0] * (1 - a) + a * ((1 - b) * tri[:, 1] + b * tri[:, 2]), idx

    def distances(self, points):
        return np.fromiter((self.tree.find_nearest(p)[3] for p in points.tolist()), dtype=float)


def r6_topology(m):
    # Weld export seams in the measurement copy, leaving both inputs unchanged.
    _, ids, owner = np.unique(
        np.rint(m.vertices * 1e6).astype(np.int32), axis=0, return_index=True, return_inverse=True
    )
    f = owner.reshape(-1)[m.faces]
    edges = np.concatenate((f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]))
    edges.sort(axis=1)
    n = len(ids)
    key = edges[:, 0].astype(np.int64) * n + edges[:, 1]
    order = np.argsort(key)
    key = key[order]
    start = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    copies = np.diff(np.r_[start, len(key)])
    u, v = edges[order[start]].T
    # Vectorized disjoint sets with pointer jumping.
    parent = np.arange(n)
    while True:
        a, b = parent[u], parent[v]
        diff = a != b
        if not diff.any():
            break
        a, b = a[diff], b[diff]
        np.minimum.at(parent, np.maximum(a, b), np.minimum(a, b))
        while (parent[parent] != parent).any():
            parent = parent[parent]
    labels = parent[f[:, 0]]
    areas = np.bincount(labels, weights=m.area)
    groups = np.flatnonzero(areas)
    ranked = groups[np.argsort(-areas[groups])]
    components = []
    for group in ranked[:16]:
        idx = labels == group
        pts = m.vertices[m.faces[idx].ravel()]
        lo, hi = pts.min(0), pts.max(0)
        components.append(
            dict(
                center=r6_list((hi + lo) / 2),
                size=r6_list(hi - lo),
                area_fraction=round(areas[group] / m.area.sum(), 6),
                triangles=int(idx.sum()),
            )
        )
    pos = start[copies == 2]
    na = m.normals[order[pos] % len(f)]
    nb = m.normals[order[pos + 1] % len(f)]
    angle = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", na, nb), -1, 1)))
    lengths = np.linalg.norm(m.vertices[ids[u]] - m.vertices[ids[v]], axis=1)[copies == 2]
    sharp = angle >= 35
    hist = np.histogram(angle, bins=[0, 5, 15, 35, 60, 90, 120, 180], weights=lengths)[0]
    return (
        dict(count=len(groups), largest=components),
        dict(
            boundary_edges=int((copies == 1).sum()),
            nonmanifold_edges=int((copies > 2).sum()),
            sharp_edges=int(sharp.sum()),
            sharp_length=round(float(lengths[sharp].sum()), 6),
            absolute_mean_curvature_integral=round(
                float((np.radians(angle) * lengths).sum() / 2), 6
            ),
            edge_angle_bins_deg=[0, 5, 15, 35, 60, 90, 120, 180],
            lengths_by_angle=r6_list(hist),
        ),
        labels,
        ranked,
    )


def r6_planes(m, points, indices):
    ns = m.normals[indices]
    # Vote using sampled triangle normals and offsets. Grow each winning bin
    # with a 6 degree normal and 0.6% point-to-plane tolerance.
    offset = np.einsum("ij,ij->i", ns, points)
    cells = np.rint(np.c_[ns * 9, offset * 65]).astype(int)
    _, loc, count = np.unique(cells, axis=0, return_index=True, return_counts=True)
    used = np.zeros(len(ns), bool)
    results = []
    for i in loc[np.argsort(-count)[:128]]:
        if used[i]:
            continue
        good = (~used) & ((ns @ ns[i]) > 0.99452) & (np.abs(points @ ns[i] - offset[i]) < 0.006)
        if good.mean() < 0.015:
            continue
        n = ns[good].mean(0)
        n /= np.linalg.norm(n)
        d = float(np.median(points[good] @ n))
        used |= good
        results.append(
            dict(
                normal=r6_list(n),
                offset=round(d, 6),
                center=r6_list(points[good].mean(0)),
                area_fraction=round(float(good.mean()), 5),
                rms=round(float(np.mean((points[good] @ n - d) ** 2) ** 0.5), 6),
            )
        )
        if len(results) >= 12:
            break
    return sorted(results, key=lambda x: -x["area_fraction"])


def r6_cylinders(m, points, indices, labels, ranked):
    # Fit the projected boundary in world and principal-axis frames.
    fits = []
    for component in ranked[:8]:
        selected = indices[labels[indices] == component]
        if len(selected) < 100:
            continue
        ns = m.normals[selected]
        tri = m.vertices[m.faces[selected]]
        p = tri.mean(1)
        bases = np.vstack(
            [np.eye(3), np.linalg.eigh(np.cov(p.T))[1].T, np.linalg.eigh(ns.T @ ns)[1].T]
        )
        accepted = []
        for axis in bases:
            if any(abs(axis @ n) > 0.999 for n in accepted):
                continue
            if axis[np.argmax(abs(axis))] < 0:
                axis = -axis
            side = np.abs(ns @ axis) < 0.1
            if side.mean() < 0.12:
                continue
            ex = np.cross(axis, np.eye(3)[np.argmin(abs(axis))])
            ex /= np.linalg.norm(ex)
            frame = np.array([ex, np.cross(axis, ex)])
            # A flat polygon with all corners at equal radii is not evidence
            # of a cylindrical side. Test azimuthal coverage of side normals.
            az = np.arctan2(*(ns[side] @ frame.T).T)
            if np.count_nonzero(np.histogram(az, bins=32, range=(-math.pi, math.pi))[0]) < 12:
                continue
            verts = tri[side].reshape(-1, 3)
            xy = verts @ frame.T
            rows = np.c_[2 * xy, np.ones(len(xy))]
            q = np.sum(xy**2, axis=1)
            fit = np.linalg.lstsq(rows, q, rcond=None)[0]
            rad = float(max(0, fit[2] + fit[:2] @ fit[:2]) ** 0.5)
            if rad < 0.001:
                continue
            residual = np.linalg.norm(xy - fit[:2], axis=1) - rad
            error = float(np.mean(residual**2) ** 0.5)
            if error > rad * 0.055:
                continue
            z = verts @ axis
            height = float(np.ptp(z))
            if height < 0.002:
                continue
            accepted.append(axis)
            center = fit[:2] @ frame + axis * (z.min() + z.max()) / 2
            fits.append(
                dict(
                    axis=r6_list(axis),
                    center=r6_list(center),
                    diameter=round(rad * 2, 6),
                    length=round(height, 6),
                    radial_rms=round(error, 6),
                    side_area_fraction=round(float(side.sum() / len(indices)), 6),
                )
            )
    for candidate in r6_partial_cylinders(m, points, indices):
        if not any(
            abs(np.dot(fit["axis"], candidate["axis"])) > 0.99
            and abs(fit["diameter"] - candidate["diameter"]) < 0.01
            and np.linalg.norm(np.subtract(fit["center"], candidate["center"])) < 0.03
            for fit in fits
        ):
            fits.append(candidate)
    return sorted(fits, key=lambda x: -x["side_area_fraction"])


def r6_partial_cylinders(m, points, indices):
    """Bounded circle hypotheses for axial tubes meeting unrelated surfaces."""
    rng = np.random.default_rng(5504)
    fits = []
    ns = m.normals[indices]
    for axis in range(3):
        side = np.abs(ns[:, axis]) < 0.22
        if side.sum() < 220:
            continue
        coords = np.arange(3) != axis
        xy = points[side][:, coords]
        normal = ns[side][:, coords]
        z = points[side, axis]
        # Three-point RANSAC in the perpendicular projection. Reserve a
        # bounded subset of points for screening, then fit all inliers.
        a, b, c = xy[rng.integers(len(xy), size=(3, 384))]
        u, v = b - a, c - a
        det = 2 * (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
        ok = abs(det) > 0.0001
        u, v, det, a = u[ok], v[ok], det[ok], a[ok]
        u2, v2 = (u * u).sum(1), (v * v).sum(1)
        centers = (
            a + np.c_[(v[:, 1] * u2 - u[:, 1] * v2) / det, (u[:, 0] * v2 - v[:, 0] * u2) / det]
        )
        radii = np.linalg.norm(centers - a, axis=1)
        ok = (radii > 0.01) & (radii < 0.72)
        centers, radii = centers[ok], radii[ok]
        test = rng.choice(len(xy), size=min(512, len(xy)), replace=False)
        dp = xy[test, None, :] - centers[None, :, :]
        radial = np.linalg.norm(dp, axis=2)
        aligned = abs((dp * normal[test, None, :]).sum(2)) > 0.93 * radial
        support = (aligned & (abs(radial - radii) < np.maximum(0.0025, radii * 0.035))).sum(0)
        for j in np.argsort(-support)[:14]:
            center, radius = centers[j], radii[j]
            if support[j] < 0.05 * len(test):
                continue
            for _ in range(3):
                delta = xy - center
                d = np.linalg.norm(delta, axis=1)
                mask = (abs(d - radius) < max(0.0025, radius * 0.035)) & (
                    abs((delta * normal).sum(1)) > 0.93 * d
                )
                if mask.sum() < 0.024 * len(points):
                    break
                rows = np.c_[2 * xy[mask], np.ones(mask.sum())]
                fit = np.linalg.lstsq(rows, np.sum(xy[mask] ** 2, axis=1), rcond=None)[0]
                center = fit[:2]
                radius = float(max(0, fit[2] + center @ center) ** 0.5)
            if mask.sum() < 0.024 * len(points) or not 0.01 < radius < 0.72:
                continue
            angle = np.arctan2(*(xy[mask] - center).T)
            low, high = np.percentile(z[mask], [1, 99])
            if high - low < max(0.015, 0.38 * radius):
                continue
            grid = np.histogram2d(
                z[mask], angle, bins=(6, 24), range=((low, high), (-math.pi, math.pi))
            )[0]
            if (grid.sum(0) > 0).sum() < 17 or ((grid > 0).sum(1) >= 6).sum() < 5:
                continue
            mid = np.zeros(3)
            mid[coords] = center
            mid[axis] = (low + high) * 0.5
            rms = float(np.mean((np.linalg.norm(xy[mask] - center, axis=1) - radius) ** 2) ** 0.5)
            fits.append(
                dict(
                    axis=r6_list(np.eye(3)[axis]),
                    center=r6_list(mid),
                    diameter=round(radius * 2, 6),
                    length=round(float(high - low), 6),
                    radial_rms=round(rms, 6),
                    partial=True,
                    side_area_fraction=round(mask.sum() / len(points), 6),
                )
            )
            break
    return fits


def r6_sections(m):
    # Intersect triangle edges with interior planes. Section width and depth
    # are envelopes, which can include gaps between disconnected surfaces.
    out = {}
    triangles = m.vertices[m.faces]
    low, high = triangles.min(1), triangles.max(1)
    for k, axis in enumerate("XYZ"):
        result = []
        for z in np.linspace(-0.48, 0.48, 9) * m.size[k]:
            row = triangles[(low[:, k] <= z) & (high[:, k] > z)]
            if not len(row):
                continue
            crossed = []
            for i in range(3):
                a, b = row[:, i], row[:, i - 1]
                mask = (a[:, k] > z) != (b[:, k] > z)
                a, b = a[mask], b[mask]
                t = (z - a[:, k]) / (b[:, k] - a[:, k])
                crossed.append(a + t[:, None] * (b - a))
            cut = np.concatenate(crossed)
            lo, hi = cut.min(0), cut.max(0)
            result.append(
                dict(at=round(float(z), 6), center=r6_list((hi + lo) / 2), size=r6_list(hi - lo))
            )
        out[axis] = result
    return out


def r6_extract(path):
    m = RefSurface(path)
    points, indices = m.sample(8192)
    components, edges, labels, ranked = r6_topology(m)
    planes = r6_planes(m, points, indices)
    cylinders = r6_cylinders(m, points, indices, labels, ranked)
    sections = r6_sections(m)
    symmetry = {}
    for i, axis in enumerate("XYZ"):
        reflected = points[::4].copy()
        reflected[:, i] *= -1
        dist = m.distances(reflected)
        symmetry[axis] = dict(
            rms=round(float(np.mean(dist**2) ** 0.5), 6),
            within_one_percent=round(float(np.mean(dist < 0.01)), 5),
        )
    planner = dict(
        frame="Centered Blender XYZ, +Z up. Multiply all lengths by planned longest dimension in mm. Fits are approximate.",
        size=r6_list(m.size),
        mirror_rms={k: v["rms"] for k, v in symmetry.items()},
        components=components["count"],
        major_bounds=[dict(center=g["center"], size=g["size"]) for g in components["largest"][:4]],
        planes=planes[:4],
        cylinder_candidates=cylinders[:3],
        envelope_loft_z_cx_cy_w_d=[
            [s["at"]] + s["center"][:2] + s["size"][:2] for s in sections["Z"]
        ],
        sharp_length_fraction=round(
            edges["sharp_length"] / max(1e-7, sum(edges["lengths_by_angle"])), 5
        ),
    )
    return dict(
        schema="localgpt.features/1",
        sha256=m.sha256,
        origin_raw=r6_list(m.center),
        longest_raw=m.scale,
        skipped_degenerate=m.skipped,
        planner=planner,
        planes=planes,
        cylinders=cylinders,
        sections=sections,
        components=components,
        dihedrals=edges,
        symmetry=symmetry,
    )


def r6_silhouette(m, direction, up, resolution=112):
    look = np.array(direction, dtype=float)
    look /= np.linalg.norm(look)
    u = np.cross(look, up)
    u /= np.linalg.norm(u)
    v = np.cross(u, look)
    # A cube of side 1 centered at the origin fits the seed view.
    span = max(abs(u).sum(), abs(v).sum())
    steps = ((np.arange(resolution) + 0.5) / resolution - 0.5) * span
    origins = (steps[:, None, None] * u + steps[None, :, None] * v - look * 2).reshape(-1, 3)
    ray = m.tree.ray_cast
    unit = look.tolist()
    return np.fromiter((ray(o, unit)[0] is not None for o in origins.tolist()), dtype=bool)


def r6_compare(source, asset):
    ref, gen = RefSurface(source), RefSurface(asset)
    a, _ = ref.sample(4096)
    b, _ = gen.sample(4096)
    trials = []
    for i in range(4):
        s, c = (0, 1, 0, -1)[i], (1, 0, -1, 0)[i]
        R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=float)
        forward = gen.distances(a @ R)
        backward = ref.distances(b @ R.T)
        rms = float(np.mean(np.r_[forward, backward] ** 2) ** 0.5)
        trials.append((rms, 90 * i, R, forward, backward))
    rms, yaw, R, forward, backward = min(trials, key=lambda t: (round(t[0], 7), t[1]))
    views = {}
    for label, direction, up in [
        ("front", [0, 1, 0], [0, 0, 1]),
        ("side", [-1, 0, 0], [0, 0, 1]),
        ("top", [0, 0, -1], [0, 1, 0]),
        ("diagonal", [1, 1, -1], [0, 0, 1]),
        ("opposite", [-1, 1, -1], [0, 0, 1]),
    ]:
        target = r6_silhouette(ref, direction, up)
        actual = r6_silhouette(gen, direction @ R, up @ R)
        # Exclude projections that miss both meshes entirely.
        union = int((target | actual).sum())
        if union:
            views[label] = dict(
                iou=round(float((target & actual).sum() / union), 6),
                missing_pixels=int((target & ~actual).sum()),
                extra_pixels=int((actual & ~target).sum()),
            )
    if not views:
        raise ValueError("Neither mesh resolved in the sampled projections")
    return dict(
        schema="localgpt.fidelity/1",
        reference_sha256=ref.sha256,
        asset_sha256=gen.sha256,
        alignment_yaw_deg=yaw,
        reference_size=r6_list(ref.size),
        aligned_asset_size=r6_list(np.abs(R) @ gen.size),
        normalized_rms=round(rms, 7),
        mean_iou=round(sum(x["iou"] for x in views.values()) / len(views), 6),
        reference_to_asset_p95=round(float(np.percentile(forward, 95)), 7),
        asset_to_reference_p95=round(float(np.percentile(backward, 95)), 7),
        samples_per_mesh=len(a),
        grid=112,
        views=views,
        limits=[
            "Independent bounding-box centering and longest-axis normalization, upright Z, yaw in 90 degree steps.",
            "Sampled geometry only. Occluded and interior faces affect distance. Small features may miss rays.",
            "Compares reconstruction geometry, not ground truth or absolute scale.",
        ],
    )


def reference6_run(mode, base_dir):
    base = Path(base_dir)
    source = base / "trellis.glb"
    if mode == "extract":
        report = r6_extract(source)
        name = "features.json"
    elif mode == "compare":
        report = r6_compare(source, base / "asset.glb")
        name = "fidelity.json"
    else:
        raise ValueError("Unknown reference operation")
    (base / name).write_text(json.dumps(report, indent=2, allow_nan=False))
    return report
