"""Name checks: objects, lights, materials and textures against the convention.

Glue between Blender data and the pure naming logic in conventions.py. The geometry and export steps
live in steps.py; rules.py puts the two together for the sheet.
"""

import difflib
import os
import re

import bpy

from . import conventions as cv
from . import hierarchy, matconv, scanner
from .properties import OBJECT_KINDS, ROLE_LABELS

# Trailing words in texture names that the usage suffix replaces (wood_diff_4k -> T_Wood_D).
TEXTURE_WORDS = {
    "albedo", "basecolor", "base", "color", "colour", "col", "diffuse", "diff", "dif",
    "normal", "normals", "nrm", "nor", "norm", "gl", "dx",
    "roughness", "rough", "rgh", "metallic", "metalness",
    "specular", "spec", "emission", "emissive", "emit", "alpha", "opacity", "mask",
    "height", "displacement", "disp", "bump", "orm", "arm", "ao",
    "1k", "2k", "4k", "8k", "16k",
}

# Category codes: a mesh is named <type>_<CATEGORY>_<Name><NN>[_<Part>], e.g. SM_FUR_Chair01.
CATEGORIES = {
    "STR": "Structure", "OPN": "Opening", "FUR": "Furniture", "APP": "Appliance", "LIT": "Lighting",
    "ELE": "Electrical", "HVC": "HVAC", "PLB": "Plumbing", "SNS": "Sensor", "FIR": "Fire", "SGN": "Sign",
    "ETC": "Other",
}
FALLBACK_CATEGORY = "ETC"
IFC_CATEGORIES = {
    "IfcWall": "STR", "IfcSlab": "STR", "IfcCovering": "STR", "IfcRailing": "STR", "IfcSpace": "STR",
    "IfcDoor": "OPN", "IfcWindow": "OPN",
    "IfcFurniture": "FUR",
    "IfcElectricAppliance": "APP", "IfcCommunicationsAppliance": "APP",
    "IfcLightFixture": "LIT",
    "IfcElectricDistributionBoard": "ELE", "IfcSwitchingDevice": "ELE", "IfcOutlet": "ELE",
    "IfcUnitaryEquipment": "HVC", "IfcBoiler": "HVC", "IfcUnitaryControlElement": "HVC",
    "IfcAirTerminal": "HVC", "IfcAirToAirHeatRecovery": "HVC",
    "IfcSanitaryTerminal": "PLB", "IfcValve": "PLB",
    "IfcSensor": "SNS",
    "IfcFireSuppressionTerminal": "FIR",
    "IfcSign": "SGN",
    "IfcBuildingElementProxy": "ETC",
}
# The spatial levels keep a prefix of their own: they are containers, mostly Empties.
SPATIAL_PREFIXES = hierarchy.SPATIAL_PREFIXES
_SPACE_BODY_RE = re.compile(r"[A-Z][A-Za-z0-9]*(_[A-Z][A-Za-z0-9]*)?")  # the number is optional: SPC_Entrance
_FLOOR_CODE_RE = re.compile(r"B?\d+F|RF")  # LV_B1F, LV_12F, LV_RF


def named_re(digits):
    """<Name><number of exactly `digits` digits> with an optional _<Part>: Chair01, Room01_Wall, Room01_Wall02.
    digits None: any number of digits."""
    count = "+" if digits is None else "{%d}" % digits
    return re.compile(r"[A-Z][A-Za-z0-9]*?(?<!\d)\d%s(_[A-Z][A-Za-z0-9]*)?" % count)


def number_digits(s, obj):
    """The digits an object's number must have. None for the spatial levels: their numbers carry meaning
    (building 101, floor 12, unit 1203) rather than count, so any number of digits passes."""
    return None if object_prefix(s, obj) in SPATIAL_PREFIXES.values() else s.number_digits


def _spatial_body_ok(ifc_class, body):
    """Spaces need no number; a site or building may be just its number; a storey may be its floor code."""
    if ifc_class == "IfcSpace":
        return _SPACE_BODY_RE.fullmatch(body) is not None
    if ifc_class in {"IfcSite", "IfcBuilding"} and body.isascii() and body.isdigit():
        return True
    if ifc_class == "IfcBuildingStorey" and _FLOOR_CODE_RE.fullmatch(body):
        return True
    return named_re(None).fullmatch(body) is not None


def _spatial_form(ifc_class):
    """(the name's form, an example) for a spatial level."""
    if ifc_class == "IfcSpace":
        return "<Name>[<number>][_<Part>]", "Entrance"
    if ifc_class in {"IfcSite", "IfcBuilding"}:
        return "<Name><number> or <number>", "Dong101"
    if ifc_class == "IfcBuildingStorey":
        return "<Name><number> or floor code", "B1F"
    return "<Name><number>[_<Part>]", "Unit1203"


def missing_spatial_class(obj):
    """The ifc_class an Empty's name asks for (SPC_ -> IfcSpace) while it has none yet, else None."""
    return None if obj.get("ifc_class") else hierarchy.spatial_class(obj)


def number_example(digits):
    return "Chair" + "1".zfill(digits)


# With category codes off: one name prefix per IFC4 class (custom property "ifc_class").
# (Also read back with them on, to tell the category of an old name: LT_Ceiling -> LIT.)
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
    "IfcSign": "SGN_",
    "IfcCommunicationsAppliance": "COM_",
    "IfcElectricAppliance": "APP_",
    "IfcFurniture": "FUR_",
    "IfcBuildingElementProxy": "SM_",
}
_LEGACY_CLASSES = {prefix: ifc_class for ifc_class, prefix in IFC_PREFIXES.items()}


def general(s):
    return cv.General(s.max_length, s.ascii_only, s.forbid_numbered)


def is_skinned(obj):
    return obj.type == 'MESH' and (
        obj.parent_type == 'ARMATURE' or any(m.type == 'ARMATURE' for m in obj.modifiers)
    )


def _type_prefix(s, obj):
    if obj.type == 'MESH':
        return s.prefix_skinned if is_skinned(obj) else s.prefix_mesh
    return {
        'ARMATURE': s.prefix_armature,
        'LIGHT': s.prefix_light,
        'CAMERA': s.prefix_camera,
        'EMPTY': s.prefix_empty,
        'CURVE': s.prefix_curve,
    }.get(obj.type, s.prefix_other)


def uses_category(s, obj):
    return s.object_categories and obj.type == 'MESH' and obj.get("ifc_class") not in SPATIAL_PREFIXES


def name_category(s, obj, name=None):
    """The category code the name carries after its type prefix, or ""."""
    core = cv.NUMBERED_RE.sub("", obj.name if name is None else name)
    prefix = _type_prefix(s, obj)
    if prefix and not core.startswith(prefix):
        return ""
    code = core[len(prefix):].split("_", 1)[0]
    return code if code in CATEGORIES else ""


def _legacy_category(obj):
    """The category an old per-class prefix stands for (LT_Ceiling -> LIT), or ""."""
    name = obj.name
    for prefix, ifc_class in sorted(_LEGACY_CLASSES.items(), key=lambda item: len(item[0]), reverse=True):
        if name.startswith(prefix):
            # SM_ was the catch-all (IfcBuildingElementProxy): it says nothing, let the words decide.
            return "" if IFC_CATEGORIES.get(ifc_class) == FALLBACK_CATEGORY else IFC_CATEGORIES.get(ifc_class, "")
    return ""


# Words in a name that tell the category of a mesh without an ifc_class (living_wall -> STR).
CATEGORY_WORDS = {
    "STR": ("wall", "walls", "floor", "ceiling", "slab", "roof", "column", "pillar", "beam", "stair", "stairs",
            "railing", "partition"),
    "OPN": ("door", "window"),
    "FUR": ("chair", "table", "sofa", "couch", "bed", "desk", "shelf", "bookshelf", "cabinet", "stool", "bench",
            "wardrobe", "drawer", "dresser"),
    "APP": ("fridge", "refrigerator", "tv", "television", "washer", "cooktop", "oven", "microwave", "purifier",
            "appliance", "wallpad"),
    "LIT": ("lamp", "light", "bulb", "chandelier", "pendant", "sconce", "downlight"),
    "ELE": ("switch", "outlet", "socket", "plug"),
    "HVC": ("aircon", "conditioner", "boiler", "heater", "radiator", "vent", "diffuser", "fan", "thermostat"),
    "PLB": ("toilet", "sink", "basin", "faucet", "shower", "bathtub", "tub", "valve"),
    "SNS": ("sensor", "detector"),
    "FIR": ("sprinkler", "extinguisher"),
    "SGN": ("sign", "signage", "signboard", "nameplate"),
}
_WORD_CATEGORIES = {word: code for code, words in CATEGORY_WORDS.items() for word in words}


def _word_category(obj):
    """The category the words of the name suggest; the last such word wins (WallLamp -> LIT), or ""."""
    words = [re.sub(r"\d+$", "", w.lower()) for w in cv.tokenize(cv.NUMBERED_RE.sub("", obj.name))]
    return next((_WORD_CATEGORIES[w] for w in reversed(words) if w in _WORD_CATEGORIES), "")


def category_of(s, obj):
    """The category a mesh belongs in: from its ifc_class, else the valid one its name already has, else the
    one an old per-class prefix stands for, else the one the words of its name suggest."""
    return (IFC_CATEGORIES.get(obj.get("ifc_class")) or name_category(s, obj) or _legacy_category(obj)
            or _word_category(obj) or FALLBACK_CATEGORY)


# Light objects: LGT_<Type>_..., the type from the Blender light.
LIGHT_TYPES = {'POINT': "Point", 'SPOT': "Spot", 'AREA': "Area", 'SUN': "Sun"}
FIXTURE_CATEGORY = "LIT"


def light_type(obj):
    return LIGHT_TYPES.get(getattr(obj.data, "type", ""), "Point")


def is_light_fixture(s, obj):
    return obj is not None and uses_category(s, obj) and category_of(s, obj) == FIXTURE_CATEGORY


def _fixture_body(s, fixture):
    """<Name><NN> of a light fixture that follows the convention (SM_LIT_LightBulb01 -> LightBulb01), or None."""
    core = cv.NUMBERED_RE.sub("", fixture.name)
    prefix = object_prefix(s, fixture)
    if not core.startswith(prefix):
        return None
    body = core[len(prefix):].split("_", 1)[0]
    return body if named_re(s.number_digits).fullmatch(body) else None


def _fixture_lights(fixture):
    return sorted((c for c in fixture.children if c.type == 'LIGHT'), key=lambda c: c.name)


def object_prefix(s, obj):
    if s.object_categories:
        spatial = SPATIAL_PREFIXES.get(hierarchy.spatial_class(obj))
        if spatial is not None:
            return spatial
        if obj.type == 'LIGHT':
            return f"{s.prefix_light}{light_type(obj)}_"
        if uses_category(s, obj):
            return f"{_type_prefix(s, obj)}{category_of(s, obj)}_"
        return _type_prefix(s, obj)
    ifc_prefix = IFC_PREFIXES.get(hierarchy.spatial_class(obj) or obj.get("ifc_class"))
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


def object_prefixes(s):
    types = [s.prefix_mesh, s.prefix_skinned, s.prefix_armature, s.prefix_light,
             s.prefix_camera, s.prefix_empty, s.prefix_curve, s.prefix_other]
    with_codes = [f"{t}{code}_" for t in (s.prefix_mesh, s.prefix_skinned) if t for code in CATEGORIES]
    with_codes += [f"{s.prefix_light}{kind}_" for kind in LIGHT_TYPES.values() if s.prefix_light]
    return [*with_codes, *types, *IFC_PREFIXES.values(), *SPATIAL_PREFIXES.values()]


def is_instance(obj):
    """Shares its data with another object (Alt+D): Blender's '.001' numbering is how instances are told apart."""
    return obj.data is not None and obj.data.users > 1 and any(
        o.data == obj.data and o != obj for o in bpy.data.objects)


def _light_issues(obj, core, rule, s):
    """LGT_<Type>_<fixture name>[_<NN>] under a light fixture; a Sun may stand alone as LGT_Sun_<Name><NN>."""
    if not core.startswith(rule.prefix):
        own = core[len(s.prefix_light):].split("_", 1)[0] if core.startswith(s.prefix_light) else ""
        if own in LIGHT_TYPES.values():
            return [(cv.ERROR, f"{light_type(obj)} light named {own}")]
        return []  # the missing prefix is reported already
    body = core[len(rule.prefix):]
    digits = s.number_digits
    parent = obj.parent
    if is_light_fixture(s, parent):
        fixture = _fixture_body(s, parent)
        if fixture is not None:
            if len(_fixture_lights(parent)) == 1:
                if body != fixture:
                    return [(cv.ERROR, f"Should be named after its fixture: {rule.prefix}{fixture}")]
            elif not re.fullmatch(re.escape(fixture) + r"_\d{%d}" % digits, body):
                return [(cv.ERROR, f"Should be named after its fixture, numbered: "
                                   f"{rule.prefix}{fixture}_{'1'.zfill(digits)}")]
            return []
    issues = []
    if parent is not None:
        issues.append((cv.WARNING, f"Parent {parent.name} is not a light fixture (SM_{FIXTURE_CATEGORY}_...)"))
    elif obj.data is not None and obj.data.type != 'SUN':
        issues.append((cv.WARNING, f"{light_type(obj)} light outside a light fixture: "
                                   f"parent it to its SM_{FIXTURE_CATEGORY}_ mesh"))
    if body and not named_re(digits).fullmatch(body):
        issues.append((cv.ERROR, f"Should be <Name><{digits}-digit number>, e.g. Main{'1'.zfill(digits)}"))
    return issues


def _structure_issues(obj, name, rule, s):
    """Category code and <Name><NN>[_<Part>] checks of the category convention."""
    core = cv.NUMBERED_RE.sub("", name)
    if obj.type == 'LIGHT':
        return _light_issues(obj, core, rule, s)
    issues = []
    if uses_category(s, obj) and not core.startswith(rule.prefix):
        type_prefix = _type_prefix(s, obj)
        own = name_category(s, obj, core)
        wanted = IFC_CATEGORIES.get(obj.get("ifc_class"))
        if own and wanted and own != wanted:
            issues.append((cv.ERROR, f"Category {own} does not match ifc_class {obj['ifc_class']} ({wanted})"))
        elif core.startswith(type_prefix) and not own:
            issues.append((cv.ERROR, f"Missing category code after '{type_prefix}'"))
    if core.startswith(rule.prefix):
        body = core[len(rule.prefix):]
        digits = number_digits(s, obj)
        spatial = hierarchy.spatial_class(obj)
        if spatial is not None:
            if body and not _spatial_body_ok(spatial, body):
                form, example = _spatial_form(spatial)
                issues.append((cv.ERROR, f"Should be {form}, e.g. {example}"))
        elif body and not named_re(digits).fullmatch(body):
            issues.append((cv.ERROR, f"Should be <Name><{digits}-digit number>[_<Part>], "
                                     f"e.g. {number_example(digits)}"))
    return issues


def _texture_suffixes(s):
    return [getattr(s, "suffix_" + role.lower()) for role in ROLE_LABELS if role != 'NONE']


def texture_suffix(s, role):
    if role == 'NONE' or not s.texture_require_suffix:
        return ""
    return getattr(s, "suffix_" + role.lower())


def rule_for(item, s):
    if item.kind in OBJECT_KINDS:
        return cv.Rule(object_prefix(s, item.obj), "", s.object_case, s.object_pattern)
    if item.kind == 'MATERIAL' and s.material_structure:
        return cv.Rule(matconv.MATERIAL_PREFIX, "", 'ANY', s.material_pattern)
    if item.kind == 'TEXTURE' and s.material_structure:
        return cv.Rule(matconv.TEXTURE_PREFIX, "", 'ANY', s.texture_pattern)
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

    if item.kind == 'OBJECT' and s.object_categories:
        return _suggest_object(target, rule, s, is_taken)
    if item.kind == 'MATERIAL' and s.material_structure:
        return suggest_material(target, s, is_taken)
    if item.kind == 'TEXTURE' and s.material_structure:
        return suggest_texture(item, target, s)
    if item.kind == 'OBJECT':
        fallback = target.data.name if target.data else target.type.title()
        options = dict(strip_prefixes=object_prefixes(s))
    elif item.kind == 'MATERIAL':
        fallback = "Material"
        options = dict(strip_prefixes=[s.prefix_material])
    else:
        fallback = bpy.path.display_name_from_filepath(target.filepath) or "Texture"
        options = dict(strip_prefixes=[s.prefix_texture], strip_suffixes=_texture_suffixes(s),
                       drop_words=TEXTURE_WORDS)
    return cv.suggest(target.name, rule, fallback=fallback, is_taken=is_taken, **options)


def expected(item, s):
    """The expected form of the item's name, for the details panels."""
    rule = rule_for(item, s)
    if item.kind == 'MATERIAL' and s.material_structure:
        core = cv.NUMBERED_RE.sub("", item.target.name) if item.target else ""
        first = core[len(matconv.MATERIAL_PREFIX):].split("_", 1)[0] if core.startswith(matconv.MATERIAL_PREFIX) else ""
        kind = matconv.kind_of(first, CATEGORIES, matconv.types(s))
        return matconv.form(matconv.MATERIAL_PREFIX, "<Prm|Tex>", kind)
    if item.kind == 'TEXTURE' and s.material_structure:
        return f"{matconv.TEXTURE_PREFIX}<its material's parts>_<MapType>"
    if item.kind == 'OBJECT' and s.object_categories:
        spatial = hierarchy.spatial_class(item.obj)
        if spatial is not None:
            return rule.prefix + _spatial_form(spatial)[0]
        return f"{rule.prefix}<Name><{'N' * number_digits(s, item.obj)}>[_<Part>]"
    return f"{rule.prefix}<{cv.CASE_LABELS[rule.case]}>{rule.suffix}"


def _passes(obj, name, s):
    rule = cv.Rule(object_prefix(s, obj), "", s.object_case, s.object_pattern)
    checks = general(s)
    checks.forbid_numbered = False
    issues = cv.check(name, rule, checks) + _structure_issues(obj, name, rule, s)
    return cv.status_of(issues) == cv.OK


def _next_instance_name(base):
    """base.001, base.002 ...: the first one no object holds."""
    number = 1
    while bpy.data.objects.get(f"{base}.{number:03d}") is not None:
        number += 1
    return f"{base}.{number:03d}"


def _suggest_object(obj, rule, s, is_taken):
    """<prefix><Name><NN>[_<Part>]. Instances share one name, numbered the way Blender numbers duplicates
    (SM_FUR_Chair01, SM_FUR_Chair01.001 ...): the name of an instance that already follows the convention,
    else the suggestion for the instance whose name is closest to it."""
    if obj.type == 'LIGHT':
        return _suggest_light(obj, rule, s, is_taken)
    if not is_instance(obj):
        return _suggest_plain(obj, rule, s, is_taken)
    own = cv.NUMBERED_RE.sub("", obj.name)
    siblings = sorted((o for o in bpy.data.objects if o.data == obj.data), key=lambda o: o.name)
    for other in siblings:
        base = cv.NUMBERED_RE.sub("", other.name)
        if other != obj and _passes(other, base, s):
            if own == base:
                return ""  # already one of them
            return base if bpy.data.objects.get(base) is None else _next_instance_name(base)

    def errors(other):
        lead_rule = cv.Rule(object_prefix(s, other), "", s.object_case, s.object_pattern)
        return len(cv.check(other.name, lead_rule, general(s)) + _structure_issues(other, other.name, lead_rule, s))

    lead = min(siblings, key=lambda o: (errors(o), o.name))
    lead_rule = cv.Rule(object_prefix(s, lead), "", s.object_case, s.object_pattern)
    name = _suggest_plain(lead, lead_rule, s, lambda n: bpy.data.objects.get(n) not in (None, lead))
    return name if obj == lead else _next_instance_name(name)


def _suggest_light(obj, rule, s, is_taken):
    """Named after its light fixture (numbered when the fixture holds several lights), else rebuilt."""
    parent = obj.parent
    fixture = None
    if is_light_fixture(s, parent):
        fixture = _fixture_body(s, parent)
        if fixture is None:
            # The fixture is not named yet: follow the name it will get.
            parent_rule = cv.Rule(object_prefix(s, parent), "", s.object_case, s.object_pattern)
            suggested = _suggest_object(parent, parent_rule, s,
                                        lambda n: bpy.data.objects.get(n) not in (None, parent))
            if suggested.startswith(parent_rule.prefix):
                fixture = cv.NUMBERED_RE.sub("", suggested)[len(parent_rule.prefix):].split("_", 1)[0]
    if fixture is None:
        return _suggest_plain(obj, rule, s, is_taken)
    lights = _fixture_lights(parent)
    if len(lights) == 1:
        return f"{rule.prefix}{fixture}"
    number = lights.index(obj) + 1
    while True:
        candidate = f"{rule.prefix}{fixture}_{number:0{s.number_digits}d}"
        if not is_taken(candidate):
            return candidate
        number += 1


def _suggest_plain(obj, rule, s, is_taken):
    base = cv.NUMBERED_RE.sub("", obj.name)
    structured = base.startswith(rule.prefix)
    for prefix in sorted({p for p in object_prefixes(s) if p}, key=len, reverse=True):
        if base.lower().startswith(prefix.lower()):
            base = base[len(prefix):]
            break
    segments = [seg for seg in base.split("_") if seg]
    # A name already in the convention keeps its part (Room01_Wall); otherwise every word goes in the name.
    words, part, number = [], [], None
    for index, segment in enumerate(segments):
        trailing = re.fullmatch(r"(.*?)(\d+)", segment)
        if trailing and number is None and (index == 0 or not structured):
            number, segment = int(trailing.group(2)), trailing.group(1)
        tokens = cv.tokenize(segment)
        if structured and index > 0:
            part.extend(tokens)
        else:
            words.extend(tokens)
    if not words or not base.isascii():
        fallback = obj.data.name if obj.data is not None else obj.type.title()
        words = [t for t in cv.tokenize(cv.NUMBERED_RE.sub("", fallback)) if not t.isdigit()] or ["Asset"]
    name = "".join(cv._capitalize(w) for w in words if not w.isdigit()) or "Asset"
    tail = "_" + "".join(cv._capitalize(w) for w in part) if part else ""
    number = number or 1
    digits = number_digits(s, obj) or s.number_digits  # spatial levels: at least that many
    candidate = f"{rule.prefix}{name}{number:0{digits}d}{tail}"
    while is_taken(candidate):
        number += 1
        candidate = f"{rule.prefix}{name}{number:0{digits}d}{tail}"
    return candidate


# MARK: materials and textures (structured)

_PASCAL_RE = re.compile(r"[A-Z][A-Za-z0-9]*")


def _near_code(token, s=None):
    """The Type or category code a wrongly cased token stands for (met -> Met), or ""."""
    lowered = token.lower()
    return next((code for code in (*matconv.types(s), *CATEGORIES) if code.lower() == lowered), "")


def material_users(material):
    return [o for o in bpy.data.objects if any(slot.material == material for slot in o.material_slots)]


def has_image_textures(material):
    return any(True for _ in scanner.iter_textures(material))


def object_asset(s, obj):
    """The object's name without its prefix, category and part, keeping its number: SM_FUR_Chair01_Seat ->
    Chair01."""
    core = cv.NUMBERED_RE.sub("", obj.name)
    prefix = object_prefix(s, obj)
    if core.startswith(prefix):
        core = core[len(prefix):]
    return core.split("_", 1)[0]


def _unnumbered(asset):
    return re.sub(r"\d+$", "", asset)


def material_assets(s, material, users=None):
    """The AssetNames a unique material may take. Made for one object, it names that object with its number
    (Chair01); used by several (instances, or copies of the same model) it names the model without one
    (Chair)."""
    if users is None:
        users = [o for o in material_users(material) if o.type == 'MESH']
    assets = sorted({object_asset(s, o) for o in users})
    if len(users) > 1:
        return sorted({_unnumbered(a) or a for a in assets})
    return assets


def material_issues(material, s):
    """Shared / Unique structure, vocabularies, the variant number, Prm/Tex against the shader and, for a
    unique material, the objects that use it."""
    core = cv.NUMBERED_RE.sub("", material.name)
    if core.startswith(matconv.INSTANCE_PREFIX):
        return [(cv.ERROR, "MI_ (Material Instance) is for engines: use M_ in Blender")]
    if not core.startswith(matconv.MATERIAL_PREFIX):
        return []  # the missing prefix is reported already
    tokens = core[len(matconv.MATERIAL_PREFIX):].split("_")
    type_codes = matconv.types(s)
    kind = matconv.kind_of(tokens[0], CATEGORIES, type_codes)
    if kind is None:
        near = _near_code(tokens[0], s)
        if near in CATEGORIES and tokens[0][:1].isupper() and tokens[0][1:].islower():
            # Written like a Type (Etc): don't send a shared material to the unique form.
            return [(cv.ERROR, f"Unknown Type '{tokens[0]}' ({near} is an object category, for unique materials)")]
        if near:
            return [(cv.ERROR, f"'{tokens[0]}' should be {near}")]
        return [(cv.ERROR, f"Unknown Type or category '{tokens[0]}'")]
    if len(tokens) != 5:
        return _missing_parts(tokens, kind, s)
    issues = []
    _first, name, third, number, prop = tokens
    if kind == 'SHARED':
        names, palette = matconv.material_names(s), matconv.colors(s)
        if name not in names:
            issues.append((cv.WARNING, f"Unknown material name '{name}'"))
        if third not in palette:
            issues.append((cv.ERROR, f"Unknown color '{third}'"))
    else:
        if not _PASCAL_RE.fullmatch(name):
            issues.append((cv.WARNING, "AssetName should be PascalCase"))
        if not _PASCAL_RE.fullmatch(third):
            issues.append((cv.WARNING, "Part should be PascalCase (All for the whole object)"))
        issues += _unique_users(material, tokens[0], name, s)
    if not matconv.numbered(number, s.number_digits):
        issues.append((cv.ERROR, f"Variant number should have {s.number_digits} digits (e.g. {'1'.zfill(s.number_digits)})"))
    expected = "Tex" if has_image_textures(material) else "Prm"
    if prop not in matconv.PROPERTIES:
        issues.append((cv.ERROR, "Should end in _Prm (no image texture) or _Tex"))
    elif prop != expected:
        why = "Uses image textures" if expected == "Tex" else "Uses no image texture"
        issues.append((cv.ERROR, f"{why}: should end in _{expected}"))
    return issues


_SLOTS = {'SHARED': ("MaterialName", "Color", "NN", "Property"),
          'UNIQUE': ("AssetName", "Part", "NN", "Property")}
_SLOT_LABELS = {"MaterialName": "material name", "Color": "color", "NN": "variant number", "Property": "Prm/Tex",
                "AssetName": "asset name", "Part": "part"}


def _missing_parts(tokens, kind, s):
    """Which parts a material name lacks (or has too many of), shown in place: M_Met_Brushed_<Color>_01_Prm."""
    names, palette = matconv.material_names(s), matconv.colors(s)

    def fits(slot, token):
        if slot == "NN":
            return token.isdigit()
        if slot == "Property":
            return token in matconv.PROPERTIES
        if token.isdigit() or token in matconv.PROPERTIES:
            return False
        if slot == "Color":
            return token in palette
        if slot == "MaterialName":
            return token not in palette or token in names
        return True  # AssetName, Part: any word

    rest, parts, missing = list(tokens[1:]), [tokens[0]], []
    for slot in _SLOTS[kind]:
        if rest and fits(slot, rest[0]):
            parts.append(rest.pop(0))
        else:
            parts.append(f"<{slot}>")
            missing.append(slot)
    shown = matconv.MATERIAL_PREFIX + "_".join(parts)
    issues = []
    if missing:
        issues.append((cv.ERROR, f"Missing {', '.join(_SLOT_LABELS[m] for m in missing)}: {shown}"))
    if rest:
        issues.append((cv.ERROR, f"Extra part{'s' if len(rest) > 1 else ''} {', '.join(rest)}"))
    return issues


def issue_help(message, s):
    """The list an issue refers to, for a tooltip: the codes and words to pick from, or ""."""
    def lines(title, items):
        return title + "\n" + "\n".join(f"  {code}  ·  {label}" for code, label in items)

    text = message.lower()
    types = lines("Types", matconv.types(s).items())
    categories = lines("Object categories", CATEGORIES.items())
    if "unknown type" in text or "should be" in text and "'" in text and "<" not in text:
        return f"{types}\n\n{categories}"
    if "category" in text:
        return categories
    if "material name" in text:
        return "Material names\n" + "\n".join(f"  {group}: {', '.join(names)}"
                                              for group, names in matconv.material_name_groups(s))
    if "map type" in text or ("should end in _" in text and "used as" in text):
        return lines("Map types", matconv.MAP_LABELS.items())
    if "unknown color" in text or "missing color" in text:
        return lines("Colors", ((code, label) for code, (label, _rgb) in matconv.colors(s).items()))
    if "coordinates" in text:
        return ("Procedural textures on Generated or Object coordinates only export through an object UV bake, "
                "which is not supported yet. Feed the texture UV coordinates, or bake it to an image.")
    if "instances at different scales" in text:
        return ("Instances share one mesh, and one mesh can't hold two sizes.\n"
                "Make Single User & Apply: each scale gets its own copy of the mesh, then the scale is applied "
                "(instances at the same scale keep sharing one); nothing moves on screen.\n"
                "Reset to 1, 1, 1: sets the value only; the object changes size on screen.")
    if "faces point" in text or "face the wrong way" in text:
        return ("Faces should point the way the mesh is seen from: outward for objects, inward for an interior "
                "seen from inside (a room). The direction is guessed (a closed mesh with other objects inside it, "
                "or an IfcSpace, is an interior) or set in Normals in the details.\n"
                "Fix flips the wrong faces; instances share the mesh and are fixed together.")
    if "armature" in text and "scale" in text:
        return "Bones, poses and the meshes the armature deforms all follow its scale, so it is left to you."
    if "variant number" in text:
        return f"{s.number_digits} digits, e.g. {'1'.zfill(s.number_digits)}"
    return ""


def _unique_users(material, category, asset, s):
    users = [o for o in material_users(material) if o.type == 'MESH']
    if not users:
        return []
    issues = []
    if not any(category_of(s, o) == category for o in users):
        found = ", ".join(sorted({category_of(s, o) for o in users}))
        issues.append((cv.WARNING, f"Used by {found} objects, not {category}"))
    assets = material_assets(s, material, users)
    if asset not in assets:
        same = [a for a in assets if _unnumbered(a) == _unnumbered(asset)]
        if same and len(users) == 1:
            # M_APP_AirPurifier_Body_01_Tex on SM_APP_AirPurifier04 alone: the number is all that is missing.
            issues.append((cv.WARNING, f"AssetName takes the object's number: {same[0]}"))
        elif same:
            # M_OPN_Door01_All_01_Tex on Door01 and its instances: the model, not one of them.
            issues.append((cv.WARNING, f"Used by {len(users)} objects: AssetName without the number: {same[0]}"))
        else:
            names = ", ".join(sorted(o.name for o in users)[:3])
            issues.append((cv.WARNING, f"No object named {asset} uses it (used by {names})"))
    return issues


def _material_rgb(material):
    tree = material.node_tree
    bsdf = next((n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if tree else None
    if bsdf is not None:
        color = bsdf.inputs["Base Color"].default_value
        alpha = bsdf.inputs["Alpha"].default_value if "Alpha" in bsdf.inputs else 1.0
        return tuple(color[:3]), alpha
    return tuple(material.diffuse_color[:3]), material.diffuse_color[3]


def _vocab(token, words, close=False):
    """The vocabulary word a token stands for, ignoring case (or spelled closely: Tile -> Tiled), or ""."""
    lowered = token.lower()
    exact = next((w for w in words if w.lower() == lowered), "")
    if exact or not close:
        return exact
    match = difflib.get_close_matches(lowered, [w.lower() for w in words], n=1, cutoff=0.75)
    return next((w for w in words if match and w.lower() == match[0]), "")


def suggest_material(material, s, is_taken):
    """Rebuild the name in the convention, keeping what the old name already says. "" when it can't be told
    whether the material is shared (no Type found) or unique (no single category among its objects)."""
    core = cv.NUMBERED_RE.sub("", material.name)
    for prefix in (matconv.INSTANCE_PREFIX, matconv.MATERIAL_PREFIX, s.prefix_material):
        if prefix and core.startswith(prefix):
            core = core[len(prefix):]
            break
    tokens = [t for t in core.split("_") if t]
    words = [w.lower() for w in cv.tokenize(core)]
    prop = "Tex" if has_image_textures(material) else "Prm"
    number = next((int(t) for t in tokens if t.isdigit()), None)
    rest = [t for t in tokens if not t.isdigit() and t not in matconv.PROPERTIES]
    first = _near_code(rest[0], s) if rest else ""
    type_codes, names, palette = matconv.types(s), matconv.material_names(s), matconv.colors(s)
    if first in CATEGORIES and rest[0] != first:
        first = ""  # 'Etc' or 'fur': too unsure to call it unique; let the words decide

    if first in CATEGORIES:
        asset = cv.make_body(cv.tokenize(rest[1]), 'PASCAL').replace("_", "") if len(rest) > 1 else ""
        assets = material_assets(s, material)
        if asset not in assets:
            # Chair on SM_FUR_Chair01 alone takes its number; Chair01 on several chairs drops it.
            asset = next((a for a in assets if _unnumbered(a) == _unnumbered(asset)), asset)
        part = cv.make_body(cv.tokenize(rest[2]), 'PASCAL').replace("_", "") if len(rest) > 2 else "All"
        parts = [first, asset or "Asset", part]
    else:
        known = first in type_codes
        if known:
            kind_type, rest = first, rest[1:]
        else:
            kind_type = next((matconv.TYPE_WORDS[w] for w in words if w in matconv.TYPE_WORDS), "")
        users = [o for o in material_users(material) if o.type == 'MESH']
        categories = {category_of(s, o) for o in users}
        if not kind_type and prop == "Tex" and len(categories) == 1:
            parts = [categories.pop(), (material_assets(s, material, users) or ["Asset"])[0], "All"]
        elif not kind_type:
            return ""
        else:
            name = next((_vocab(t, names) for t in rest if _vocab(t, names)), "")
            if not name and known and rest:
                # Already in the structure: keep its word, spelled like the list when it is close.
                name = (_vocab(rest[0], names, close=True)
                        or cv.make_body(cv.tokenize(rest[0]), 'PASCAL').replace("_", ""))
            if not name:
                name = next((n for n in names if n.lower() in words), "Raw")
            color = next((_vocab(t, palette) for t in rest if _vocab(t, palette)), "")
            if not color:
                color = next((matconv.COLOR_WORDS[w] for w in words if w in matconv.COLOR_WORDS), "")
            if not color:
                color = matconv.nearest_color(*_material_rgb(material), palette=palette)
            parts = [kind_type, name, color]

    number = number or 1
    while True:
        candidate = f"{matconv.MATERIAL_PREFIX}{'_'.join(parts)}_{number:0{s.number_digits}d}_{prop}"
        if not is_taken(candidate):
            return candidate
        number += 1


def _texture_stems(item, s):
    """The parts its materials' names give a texture: from the name, or from the suggested name while the
    material does not follow the convention yet."""
    stems = []
    for material in _texture_materials(item):
        stem = matconv.stem_of(material.name, CATEGORIES, matconv.types(s))
        if stem is None:
            suggested = suggest_material(material, s, lambda n: bpy.data.materials.get(n) not in (None, material))
            stem = matconv.stem_of(suggested, CATEGORIES, matconv.types(s)) if suggested else None
        if stem:
            stems.append(stem)
    return stems


def _texture_materials(item):
    """The materials whose shaders use the image now (renaming a material must not lose its textures)."""
    image = item.image
    return [m for m in bpy.data.materials
            if m.node_tree is not None and any(used == image for _top, _node, used in scanner.iter_textures(m))]


def _map_codes(item, image):
    """The map types the image's use allows: ('BC',) for a base color; () when the use is unknown."""
    codes = matconv.MAP_TYPES.get(item.role, ())
    if item.role == 'PACKED':
        for material in _texture_materials(item):
            for _top, node, used in scanner.iter_textures(material):
                if used == image:
                    order = scanner.packed_order(node)
                    if order:
                        return (order,)
    return codes


def texture_issues(item, image, s):
    """Map type against the shader, the name against its material's, and the file: name, packing, folder."""
    core = cv.EXTENSION_RE.sub("", cv.NUMBERED_RE.sub("", image.name))
    issues = []
    if core.startswith(matconv.TEXTURE_PREFIX):
        tokens = core[len(matconv.TEXTURE_PREFIX):].split("_")
        code, stem = tokens[-1], "_".join(tokens[:-1])
        allowed = _map_codes(item, image)
        if code not in matconv.MAP_CODES:
            issues.append((cv.ERROR, "Missing map type at the end"))
        elif allowed and code not in allowed:
            issues.append((cv.WARNING, f"Used as {ROLE_LABELS[item.role]}: should end in _{allowed[0]}"))
        stems = [st for st in (matconv.stem_of(m.name, CATEGORIES, matconv.types(s))
                               for m in _texture_materials(item)) if st]
        if stems and stem not in stems:
            issues.append((cv.WARNING, f"Should follow its material: T_{stems[0]}_<MapType>"))
        elif not stems and matconv.parse(core, matconv.TEXTURE_PREFIX, CATEGORIES, matconv.types(s)) is None:
            kind = matconv.kind_of(tokens[0], CATEGORIES, matconv.types(s))
            issues.append((cv.ERROR, "Should be " + matconv.form(matconv.TEXTURE_PREFIX, "<MapType>", kind)))
    issues += _file_issues(image, core, s)
    return issues


def _file_issues(image, core, s):
    issues = []
    if image.packed_file is not None:
        issues.append((cv.WARNING, "Packed into the .blend: keep textures as files in the texture folder"))
    if image.source not in {'FILE', 'SEQUENCE', 'TILED'} or not image.filepath:
        return issues
    path = bpy.path.abspath(image.filepath)
    base = os.path.splitext(os.path.basename(path))[0]
    if base and base != core:
        issues.append((cv.WARNING, f"File name '{os.path.basename(path)}' differs from the image name"))
    folders = [f.strip().lower() for f in s.texture_folders.split(",") if f.strip()]
    parts = {p.lower() for p in re.split(r"[\\/]", path)}
    if folders and image.packed_file is None and not parts & set(folders):
        issues.append((cv.WARNING, f"Not in a texture folder ({s.texture_folders})"))
    return issues


def suggest_texture(item, image, s):
    core = cv.EXTENSION_RE.sub("", cv.NUMBERED_RE.sub("", image.name))
    stems = _texture_stems(item, s)
    tokens = core[len(matconv.TEXTURE_PREFIX):].split("_") if core.startswith(matconv.TEXTURE_PREFIX) else []
    allowed = _map_codes(item, image)
    code = allowed[0] if allowed else (tokens[-1] if tokens and tokens[-1] in matconv.MAP_CODES else "")
    if not stems or not code:
        return ""
    candidate = f"{matconv.TEXTURE_PREFIX}{stems[0]}_{code}"
    return "" if candidate == image.name else candidate


# MARK: the sheet's name rows

def evaluate(item, s, with_suggestion=True):
    """Issues and suggested name of an Objects, Materials or Textures row (its target exists)."""
    target = item.target
    rule = rule_for(item, s)
    checks = general(s)
    if item.kind == 'OBJECT' and checks.forbid_numbered and is_instance(target):
        checks.forbid_numbered = False  # SM_FUR_Chair01.001 is the second Chair01
    issues = cv.check(target.name, rule, checks, strip_extension=item.kind == 'TEXTURE')
    if item.kind == 'MATERIAL' and s.material_structure:
        issues += material_issues(target, s)
    elif item.kind == 'TEXTURE' and s.material_structure:
        issues += texture_issues(item, target, s)
    if item.kind == 'OBJECT' and s.object_categories:
        structure = _structure_issues(target, target.name, rule, s)
        if structure and (structure[0][1].startswith(("Category", "Missing category"))
                          or " light named " in structure[0][1]):
            # Says more than the generic missing prefix.
            issues = [i for i in issues if not i[1].startswith("Missing prefix")]
        issues += structure
    needed = missing_spatial_class(target) if item.kind == 'OBJECT' else None
    if needed:
        issues.append((cv.WARNING, f"No ifc_class yet: Apply sets {needed}"))
    suggestion = ""
    if with_suggestion and needed:
        suggestion = f"ifc_class = {needed}"  # Apply only marks it; its name stays as the person wrote it
    elif with_suggestion and issues:
        suggestion = suggest_for(item, target, rule, s)
        if suggestion == target.name:
            suggestion = ""
    return cv.Evaluation(cv.status_of(issues), issues, suggestion)


def material_follows(material, s):
    """True when the material's name has no issues: the one to keep among materials that are alike."""
    if s.material_structure:
        rule = cv.Rule(matconv.MATERIAL_PREFIX, "", 'ANY', s.material_pattern)
    else:
        rule = cv.Rule(s.prefix_material, "", s.material_case, s.material_pattern)
    issues = cv.check(material.name, rule, general(s))
    if s.material_structure:
        issues += material_issues(material, s)
    return not issues


def info(item):
    """The Info column of a name row."""
    if item.kind == 'MATERIAL' and item.similar:
        return f"{item.used_in} · alike {item.similar}" if item.used_in else f"Alike {item.similar}"
    target = item.target
    if item.kind == 'OBJECT':
        kind = "Skinned Mesh" if is_skinned(target) else target.type.title()
        ifc_class = target.get("ifc_class")
        return f"{kind} · {ifc_class}" if ifc_class else kind
    if item.kind == 'TEXTURE':
        return f"{ROLE_LABELS[item.role]} · {item.used_in}"
    return item.used_in
