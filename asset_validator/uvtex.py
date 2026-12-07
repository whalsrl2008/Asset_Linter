"""UV and texture measurements on MeshData, per material."""

import numpy as np

from .geometry import components

MAP_SOCKETS = ("Base Color", "Metallic", "Roughness", "Normal")
NON_COLOR = {"Non-Color", "Linear", "Raw", "Linear Rec.709"}


# MARK: textures

def linked_image(node, socket_name):
    """The image feeding a Principled BSDF socket, through Separate Color or Normal Map nodes."""
    socket = node.inputs.get(socket_name)
    if socket is None or not socket.is_linked:
        return None
    n = socket.links[0].from_node
    for _ in range(5):
        if n.bl_idname == 'ShaderNodeTexImage':
            return n.image
        inputs = [i for i in n.inputs if i.is_linked]
        if not inputs:
            return None
        n = (inputs[-1] if n.bl_idname == 'ShaderNodeNormalMap' else inputs[0]).links[0].from_node
    return n.image if n.bl_idname == 'ShaderNodeTexImage' else None


def pixels(image):
    a = np.empty(image.size[0] * image.size[1] * image.channels, np.float32)
    image.pixels.foreach_get(a)
    return a.reshape(image.size[1], image.size[0], image.channels)


def material_maps(material):
    """{socket: image} for the material's Principled BSDF."""
    if material is None or not material.use_nodes:
        return {}
    bsdf = next((n for n in material.node_tree.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled'), None)
    if bsdf is None:
        return {}
    return {s: im for s in MAP_SOCKETS if (im := linked_image(bsdf, s)) is not None}


def texture_report(md, cache):
    """Per material: maps, sizes, colour spaces, file formats; constant maps and their GPU memory share."""
    mats = {}
    images = {}
    for k, name in enumerate(md.materials):
        maps = material_maps(md.mesh.materials[k])
        mats[name] = maps
        for im in maps.values():
            images[im.name] = im
    constant = {}
    total_bytes = waste_bytes = 0
    for name, im in images.items():
        if not im.size[0]:
            continue
        px = pixels(im)
        cache[name] = px
        b = im.size[0] * im.size[1] * 4
        total_bytes += b
        span = px.reshape(-1, px.shape[-1]).max(0) - px.reshape(-1, px.shape[-1]).min(0)
        if np.all(span < 1e-3):
            constant[name] = True
            waste_bytes += b
    return {
        "maps": mats,
        "images": images,
        "constant": constant,
        "waste_pct": waste_bytes / total_bytes * 100 if total_bytes else 0.0,
    }


# MARK: UV

def _raster(tuv, res, count=None, chunk=1500):
    """Generator over chunks. Rasterizes UV triangles (n,3,2) at res x res; pixel centres strictly inside count.
    Yields progress; returns the coverage count."""
    cnt = np.zeros((res, res), np.uint16) if count is None else count
    p = tuv * res
    lo = np.floor(p.min(1)).astype(np.int64)
    hi = np.ceil(p.max(1)).astype(np.int64)
    lo = np.clip(lo, 0, res)
    hi = np.clip(hi, 0, res)
    for start in range(0, len(p), chunk):
        for t in range(start, min(start + chunk, len(p))):
            x0, y0 = lo[t]
            x1, y1 = hi[t]
            if x1 <= x0 or y1 <= y0:
                continue
            (ax, ay), (bx, by), (cx, cy) = p[t]
            d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(d) < 1e-12:
                continue
            xs = np.arange(x0, x1) + 0.5
            ys = (np.arange(y0, y1) + 0.5)[:, None]
            l1 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / d
            l2 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / d
            inside = (l1 > 0) & (l2 > 0) & (l1 + l2 < 1)
            cnt[y0:y1, x0:x1] += inside
        yield (start + chunk) / max(len(p), 1)
    return cnt


def _touches_overlap(tuv, res, cnt):
    out = []
    p = tuv * res
    for t in range(len(p)):
        x0, y0 = np.clip(np.floor(p[t].min(0)).astype(int), 0, res)
        x1, y1 = np.clip(np.ceil(p[t].max(0)).astype(int), 0, res)
        if x1 <= x0 or y1 <= y0 or not (cnt[y0:y1, x0:x1] > 1).any():
            continue
        (ax, ay), (bx, by), (cx, cy) = p[t]
        d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(d) < 1e-12:
            continue
        xs = np.arange(x0, x1) + 0.5
        ys = (np.arange(y0, y1) + 0.5)[:, None]
        l1 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / d
        l2 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / d
        inside = (l1 > 0) & (l2 > 0) & (l1 + l2 < 1)
        if (cnt[y0:y1, x0:x1][inside] > 1).any():
            out.append(t)
    return np.array(out, np.int64)


def stretch(md):
    """σ1/σ2 of the 3D → UV map per triangle; NaN where either side has no area."""
    q = md.uv[md.loops]
    p = md.p
    e1 = p[:, 1] - p[:, 0]
    e2 = p[:, 2] - p[:, 0]
    l1 = np.linalg.norm(e1, axis=1)
    ok = (l1 > 1e-12) & (md.area > 1e-14)
    u = e1 / np.where(l1 > 0, l1, 1)[:, None]
    v = np.cross(md.normal, u)
    P = np.zeros((md.n, 2, 2))
    P[:, 0, 0] = l1
    P[:, 0, 1] = (e2 * u).sum(1)
    P[:, 1, 1] = (e2 * v).sum(1)
    Q = np.stack([q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]], 2)
    auv = 0.5 * np.abs(Q[:, 0, 0] * Q[:, 1, 1] - Q[:, 0, 1] * Q[:, 1, 0])
    ok &= auv > 1e-14
    ratio = np.full(md.n, np.nan)
    if ok.any():
        J = Q[ok] @ np.linalg.inv(P[ok])
        s = np.linalg.svd(J, compute_uv=False)
        ratio[ok] = s[:, 0] / s[:, 1]
    return ratio


def islands(md, sel):
    """UV islands among the selected triangles: loops joined by a shared vertex at the same UV."""
    if not sel.any():
        return 0
    vidx = np.empty(len(md.mesh.loops), np.int64)
    md.mesh.loops.foreach_get("vertex_index", vidx)
    li = md.loops[sel]
    flat = li.ravel()
    keys = np.stack([vidx[flat], np.round(md.uv[flat, 0] * 1e5).astype(np.int64),
                     np.round(md.uv[flat, 1] * 1e5).astype(np.int64)], 1)
    _, kid = np.unique(keys, axis=0, return_inverse=True)
    kid = kid.ravel().reshape(-1, 3)
    a = np.concatenate([kid[:, 0], kid[:, 1]])
    b = np.concatenate([kid[:, 1], kid[:, 2]])
    return int(components(int(kid.max()) + 1, a, b).max()) + 1


def uv_report(md, tex, preset):
    """Generator. Yields progress; returns per material UV figures and face lists for highlighting."""
    res = preset["uv_raster"]
    tuv_all = md.uv[md.loops]
    e1 = tuv_all[:, 1] - tuv_all[:, 0]
    e2 = tuv_all[:, 2] - tuv_all[:, 0]
    suv = 0.5 * (e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])
    auv = np.abs(suv)
    oob_tri = ((tuv_all < -1e-4) | (tuv_all > 1 + 1e-4)).any(axis=(1, 2))
    out = {"materials": {}, "faces": {"uv_out_of_range": np.flatnonzero(oob_tri),
                                       "uv_zero": np.flatnonzero(auv < 1e-10),
                                       "uv_flipped": np.flatnonzero(suv < 0)},
           "density": np.zeros(md.n), "stretch": stretch(md), "coverage": {}}
    overlap_faces = []
    for k, name in enumerate(md.materials):
        sel = md.mat == k
        idx = np.flatnonzero(sel)
        base = tex["maps"].get(name, {}).get("Base Color")
        size = base.size[0] if base is not None and base.size[0] else 1024
        ok = sel & (md.area > 1e-12) & (auv > 1e-12)
        out["density"][ok] = np.sqrt(auv[ok] * size * size / md.area[ok]) / 100  # px per cm
        tuv = np.clip(tuv_all[idx], 0, 1)
        cnt = yield from _raster(tuv, res)
        covered = int((cnt > 0).sum())
        overlap = int((cnt > 1).sum())
        if overlap:
            overlap_faces.append(idx[_touches_overlap(tuv, res, cnt)])
        out["coverage"][name] = cnt
        out["materials"][name] = {
            "tris": int(sel.sum()),
            "texture_size": size,
            "out_of_range": int(oob_tri[sel].sum()),
            "zero": int((auv[sel] < 1e-10).sum()),
            "flipped": int((suv[sel] < 0).sum()),
            "usage_pct": covered / res / res * 100,
            "overlap_pct": overlap / max(covered, 1) * 100,
            "overlap_px": overlap,
            "islands": islands(md, sel),
        }
    out["faces"]["uv_overlap"] = np.concatenate(overlap_faces) if overlap_faces else np.zeros(0, np.int64)
    return out


# MARK: colour

def srgb_to_lab(c):
    c = np.asarray(c, dtype=np.float64)
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def hex_rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])


def covered_colours(px, coverage, limit=200000):
    """Base colour texels under the UV islands (coverage from the UV raster), sampled to at most `limit`."""
    ys, xs = np.nonzero(coverage)
    if not len(ys):
        return np.zeros((0, 3))
    if len(ys) > limit:
        pick = np.random.default_rng(0).choice(len(ys), limit, replace=False)
        ys, xs = ys[pick], xs[pick]
    res = coverage.shape[0]
    h, w = px.shape[:2]
    ty = np.minimum(((ys + 0.5) / res * h).astype(int), h - 1)
    tx = np.minimum(((xs + 0.5) / res * w).astype(int), w - 1)
    return px[ty, tx, :3]


def colour_distance(colours, hex_colour, quantile=0.001):
    """How close the texture gets to a colour: ΔE at a low quantile, so a few stray texels don't count."""
    if not len(colours):
        return None
    d = np.linalg.norm(srgb_to_lab(colours) - srgb_to_lab(hex_rgb(hex_colour)), axis=1)
    return float(np.quantile(d, quantile))

