"""Glue between Blender data and the pure naming logic in conventions.py."""

from typing import NamedTuple

import bpy

from . import conventions as cv
from . import flatten, front, hierarchy, origin, scale
from .properties import OBJECT_KINDS, ROLE_LABELS, STAGE_ITEMS, STAGE_KINDS

# Trailing words in texture names that the usage suffix replaces (wood_diff_4k -> T_Wood_D).
TEXTURE_WORDS = {
    "albedo", "basecolor", "base", "color", "colour", "col", "diffuse", "diff", "dif",
    "normal", "normals", "nrm", "nor", "norm", "gl", "dx",
    "roughness", "rough", "rgh", "metallic", "metalness",
    "specular", "spec", "emission", "emissive", "emit", "alpha", "opacity", "mask",
    "height", "displacement", "disp", "bump", "orm", "arm", "ao",
    "1k", "2k", "4k", "8k", "16k",
}

STATUS_ICONS = {cv.OK: 'CHECKMARK', cv.WARNING: 'ERROR', cv.ERROR: 'CANCEL'}

# Name prefix per IFC4 class (custom property "ifc_class"), from the apartment digital twin convention.
IFC_PREFIXES = {
    "IfcProject": "PRJ_",
    "IfcSite": "SITE_",
    "IfcBuilding": "BLDG_",
    "IfcBuildingStorey": "LV_",
    "IfcSpace": "SPC_",
    "IfcWall": "WAL_",
    "IfcSlab": "SLB_",
    "IfcCovering": "CVR_",
    "IfcDoor": "DR_",
    "IfcWindow": "WIN_",
    "IfcRailing": "RAIL_",
    "IfcElectricDistributionBoard": "DB_",
    "IfcLightFixture": "LT_",
    "IfcSwitchingDevice": "SW_",
    "IfcOutlet": "OUT_",
    "IfcUnitaryEquipment": "AC_",
    "IfcBoiler": "BLR_",
    "IfcUnitaryControlElement": "TC_",
    "IfcAirTerminal": "AT_",
    "IfcAirToAirHeatRecovery": "HRV_",
    "IfcSanitaryTerminal": "SAN_",
    "IfcValve": "VLV_",
    "IfcSensor": "SNS_",
    "IfcFireSuppressionTerminal": "FS_",
    "IfcCommunicationsAppliance": "COM_",
    "IfcElectricAppliance": "APP_",
    "IfcFurniture": "FUR_",
    "IfcBuildingElementProxy": "SM_",
}


class Evaluation(NamedTuple):
    status: str
    issues: list
    suggestion: str


def general(s):
    return cv.General(s.max_length, s.ascii_only, s.forbid_numbered)


def is_skinned(obj):
    return obj.type == 'MESH' and (
        obj.parent_type == 'ARMATURE' or any(m.type == 'ARMATURE' for m in obj.modifiers)
    )


def object_prefix(s, obj):
    ifc_prefix = IFC_PREFIXES.get(obj.get("ifc_class"))
    if ifc_prefix is not None:
        return ifc_prefix
    if obj.type == 'MESH':
        return s.prefix_skinned if is_skinned(obj) else s.prefix_mesh
    return {
        'ARMATURE': s.prefix_armature,
        'LIGHT': s.prefix_light,
        'CAMERA': s.prefix_camera,
        'EMPTY': s.prefix_empty,
        'CURVE': s.prefix_curve,
    }.get(obj.type, s.prefix_other)


def _object_prefixes(s):
    return [s.prefix_mesh, s.prefix_skinned, s.prefix_armature, s.prefix_light,
            s.prefix_camera, s.prefix_empty, s.prefix_curve, s.prefix_other, *IFC_PREFIXES.values()]


def _texture_suffixes(s):
    return [getattr(s, "suffix_" + role.lower()) for role in ROLE_LABELS if role != 'NONE']


def texture_suffix(s, role):
    if role == 'NONE' or not s.texture_require_suffix:
        return ""
    return getattr(s, "suffix_" + role.lower())


def rule_for(item, s):
    if item.kind in OBJECT_KINDS:
        return cv.Rule(object_prefix(s, item.obj), "", s.object_case, s.object_pattern)
    if item.kind == 'MATERIAL':
        return cv.Rule(s.prefix_material, "", s.material_case, s.material_pattern)
    return cv.Rule(s.prefix_texture, texture_suffix(s, item.role), s.texture_case,
                   s.texture_pattern, ROLE_LABELS[item.role])


def _collection(kind):
    return {'OBJECT': bpy.data.objects, 'MATERIAL': bpy.data.materials, 'TEXTURE': bpy.data.images}[kind]


def suggest_for(item, target, rule, s):
    collection = _collection(item.kind)

    def is_taken(name):
        other = collection.get(name)
        return other is not None and other != target

    if item.kind == 'OBJECT':
        fallback = target.data.name if target.data else target.type.title()
        options = dict(strip_prefixes=_object_prefixes(s))
    elif item.kind == 'MATERIAL':
        fallback = "Material"
        options = dict(strip_prefixes=[s.prefix_material])
    else:
        fallback = bpy.path.display_name_from_filepath(target.filepath) or "Texture"
        options = dict(strip_prefixes=[s.prefix_texture], strip_suffixes=_texture_suffixes(s),
                       drop_words=TEXTURE_WORDS)
    return cv.suggest(target.name, rule, fallback=fallback, is_taken=is_taken, **options)


def space_name(item, s):
    """Name of the space Empty the placement row belongs under, or "" when it stands on no plane."""
    plane = bpy.data.objects.get(item.used_in) if item.used_in else None
    return hierarchy.group_name(plane, s, _object_prefixes(s)) if plane is not None else ""


def _evaluate_placement(item, s):
    obj = item.target
    if item.is_wall:
        if obj.get("ifc_class"):
            return Evaluation(cv.OK, [], "")
        return Evaluation(cv.WARNING, [(cv.WARNING, "Wall without an ifc_class: its WAL_ name needs IfcWall")],
                          WALL_SUGGESTION)
    if item.is_plane:
        space = space_name(item, s)
        issues = []
        if obj.parent is None or obj.parent.name != space:
            issues.append((cv.WARNING, f"Floor plane not grouped yet ({item.members} objects on it)"))
        if not obj.get("ifc_class"):
            issues.append((cv.WARNING, "No ifc_class yet: grouping makes it an IfcSlab"))
        return Evaluation(cv.status_of(issues), issues, space if issues else "")
    rule = origin.check(obj, s)
    if rule is not None and not rule.ok:
        # The floor plane is found below the origin, so a wrong origin gives a wrong group.
        return Evaluation(cv.WARNING, [(cv.WARNING, "Origin not fixed yet: fix it in the Origin step first")], "")
    if rule is None and hierarchy.origin_outside(obj):
        return Evaluation(cv.WARNING, [(cv.WARNING, "Origin lies outside the object's footprint: "
                                                    "fix it in the Origin step first")], "")
    if not item.used_in:
        return Evaluation(cv.OK, [], "")
    space = space_name(item, s)
    if hierarchy.group_of(obj, space) is not None:
        return Evaluation(cv.OK, [], "")
    return Evaluation(cv.WARNING, [(cv.WARNING, f"Stands on {item.used_in}, not grouped under {space}")], space)


def _evaluate_scale(item):
    result = scale.check(item.target)
    if result.state == scale.OK:
        return Evaluation(cv.OK, [], "")
    mirror = " (mirrored)" if scale.mirrored(result.scale) else ""
    issues = [(cv.ERROR, f"Scale is {scale.text(result.scale)}{mirror}, not 1, 1, 1")]
    if result.state == scale.MIXED:
        issues.append((cv.ERROR, "Instances share this data at different scales: apply by hand "
                                 "(or make it single user first)"))
        return Evaluation(cv.ERROR, issues, "")
    if result.state == scale.MANUAL:
        issues.append((cv.ERROR, "Armature: apply its scale by hand (Ctrl+A), its bones and skinned meshes follow"))
        return Evaluation(cv.ERROR, issues, "")
    return Evaluation(cv.ERROR, issues, "Apply scale")


def _evaluate_origin(item, s):
    rule = origin.check(item.target, s)
    if rule is None or rule.ok:
        return Evaluation(cv.OK, [], "")
    return Evaluation(cv.WARNING, [(cv.WARNING, origin.message(rule))], f"Move origin to the {rule.note}")


def _evaluate_front(item, s):
    obj = item.target
    result = front.check(obj, s)
    if result.state == front.OK:
        return Evaluation(cv.OK, [], "")
    if result.state == front.STALE:
        return Evaluation(cv.WARNING, [(cv.WARNING, f"Front was set facing {result.stored}, "
                                                    f"the convention is {s.front_axis}")],
                          f"Turn the front to {s.front_axis}")
    issues = [(cv.WARNING, "Front not set: click its front face in the preview")]
    wall = front.wall_face(obj, s)
    return Evaluation(cv.WARNING, issues, f"Front {wall}, away from the wall" if wall else "")


WALL_SUGGESTION = "ifc_class = " + hierarchy.WALL_CLASS


def apply_fix(item, s):
    """Apply the row's suggestion: rename, move the origin, turn the front or group under the plane's space.
    True when something changed."""
    evaluation = evaluate(item, s)
    if not evaluation.suggestion:
        return False
    if item.kind == 'FRONT':
        face = front.auto_face(item.target, s)
        if face is None:
            return False
        front.set_front(item.target, face, s)
        return True
    if item.kind == 'PLACE' and item.is_wall:
        item.target["ifc_class"] = hierarchy.WALL_CLASS
        return True
    if item.kind == 'SCALE':
        return scale.fix(item.target)
    if item.kind == 'ORIGIN':
        rule = origin.check(item.target, s)
        if rule is None or rule.ok:
            return False
        origin.fix(item.target, rule)
        return True
    if item.kind == 'PLACE':
        obj = item.target
        plane = bpy.data.objects.get(item.used_in)
        if plane is None:
            return False
        hierarchy.group(obj, plane, evaluation.suggestion)
        return True
    item.target.name = evaluation.suggestion
    return True


def evaluate(item, s, with_suggestion=True):
    target = item.target
    if target is None:
        return Evaluation(cv.ERROR, [(cv.ERROR, "Data-block was removed, scan again")], "")
    if item.kind == 'PLACE':
        return _evaluate_placement(item, s)
    if item.kind == 'FRONT':
        return _evaluate_front(item, s)
    if item.kind == 'ORIGIN':
        return _evaluate_origin(item, s)
    if item.kind == 'SCALE':
        return _evaluate_scale(item)
    if item.kind == 'FLATTEN':
        issues = [(issue.severity, issue.message) for issue in flatten.check(target)]
        return Evaluation(cv.status_of(issues), issues, "")
    rule = rule_for(item, s)
    issues = cv.check(target.name, rule, general(s), strip_extension=item.kind == 'TEXTURE')
    suggestion = ""
    if with_suggestion and issues:
        suggestion = suggest_for(item, target, rule, s)
        if suggestion == target.name:
            suggestion = ""
    return Evaluation(cv.status_of(issues), issues, suggestion)


def info_text(item):
    """Short description for the sheet's Info column."""
    target = item.target
    if item.kind == 'PLACE':
        if item.is_wall:
            return f"Wall · {target.get('ifc_class') or 'no ifc_class'}"
        if item.is_plane:
            return f"Floor plane · {item.members} object(s) on it"
        return f"On {item.used_in}" if item.used_in else "Not on a floor plane"
    if item.kind == 'SCALE':
        text = f"Scale {scale.text(scale.scale_of(target))} · {target.type.title()}"
        return f"{text} · {item.instances} instances" if item.instances > 1 else text
    if item.kind == 'ORIGIN':
        rule = origin.check(target, bpy.context.scene.asset_linter_conv)
        if rule is None:
            text = "No geometry of its own"
        elif rule.manual:
            key = origin.current_point(target)
            text = f"Set by hand · {origin.point_name(key) if key else 'custom point'}"
        else:
            text = f"{rule.mount.title()}{' (guessed)' if rule.guessed else ''} · {rule.note}"
        return f"{text} · {item.instances} instances" if item.instances > 1 else text
    if item.kind == 'FRONT':
        face = front.current_face(target, bpy.context.scene.asset_linter_conv)
        text = f"Front {face}" if face else "Front not set"
        return f"{text} · {item.instances} instances" if item.instances > 1 else text
    if item.kind == 'OBJECT':
        kind = "Skinned Mesh" if is_skinned(target) else target.type.title()
        ifc_class = target.get("ifc_class")
        text = f"{kind} · {ifc_class}" if ifc_class else kind
        return f"{text} · {item.instances} instances" if item.instances > 1 else text
    if item.kind == 'TEXTURE':
        return f"{ROLE_LABELS[item.role]} · {item.used_in}"
    return item.used_in


def stage_counts(state, s):
    """{stage: (errors, warnings)} over the whole sheet."""
    kind_stage = {kind: stage for stage, kinds in STAGE_KINDS.items() for kind in kinds}
    counts = {stage: [0, 0] for stage, *_ in STAGE_ITEMS}
    for item in state.items:
        status = evaluate(item, s, False).status
        if status != cv.OK:
            counts[kind_stage[item.kind]][0 if status == cv.ERROR else 1] += 1
    return {stage: tuple(c) for stage, c in counts.items()}


def visible_indices(state, s, name_filter=""):
    name_filter = name_filter.lower().strip("*")
    kinds = STAGE_KINDS[state.stage]
    result = []
    for index, item in enumerate(state.items):
        if item.kind not in kinds:
            continue
        target = item.target
        if name_filter and (target is None or name_filter not in target.name.lower()):
            continue
        if state.issues_only and evaluate(item, s, with_suggestion=False).status == cv.OK:
            continue
        result.append(index)
    return result


_valid_icons = None


def kind_icon(item):
    global _valid_icons
    if item.kind == 'MATERIAL':
        return 'MATERIAL'
    if item.kind == 'TEXTURE':
        return 'IMAGE_DATA'
    if item.kind == 'FLATTEN':
        return 'NODETREE'
    if _valid_icons is None:
        _valid_icons = set(bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items.keys())
    icon = f"OUTLINER_OB_{item.obj.type}" if item.obj else ""
    return icon if icon in _valid_icons else 'OBJECT_DATA'
