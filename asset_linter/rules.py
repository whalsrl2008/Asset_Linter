"""Glue between Blender data and the pure naming logic in conventions.py."""

import difflib
import os
import re
from typing import NamedTuple

import bpy

from . import conventions as cv
from . import flatten, front, hierarchy, matconv, normals, origin, scale, scanner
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

# Category codes: a mesh is named <type>_<CATEGORY>_<Name><NN>[_<Part>], e.g. SM_FUR_Chair01.
CATEGORIES = {
    "STR": "Structure", "OPN": "Opening", "FUR": "Furniture", "APP": "Appliance", "LIT": "Lighting",
    "ELE": "Electrical", "HVC": "HVAC", "PLB": "Plumbing", "SNS": "Sensor", "FIR": "Fire", "ETC": "Other",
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
    "IfcBuildingElementProxy": "ETC",
}
# The spatial levels keep a prefix of their own: they are containers, mostly Empties.
SPATIAL_PREFIXES = {
    "IfcProject": "PRJ_", "IfcSite": "SITE_", "IfcBuilding": "BLDG_", "IfcBuildingStorey": "LV_", "IfcSpace": "SPC_",
}


def named_re(digits):
    """<Name><number of exactly `digits` digits> with an optional _<Part>: Chair01, Room01_Wall, Room01_Wall02.
    digits None: any number of digits."""
    count = "+" if digits is None else "{%d}" % digits
    return re.compile(r"[A-Z][A-Za-z0-9]*?(?<!\d)\d%s(_[A-Z][A-Za-z0-9]*)?" % count)


def number_digits(s, obj):
    """The digits an object's number must have. None for the spatial levels: their numbers carry meaning
    (building 101, floor 12, unit 1203) rather than count, so any number of digits passes."""
    return None if object_prefix(s, obj) in SPATIAL_PREFIXES.values() else s.number_digits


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
    "IfcCommunicationsAppliance": "COM_",
    "IfcElectricAppliance": "APP_",
    "IfcFurniture": "FUR_",
    "IfcBuildingElementProxy": "SM_",
}
_LEGACY_CLASSES = {prefix: ifc_class for ifc_class, prefix in IFC_PREFIXES.items()}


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
        spatial = SPATIAL_PREFIXES.get(obj.get("ifc_class"))
        if spatial is not None:
            return spatial
        if obj.type == 'LIGHT':
            return f"{s.prefix_light}{light_type(obj)}_"
        if uses_category(s, obj):
            return f"{_type_prefix(s, obj)}{category_of(s, obj)}_"
        return _type_prefix(s, obj)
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
        if body and not named_re(digits).fullmatch(body):
            if digits is None:
                issues.append((cv.ERROR, "Should be <Name><number>[_<Part>], e.g. Unit1203"))
            else:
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
        options = dict(strip_prefixes=_object_prefixes(s))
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
        digits = number_digits(s, item.obj)
        return f"{rule.prefix}<Name><{'number' if digits is None else 'N' * digits}>[_<Part>]"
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
    for prefix in sorted({p for p in _object_prefixes(s) if p}, key=len, reverse=True):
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


def _object_asset(s, obj):
    """The object's name without its prefix, category, number and part: SM_FUR_Chair01_Seat -> Chair."""
    core = cv.NUMBERED_RE.sub("", obj.name)
    prefix = object_prefix(s, obj)
    if core.startswith(prefix):
        core = core[len(prefix):]
    return re.sub(r"\d+$", "", core.split("_", 1)[0])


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
        elif re.search(r"\d$", name):
            issues.append((cv.WARNING, "AssetName is the object's name without its number"))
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
    if not any(_object_asset(s, o) == asset for o in users):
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
        asset = re.sub(r"\d+$", "", cv.make_body(cv.tokenize(rest[1]), 'PASCAL').replace("_", "")) if len(rest) > 1 else ""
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
            user = sorted(users, key=lambda o: o.name)[0]
            parts = [categories.pop(), _object_asset(s, user) or "Asset", "All"]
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


def space_name(item, s):
    """Name of the space Empty the placement row belongs under, or "" when it stands on no plane."""
    plane = bpy.data.objects.get(item.used_in) if item.used_in else None
    if plane is None:
        return ""
    body = None
    if s.object_categories:
        # SM_STR_Living01_Floor -> SPC_Living01: the name without the prefix and the part.
        core = cv.NUMBERED_RE.sub("", plane.name)
        prefix = next((p for p in sorted(_object_prefixes(s), key=len, reverse=True) if p and core.startswith(p)), "")
        body = core[len(prefix):].split("_", 1)[0] or None
    return hierarchy.group_name(plane, s, _object_prefixes(s), body)


def _evaluate_placement(item, s):
    obj = item.target
    if item.is_wall:
        if obj.get("ifc_class"):
            return Evaluation(cv.OK, [], "")
        return Evaluation(cv.WARNING, [(cv.WARNING, "Wall without an ifc_class: set IfcWall")],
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
        issues.append((cv.ERROR, "Instances at different scales: see the buttons below"))
        return Evaluation(cv.ERROR, issues, "")
    if result.state == scale.MANUAL:
        issues.append((cv.ERROR, "Armature: apply its scale by hand (Ctrl+A)"))
        return Evaluation(cv.ERROR, issues, "")
    return Evaluation(cv.ERROR, issues, "Apply scale")


def _evaluate_normals(item):
    result = normals.check(item.target)
    if result is None or not result.wrong:
        return Evaluation(cv.OK, [], "")
    count = len(result.wrong)
    if count == result.faces:
        message = "All faces point inward" if result.expected == normals.OUTWARD else \
            "All faces point outward: an interior is seen from inside"
    else:
        message = f"{count} of {result.faces} faces face the wrong way"
    return Evaluation(cv.ERROR, [(cv.ERROR, message)], f"Flip {count} face{'s' if count > 1 else ''}")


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


def can_keep(item, s):
    """True when an Origin row is flagged and its origin can be accepted where it is."""
    if item.kind != 'ORIGIN' or item.target is None:
        return False
    rule = origin.check(item.target, s)
    return rule is not None and not rule.ok


def keep_as_is(item, s):
    """Accept the row's origin as already right, without moving anything. True when something changed."""
    if not can_keep(item, s):
        return False
    origin.keep(item.target)
    return True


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
    if item.kind == 'NORMALS':
        return normals.fix(item.target)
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
    if item.kind == 'NORMALS':
        return _evaluate_normals(item)
    if item.kind == 'FLATTEN':
        issues = [(issue.severity, issue.message) for issue in flatten.check(target)]
        return Evaluation(cv.status_of(issues), issues, "")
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
    if item.kind == 'NORMALS':
        result = normals.check(target)
        shape = "Closed" if result.closed else "Open"
        facing = f"{result.expected} (guessed)" if result.guessed else result.expected
        text = f"{shape} · {facing}" if result.closed else f"{shape} · faces agree with their neighbours"
        return f"{text} · {item.instances} instances" if item.instances > 1 else text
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

