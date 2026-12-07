"""Thresholds, weights and verdicts. A JSON preset overrides any part of DEFAULT; the rest keeps its default."""

import copy
import json

# Verdicts a check can have. FAIL fails the asset, WARN is shown, SCORE adds points, INFO only records the value.
FAIL, WARN, SCORE, INFO, OFF = "FAIL", "WARN", "SCORE", "INFO", "OFF"

DEFAULT = {
    "name": "default",
    # 2.1 규격
    "max_triangles": 100000,
    # 2.2 지오메트리
    "weld_distance": 1e-5,          # m. Coincident vertices split by normals or UVs count as one.
    "sliver_angle_deg": 2.0,
    "visibility_directions": 96,    # rays per triangle side for hidden geometry
    # 2.3 UV
    "uv_raster": 1024,              # pixels per side for UV usage and overlap
    "uv_stretch_ratio": 2.0,        # sigma1/sigma2 above this counts as distorted
    "uv_overlap_tolerance_px": 0,   # overlapping pixels (at uv_raster) allowed per material
    # 2.4 텍스처·머티리얼
    "max_texture_size": 2048,
    "fabric_material": "atlas",
    "hard_material": "atlas.001",
    "expected_materials": ["atlas", "atlas.001"],
    "image_format": "JPEG",
    "required_maps": ["Base Color", "Metallic", "Roughness", "Normal"],
    "spec_colour_tolerance": 15.0,  # ΔE. A spec colour is "in the texture" when some texels come this close.
    # Points. `full` gets every point, `zero` none, linear between. Groups add up to 100 with fidelity.
    "weights": {"fidelity": 50, "uv": 30, "texture": 20},
    "score": {
        "uv_usage":        {"group": "uv", "weight": 7.5, "full": 70, "zero": 30},
        "uv_uniformity":   {"group": "uv", "weight": 7.5, "full": 1.3, "zero": 3.0},
        "uv_fragmentation": {"group": "uv", "weight": 7.5, "full": 20, "zero": 100},
        "uv_distortion":   {"group": "uv", "weight": 7.5, "full": 1, "zero": 10},
        "texel_density":   {"group": "texture", "weight": 10},
        "texture_waste":   {"group": "texture", "weight": 10, "full": 0, "zero": 50},
    },
    # Fabric texel density target (px/cm) by the longest side of the product. A null limit means "and above".
    # Half the target or less scores zero.
    "texel_density_brackets": [[1.0, 12], [1.8, 8], [None, 5]],
    # Set after looking at the sample scores. null: only FAIL checks decide.
    "pass_score": None,
    # Verdict per check, to move a check between FAIL / WARN / INFO or turn it OFF.
    "checks": {
        "triangles": FAIL,
        "spec_budget": WARN,
        "dimensions": INFO,
        "origin": INFO,
        "hidden": INFO,
        "hidden_parts": WARN,
        "holes": WARN,
        "nonmanifold": WARN,
        "self_intersection": WARN,
        "slivers": WARN,
        "winding": INFO,
        "degenerate": INFO,
        "uv_out_of_range": FAIL,
        "uv_overlap": FAIL,
        "uv_zero": FAIL,
        "uv_flipped": WARN,
        "required_maps": FAIL,
        "colour_space": FAIL,
        "texture_size": FAIL,
        "materials": FAIL,
        "bake_missing": FAIL,
        "spec_colour": WARN,
    },
}


def _merge(base, override):
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base


def load(path=None):
    preset = copy.deepcopy(DEFAULT)
    if path:
        with open(path, encoding="utf-8") as f:
            _merge(preset, json.load(f))
        preset["path"] = path
    return preset


def save(preset, path):
    data = {k: v for k, v in preset.items() if k != "path"}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def lin(x, full, zero):
    """0..1: 1 at `full`, 0 at `zero`, linear between, in either direction."""
    if full == zero:
        return 1.0
    return float(min(1.0, max(0.0, (x - zero) / (full - zero))))


def density_target(preset, longest):
    for limit, target in preset["texel_density_brackets"]:
        if limit is None or longest < limit:
            return target
    return preset["texel_density_brackets"][-1][1]
