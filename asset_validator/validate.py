"""One product folder in, one AssetResult out: measure, judge every check, score."""

import os
import re
import time

import numpy as np

from . import geometry, scene_io, uvtex
from .preset import FAIL, INFO, OFF, SCORE, WARN, density_target, lin

PENDING = "PENDING"

GROUPS = {"spec": "규격", "geometry": "지오메트리", "uv": "UV", "texture": "텍스처·머티리얼", "fidelity": "원본 일치도"}

# (stage, share of the asset's time) for the progress bar.
STAGES = (("불러오기", 0.08), ("토폴로지", 0.05), ("자기교차", 0.07), ("숨은 면", 0.45), ("텍스처", 0.05),
          ("UV", 0.30))


class Check:
    __slots__ = ("key", "group", "label", "value", "limit", "verdict", "status", "points", "max_points", "note",
                 "faces")

    def __init__(self, key, group, label, value, limit, verdict, status, points=None, max_points=None, note="",
                 faces=None):
        self.key, self.group, self.label = key, group, label
        self.value, self.limit, self.verdict, self.status = value, limit, verdict, status
        self.points, self.max_points, self.note = points, max_points, note
        self.faces = faces  # polygon indices to highlight, or None


class AssetResult:
    def __init__(self, folder):
        self.folder = folder
        base = os.path.basename(os.path.normpath(folder))
        m = re.match(r"(\d+)_?(.*)", base)
        self.product_id = m.group(1) if m else base
        self.name = (m.group(2) if m else base).replace("_", " ")
        self.category = os.path.basename(os.path.dirname(os.path.normpath(folder)))
        self.checks = []
        self.triangles = 0
        self.score = None
        self.passed = None
        self.error = ""
        self.seconds = 0.0
        self.note = ""

    @property
    def fails(self):
        return [c for c in self.checks if c.status == "fail"]

    @property
    def warns(self):
        return [c for c in self.checks if c.status == "warn"]

    def check(self, key):
        return next((c for c in self.checks if c.key == key), None)


def discover(root):
    """Product folders under root: every folder holding a model.glb, sorted by path."""
    out = []
    for dirpath, _dirs, files in os.walk(root):
        if "model.glb" in files:
            out.append(dirpath)
    return sorted(out)


def _wq(x, w, q):
    """Weighted quantile."""
    if not len(x):
        return float("nan")
    o = np.argsort(x)
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][min(np.searchsorted(c, q), len(x) - 1)])


def _fmt(n):
    return f"{n:,}"


class _Builder:
    def __init__(self, result, preset, md):
        self.result, self.preset, self.md = result, preset, md

    def polys(self, tris):
        if tris is None or not len(tris):
            return None
        return np.unique(self.md.poly[np.asarray(tris, np.int64)])

    def add(self, key, group, label, value, bad, limit="", note="", faces=None):
        verdict = self.preset["checks"].get(key, INFO)
        if verdict == OFF:
            return
        if verdict == FAIL:
            status = "fail" if bad else "ok"
        elif verdict == WARN:
            status = "warn" if bad else "ok"
        else:
            status = "info"
        self.result.checks.append(Check(key, group, label, value, limit, verdict, status, note=note,
                                        faces=self.polys(faces)))

    def score(self, key, label, value, x, full, zero, note=""):
        cfg = self.preset["score"][key]
        weight = cfg["weight"]
        points = 0.0 if x is None or np.isnan(x) else lin(x, full, zero) * weight
        limit = f"{full:g} 만점 · {zero:g} 0점"
        self.result.checks.append(Check(key, cfg["group"], label, value, limit, SCORE, "score", round(points, 2),
                                        weight, note))


def run(folder, preset, context_override=None, keep=False):
    """Generator. Yields (stage, progress 0..1) and returns the AssetResult.

    With keep=True the imported model stays in the scene (for highlighting) and is returned as result.imported.
    """
    result = AssetResult(folder)
    t0 = time.time()
    done = 0.0

    def stage_progress(i, p):
        return STAGES[i][0], done + STAGES[i][1] * p

    imported = None
    try:
        yield stage_progress(0, 0)
        spec = scene_io.load_spec(folder)
        imported = scene_io.import_glb(os.path.join(folder, "model.glb"), context_override=context_override)
        md = scene_io.MeshData(imported.obj)
        result.triangles = md.n
        if md.uv is None:
            raise ValueError("UV 레이어가 없습니다")
        done += STAGES[0][1]

        yield stage_progress(1, 0)
        topo = geometry.topology(md, preset)
        done += STAGES[1][1]
        yield stage_progress(2, 0)
        isect = geometry.self_intersections(md, topo)
        done += STAGES[2][1]

        gen = geometry.visibility(md, preset)
        vis = yield from _forward(gen, lambda p: stage_progress(3, p))
        done += STAGES[3][1]

        yield stage_progress(4, 0)
        cache = {}
        tex = uvtex.texture_report(md, cache)
        done += STAGES[4][1]

        gen = uvtex.uv_report(md, tex, preset)
        uv = yield from _forward(gen, lambda p: stage_progress(5, p))

        _judge(result, preset, md, spec, topo, isect, vis, tex, uv, cache)
        if keep:
            result.imported = imported
            imported = None
    except Exception as exc:  # one broken folder must not stop the batch
        result.error = f"{type(exc).__name__}: {exc}"
    finally:
        if imported is not None:
            imported.remove()
        result.seconds = time.time() - t0
    return result


def _forward(gen, progress):
    """yield from a measuring generator, turning its progress into (stage, overall progress)."""
    try:
        while True:
            yield progress(next(gen))
    except StopIteration as stop:
        return stop.value


def _judge(result, preset, md, spec, topo, isect, vis, tex, uv, cache):
    b = _Builder(result, preset, md)
    spec = spec or {}
    fab = md.material_index(preset["fabric_material"])
    fab = fab if fab >= 0 else 0
    hard = md.material_index(preset["hard_material"])

    # MARK: 2.1 규격
    b.add("triangles", "spec", "전체 삼각형 수", _fmt(md.n), md.n > preset["max_triangles"],
          f"≤ {_fmt(preset['max_triangles'])}")
    fab_tris = int((md.mat == fab).sum())
    budget = spec.get("triangles")
    b.add("spec_budget", "spec", "spec 삼각형 예산", f"원단 {_fmt(fab_tris)} / 예산 {_fmt(budget) if budget else '-'}",
          bool(budget) and fab_tris > budget, "원단 ≤ spec triangles",
          note="" if budget else "spec에 triangles 없음")
    lo, hi = md.co.min(0), md.co.max(0)
    dims = hi - lo
    want = [spec.get("width"), spec.get("depth"), spec.get("height")]
    if all(want):
        err = max(abs(d - w) / w for d, w in zip(dims, want)) * 100
        b.add("dimensions", "spec", "치수", f"{dims[0]:.3f} × {dims[1]:.3f} × {dims[2]:.3f} m (최대 오차 {err:.1f}%)",
              err > 1.0, "spec width·depth·height ±1%")
    else:
        b.add("dimensions", "spec", "치수", f"{dims[0]:.3f} × {dims[1]:.3f} × {dims[2]:.3f} m", False,
              note="spec에 치수 없음")
    center = (lo + hi) / 2
    off = float(np.hypot(center[0], center[1]))
    scale_ok = all(abs(s - 1) < 1e-4 for s in md.scale)
    b.add("origin", "spec", "원점·스케일", f"바닥 {lo[2] * 1000:.1f} mm · 중심 오프셋 {off * 1000:.1f} mm · "
          f"스케일 {'1' if scale_ok else ', '.join(f'{s:.3g}' for s in md.scale)}",
          abs(lo[2]) > 1e-3 or off > 1e-3 or not scale_ok, "바닥 0, XY 중앙, 스케일 1")

    # MARK: 2.2 지오메트리
    hid = ~vis
    area = md.area
    per_mat = " · ".join(f"{name or k}: {_fmt(int((hid & (md.mat == k)).sum()))}"
                         for k, name in enumerate(md.materials))
    b.add("hidden", "geometry", "숨은 지오메트리",
          f"{_fmt(int(hid.sum()))}개 ({hid.mean() * 100:.1f}%, 면적 {area[hid].sum() / max(area.sum(), 1e-12) * 100:.1f}%)"
          f" · {per_mat}", bool(hid.any()), "기록", faces=np.flatnonzero(hid))
    part = topo["tri_part"]
    part_vis = np.bincount(part, weights=vis.astype(float), minlength=topo["parts"])
    hidden_parts = np.flatnonzero(part_vis == 0)
    b.add("hidden_parts", "geometry", "통째로 숨은 부품", f"{len(hidden_parts)}개 / 부품 {topo['parts']}개",
          len(hidden_parts) > 0, "0", faces=np.flatnonzero(np.isin(part, hidden_parts)))
    b.add("holes", "geometry", "열린 구멍 (두께 없는 파이프)", f"경계 에지 {_fmt(topo['boundary_edges'])} · "
          f"구멍 {topo['hole_loops']}개 · 열린 부품 {topo['open_parts']}개", topo["boundary_edges"] > 0, "0",
          faces=topo["faces"]["holes"])
    b.add("nonmanifold", "geometry", "비다양체 에지", _fmt(topo["nonmanifold_edges"]), topo["nonmanifold_edges"] > 0,
          "0", faces=topo["faces"]["nonmanifold"])
    b.add("self_intersection", "geometry", "자기교차", f"{_fmt(len(isect))}개 삼각형", len(isect) > 0, "0",
          note="같은 부품 안에서만", faces=isect)
    b.add("slivers", "geometry", "가는 삼각형", f"{_fmt(topo['slivers'])}개 ({topo['slivers'] / max(md.n, 1) * 100:.2f}%)",
          topo["slivers"] > 0, f"최소 각 ≥ {preset['sliver_angle_deg']:g}°", faces=topo["faces"]["slivers"])
    b.add("winding", "geometry", "면 방향", f"반대 노멀 에지 {topo['winding_flips']} · 뒤집힌 닫힌 부품 "
          f"{topo['inside_out_parts']}", topo["winding_flips"] + topo["inside_out_parts"] > 0, "기록",
          faces=topo["faces"]["winding"])
    b.add("degenerate", "geometry", "넓이 0·중복 면", f"넓이 0 {topo['degenerate']} · 중복 {topo['duplicates']}",
          topo["degenerate"] + topo["duplicates"] > 0, "기록", faces=topo["faces"]["degenerate"])

    # MARK: 2.3 UV
    mats = uv["materials"]

    def per(key, fmt="{}"):
        return " · ".join(f"{name}: {fmt.format(m[key])}" for name, m in mats.items())

    b.add("uv_out_of_range", "uv", "0~1 범위 밖 UV", per("out_of_range"),
          any(m["out_of_range"] for m in mats.values()), "0", faces=uv["faces"]["uv_out_of_range"])
    b.add("uv_overlap", "uv", "UV 겹침", " · ".join(f"{n}: {m['overlap_pct']:.2f}% ({m['overlap_px']:,} px)" for n, m in mats.items()), any(m["overlap_px"] > preset["uv_overlap_tolerance_px"] for m in mats.values()),
          f"≤ {preset['uv_overlap_tolerance_px']} px", faces=uv["faces"]["uv_overlap"])
    b.add("uv_zero", "uv", "넓이 0인 UV 면", per("zero"), any(m["zero"] for m in mats.values()), "0",
          faces=uv["faces"]["uv_zero"])
    b.add("uv_flipped", "uv", "뒤집힌 UV", per("flipped"), any(m["flipped"] for m in mats.values()), "0",
          faces=uv["faces"]["uv_flipped"])

    sizes = {name: m["texture_size"] for name, m in mats.items()}
    total_px = sum(s * s for s in sizes.values())
    usage = sum(m["usage_pct"] / 100 * sizes[n] ** 2 for n, m in mats.items()) / max(total_px, 1) * 100
    cfg = preset["score"]
    b.score("uv_usage", "UV 사용률", f"{usage:.1f}% ({per('usage_pct', '{:.1f}%')})", usage,
            cfg["uv_usage"]["full"], cfg["uv_usage"]["zero"])

    dens = uv["density"]
    ok = (dens > 0) & vis
    spreads, wts = [], []
    for k in range(len(md.materials)):
        s = ok & (md.mat == k)
        if s.sum() < 10:
            continue
        spreads.append(_wq(dens[s], area[s], 0.95) / max(_wq(dens[s], area[s], 0.05), 1e-9))
        wts.append(area[s].sum())
    spread = float(np.average(spreads, weights=wts)) if spreads else float("nan")
    b.score("uv_uniformity", "텍셀 밀도 균일도", f"p95/p05 {spread:.2f}배", spread,
            cfg["uv_uniformity"]["full"], cfg["uv_uniformity"]["zero"], note="보이는 면, 면적 가중")

    n_islands = sum(m["islands"] for m in mats.values())
    frag = n_islands / max(md.n, 1) * 1e4
    b.score("uv_fragmentation", "아일랜드 파편화", f"{frag:.1f}개 / 1만 삼각형 ({per('islands')})", frag,
            cfg["uv_fragmentation"]["full"], cfg["uv_fragmentation"]["zero"])

    st = uv["stretch"]
    s = vis & ~np.isnan(st)
    distort = float(area[s & (st > preset["uv_stretch_ratio"])].sum() / max(area[s].sum(), 1e-12) * 100)
    b.score("uv_distortion", "UV 왜곡도", f"{distort:.2f}% (늘어남 {preset['uv_stretch_ratio']:g}배 초과 면적)",
            distort, cfg["uv_distortion"]["full"], cfg["uv_distortion"]["zero"], note="보이는 면")
    for c in result.checks[-1:]:
        c.faces = b.polys(np.flatnonzero(vis & (np.nan_to_num(st) > preset["uv_stretch_ratio"])))

    # MARK: 2.4 텍스처·머티리얼
    missing, wrong_cs, bad_size, details = [], [], [], []
    for name, maps in tex["maps"].items():
        miss = [s for s in preset["required_maps"] if s not in maps]
        if miss:
            missing.append(f"{name}: {', '.join(miss)}")
        for sock, im in maps.items():
            cs = im.colorspace_settings.name
            want_srgb = sock == "Base Color"
            if want_srgb != (cs == "sRGB") or (not want_srgb and cs not in uvtex.NON_COLOR):
                wrong_cs.append(f"{name} {sock}: {cs}")
        for im in {m.name: m for m in maps.values()}.values():
            w, h = im.size
            probs = []
            if w != h:
                probs.append("정사각형 아님")
            if w & (w - 1) or h & (h - 1):
                probs.append("2의 거듭제곱 아님")
            if max(w, h) > preset["max_texture_size"]:
                probs.append(f"> {preset['max_texture_size']}")
            details.append(f"{im.name} {w}×{h}")
            if probs:
                bad_size.append(f"{im.name} {w}×{h} ({', '.join(probs)})")
    b.add("required_maps", "texture", "필수 맵", "; ".join(missing) or "모두 연결", bool(missing),
          ", ".join(preset["required_maps"]))
    b.add("colour_space", "texture", "색 공간", "; ".join(wrong_cs) or "정상", bool(wrong_cs),
          "베이스컬러 sRGB, 나머지 Non-Color")
    b.add("texture_size", "texture", "텍스처 크기", "; ".join(bad_size) or ", ".join(sorted(set(details))),
          bool(bad_size), f"2의 거듭제곱, 정사각형, ≤ {preset['max_texture_size']}")

    expected = preset["expected_materials"]
    probs = []
    if sorted(md.materials) != sorted(expected):
        probs.append(f"머티리얼 {', '.join(md.materials) or '없음'}")
    fmts = {im.file_format for im in tex["images"].values()}
    if preset["image_format"] and fmts - {preset["image_format"]}:
        probs.append(f"이미지 형식 {', '.join(sorted(fmts))}")
    b.add("materials", "texture", "머티리얼 구성", "; ".join(probs) or f"{', '.join(md.materials)} · {', '.join(fmts)}",
          bool(probs), f"{', '.join(expected)} · {preset['image_format']}")

    dense = spec.get("dense_voxel", None)
    fab_name = md.materials[fab] if md.materials else ""
    normal = tex["maps"].get(fab_name, {}).get("Normal")
    flat = normal is not None and normal.name in tex["constant"]
    needs = dense is None or dense != 0
    b.add("bake_missing", "texture", "굽기 누락",
          f"dense_voxel {'없음' if dense is None else dense} · 원단 노멀 맵 {'평평함' if flat else '있음' if normal else '없음'}",
          needs and flat, "dense_voxel ≠ 0이면 원단 노멀 맵에 디테일")

    params = spec.get("params", {}) if isinstance(spec.get("params"), dict) else {}
    targets = []
    fabric = params.get("fabric")
    if isinstance(fabric, dict) and fabric.get("colour"):
        targets.append(("원단", fabric["colour"], fab_name))
    for i, zone in enumerate(params.get("zones", []) or []):
        if isinstance(zone, dict) and zone.get("colour"):
            targets.append((f"zone{i + 1}", zone["colour"], fab_name))
    if isinstance(params.get("wood"), str) and hard >= 0:
        targets.append(("wood", params["wood"], md.materials[hard]))
    # Colours per kind: one line each, so a spec with hundreds of zones stays readable.
    kinds = {}
    colours_of = {}
    tol = preset["spec_colour_tolerance"]
    for label, colour, mat_name in targets:
        kind = "zone" if label.startswith("zone") else label
        base = tex["maps"].get(mat_name, {}).get("Base Color")
        if base is None or base.name not in cache or mat_name not in uv["coverage"]:
            continue
        if mat_name not in colours_of:
            colours_of[mat_name] = uvtex.covered_colours(cache[base.name], uv["coverage"][mat_name])
        d = uvtex.colour_distance(colours_of[mat_name], colour)
        if d is not None:
            kinds.setdefault(kind, []).append((d, colour))
    parts, far = [], False
    for kind, ds in kinds.items():
        worst, colour = max(ds)
        over = sum(1 for d, _ in ds if d > tol)
        far = far or over > 0
        if len(ds) == 1:
            parts.append(f"{kind} {colour} ΔE {worst:.1f}")
        else:
            parts.append(f"{kind} {len(ds)}개 중 초과 {over}개 (최대 ΔE {worst:.1f}, {colour})")
    b.add("spec_colour", "texture", "spec 색 포함", " · ".join(parts) or "spec 색 없음", far, f"ΔE ≤ {tol:g}")

    longest = float(max(want)) if all(want) else float(dims.max())
    target = density_target(preset, longest)
    sf = ok & (md.mat == fab)
    fab_dens = _wq(dens[sf], area[sf], 0.5)
    b.score("texel_density", "텍셀 밀도 최소값", f"원단 중앙값 {fab_dens:.1f} px/cm (목표 {target:g}, 가장 긴 변 "
            f"{longest:.2f} m)", fab_dens, target, target / 2, note="보이는 원단 면")

    const_names = sorted(tex["constant"])
    b.score("texture_waste", "낭비 텍스처", f"{tex['waste_pct']:.1f}% ({', '.join(const_names) or '없음'})",
            tex["waste_pct"], cfg["texture_waste"]["full"], cfg["texture_waste"]["zero"], note="한 색 맵의 GPU 메모리 비율")

    # MARK: 2.5 원본 일치도
    result.checks.append(Check("fidelity", "fidelity", "원본 일치도", "미측정", "", PENDING, "pending",
                               None, preset["weights"]["fidelity"], note="원본 사진·카메라 값 수령 후 구현"))

    # MARK: score
    scored = [c for c in result.checks if c.verdict == SCORE]
    got = sum(c.points for c in scored)
    possible = sum(c.max_points for c in scored)
    result.score = round(got / possible * 100, 1) if possible else None
    result.note = "원본 일치도 미측정: 기술 점수만 100점으로 환산"
    pass_score = preset.get("pass_score")
    result.passed = not result.fails and (pass_score is None or (result.score or 0) >= pass_score)
