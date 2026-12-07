"""Geometry measurements on MeshData. Vectorized where numpy can; ray casts and BVH overlap go through mathutils."""

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def components(n, a, b):
    """Connected components of n nodes joined by edges a[i]-b[i]. Returns a label 0..k-1 per node."""
    lab = np.arange(n)
    if len(a):
        while True:
            la, lb = lab[a], lab[b]
            m = np.minimum(la, lb)
            new = lab.copy()
            np.minimum.at(new, la, m)  # hook the roots to the smaller label
            np.minimum.at(new, lb, m)
            while True:  # shortcut every node to its root
                nxt = new[new]
                if np.array_equal(nxt, new):
                    break
                new = nxt
            if np.array_equal(new, lab):
                break
            lab = new
    return np.unique(lab, return_inverse=True)[1]


def weld(co, distance):
    q = np.round(co / distance).astype(np.int64)
    return np.unique(q, axis=0, return_inverse=True)[1].ravel()


def _bvh(md):
    return BVHTree.FromPolygons(md.co.tolist(), md.verts.tolist(), all_triangles=True, epsilon=0.0)


def topology(md, preset):
    """Holes, non-manifold edges, winding, parts, degenerate and duplicate faces, slivers."""
    nt = md.n
    wid = weld(md.co, preset["weld_distance"])
    nv = int(wid.max()) + 1 if len(wid) else 0
    tv = wid[md.verts]
    degenerate = (md.area < 1e-10) | (tv[:, 0] == tv[:, 1]) | (tv[:, 1] == tv[:, 2]) | (tv[:, 0] == tv[:, 2])
    good = np.flatnonzero(~degenerate)

    # Edges of the good triangles: undirected key, directed key, owner triangle.
    ea = tv[good][:, [0, 1, 2]].ravel()
    eb = tv[good][:, [1, 2, 0]].ravel()
    owner = np.repeat(good, 3)
    und = np.minimum(ea, eb) * nv + np.maximum(ea, eb)
    dirk = ea * nv + eb
    u_keys, u_inv, u_cnt = np.unique(und, return_inverse=True, return_counts=True)
    edge_cnt = u_cnt[u_inv]
    boundary = edge_cnt == 1
    nonmanifold = edge_cnt > 2
    d_keys, d_inv, d_cnt = np.unique(dirk, return_inverse=True, return_counts=True)
    # Two faces on one edge that walk it the same way: their normals disagree.
    flipped = (edge_cnt == 2) & (d_cnt[d_inv] == 2)

    # Parts: triangles joined through welded vertices.
    vlab = components(nv, ea, eb)
    tri_part = vlab[tv[:, 0]]
    parts = int(tri_part.max()) + 1 if nt else 0

    # Hole loops: connected runs of boundary edges.
    bv_a, bv_b = ea[boundary], eb[boundary]
    if len(bv_a):
        used = np.unique(np.concatenate([bv_a, bv_b]))
        remap = np.full(nv, -1)
        remap[used] = np.arange(len(used))
        loops = int(components(len(used), remap[bv_a], remap[bv_b]).max()) + 1
    else:
        loops = 0
    open_parts = np.unique(tri_part[owner[boundary]])

    # Closed parts turned inside out: negative enclosed volume.
    p = md.p
    vol = np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])) / 6
    part_vol = np.bincount(tri_part, weights=vol, minlength=parts)
    closed = np.ones(parts, bool)
    closed[open_parts] = False
    closed[np.unique(tri_part[owner[nonmanifold]])] = False
    inside_out = np.flatnonzero(closed & (part_vol < 0))

    dup_keys = np.sort(tv[good], axis=1)
    _, dup_cnt = np.unique(dup_keys, axis=0, return_counts=True)

    # Slivers: smallest angle under the limit.
    def angle(a, b, c):
        u, w = b - a, c - a
        cos = np.einsum("ij,ij->i", u, w) / np.maximum(np.linalg.norm(u, axis=1) * np.linalg.norm(w, axis=1), 1e-30)
        return np.arccos(np.clip(cos, -1, 1))

    pg = p[good]
    min_angle = np.minimum(np.minimum(angle(pg[:, 0], pg[:, 1], pg[:, 2]), angle(pg[:, 1], pg[:, 2], pg[:, 0])),
                           angle(pg[:, 2], pg[:, 0], pg[:, 1]))
    sliver = good[min_angle < np.radians(preset["sliver_angle_deg"])]

    return {
        "tri_part": tri_part,
        "parts": parts,
        "weld_id": wid,
        "boundary_edges": int(boundary.sum()),
        "hole_loops": loops,
        "open_parts": len(open_parts),
        "nonmanifold_edges": int(len(np.unique(und[nonmanifold]))),
        "winding_flips": int(len(np.unique(und[flipped]))),
        "inside_out_parts": len(inside_out),
        "degenerate": int(degenerate.sum()),
        "duplicates": int((dup_cnt - 1).sum()),
        "slivers": len(sliver),
        "faces": {
            "holes": np.unique(owner[boundary]),
            "nonmanifold": np.unique(owner[nonmanifold]),
            "winding": np.unique(np.concatenate([owner[flipped], np.flatnonzero(np.isin(tri_part, inside_out))])),
            "degenerate": np.flatnonzero(degenerate),
            "slivers": sliver,
        },
    }


def self_intersections(md, topo):
    """Triangles that cut through another triangle of the same part. Parts crossing each other are assembly."""
    tree = _bvh(md)
    pairs = np.array(tree.overlap(tree), dtype=np.int64).reshape(-1, 2)
    if not len(pairs):
        return np.zeros(0, np.int64)
    pairs = pairs[pairs[:, 0] < pairs[:, 1]]
    tv = topo["weld_id"][md.verts]
    a, b = tv[pairs[:, 0]], tv[pairs[:, 1]]
    share = (a[:, :, None] == b[:, None, :]).any(axis=(1, 2))
    part = topo["tri_part"]
    same = part[pairs[:, 0]] == part[pairs[:, 1]]
    keep = pairs[~share & same]
    return np.unique(keep.ravel())


def _directions(n):
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = np.pi * (1 + 5 ** 0.5) * i
    d = np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], 1)
    np.random.default_rng(0).shuffle(d)  # neighbours spread out, so an open face finds a way out early
    return d


def visibility(md, preset, chunk=300):
    """Generator. Yields progress 0..1, and returns a bool per triangle: can it be seen from some direction outside?

    Both sides of a triangle count. No floor: a face only seen from below is still visible.
    """
    tree = _bvh(md)
    dirs = _directions(preset["visibility_directions"])
    dv = [Vector(d) for d in dirs]
    eps = 2e-5
    centers = md.p.mean(axis=1)
    vis = np.zeros(md.n, bool)
    for start in range(0, md.n, chunk):
        for t in range(start, min(start + chunk, md.n)):
            n = md.normal[t]
            if not n.any():
                vis[t] = True  # degenerate: not worth flagging as hidden
                continue
            dots = dirs @ n
            c = Vector(centers[t])
            nv = Vector(n)
            for side in (1.0, -1.0):
                o = c + nv * (eps * side)
                for k in np.flatnonzero(dots * side > 0.05):
                    if tree.ray_cast(o, dv[k])[0] is None:
                        vis[t] = True
                        break
                if vis[t]:
                    break
        yield min(start + chunk, md.n) / max(md.n, 1)
    return vis
