"""Material and texture naming convention (structured, the default).

Materials, two kinds told apart by the second part:
    Shared:  M_<Type>_<MaterialName>_<Color>_<NN>_<Property>     M_Met_Painted_Yel_01_Prm
    Unique:  M_<Category>_<AssetName>_<Part>_<NN>_<Property>     M_FUR_Chair01_Seat_01_Tex
             (AssetName keeps the number of the one object using it: SM_FUR_Chair01 -> Chair01;
              several objects, such as instances, share the model's name without one: Chair)
Textures take their material's name with the map type in place of the property:
    T_Met_Painted_Yel_01_BC,  T_FUR_Chair01_Seat_01_N

Pure name logic here; reading the shader and the scene is left to the callers.
"""

import re

MATERIAL_PREFIX = "M_"
INSTANCE_PREFIX = "MI_"  # Material Instance: an engine concept, not used in Blender
TEXTURE_PREFIX = "T_"

TYPES = {
    "Stn": "Stone, marble, brick", "Met": "Metal", "Pla": "Plastic", "Con": "Concrete, cement",
    "Wod": "Wood", "Fab": "Fabric", "Gls": "Glass", "Rub": "Rubber, silicone", "Pnt": "Paint, coating",
    "Emi": "Emissive", "Cer": "Ceramic, porcelain, tile", "Lth": "Leather", "Ppr": "Paper, cardboard",
}

MATERIAL_NAME_GROUPS = (
    ("Finish & treatment", ("Painted", "Polished", "Matte", "Glossy", "Brushed", "Plated", "Coated",
                            "VarnishGlossy", "VarnishSemiGloss", "VarnishMatte")),
    ("Aging & damage", ("Rusted", "Scratched", "Worn", "Dirty", "Peeling")),
    ("Pattern & structure", ("Tiled", "Corrugated", "Checkered", "Mesh", "Pressed", "Weaved")),
    ("Raw", ("Raw", "Clear")),
)
MATERIAL_NAMES = tuple(name for _group, names in MATERIAL_NAME_GROUPS for name in names)

# Color code -> (label, linear RGB used to guess the code from a material's color)
COLORS = {
    "Red": ("Red", (0.80, 0.05, 0.05)), "Org": ("Orange", (0.90, 0.30, 0.02)),
    "Yel": ("Yellow", (0.90, 0.75, 0.05)), "Grn": ("Green", (0.05, 0.50, 0.08)),
    "Blu": ("Blue", (0.03, 0.12, 0.70)), "Trp": ("Transparent", None),
    "Slv": ("Silver", (0.62, 0.62, 0.65)), "Gld": ("Gold", (0.80, 0.55, 0.15)),
    "Wht": ("White", (0.90, 0.90, 0.90)), "Blk": ("Black", (0.02, 0.02, 0.02)),
    "Gry": ("Gray", (0.22, 0.22, 0.22)), "Brn": ("Brown", (0.25, 0.10, 0.03)),
    "Bge": ("Beige", (0.70, 0.55, 0.38)), "Ivr": ("Ivory", (0.92, 0.88, 0.72)),
    "Khk": ("Khaki", (0.40, 0.38, 0.18)), "Cpr": ("Copper", (0.62, 0.22, 0.08)),
    "Pnk": ("Pink", (0.90, 0.35, 0.50)), "Prp": ("Purple", (0.30, 0.05, 0.45)),
    "Nvy": ("Navy", (0.01, 0.02, 0.15)), "Cyn": ("Cyan", (0.05, 0.60, 0.70)),
    "Mnt": ("Mint", (0.40, 0.80, 0.60)), "Olv": ("Olive", (0.20, 0.22, 0.03)),
    "Wne": ("Wine", (0.30, 0.02, 0.05)), "Brz": ("Bronze", (0.45, 0.25, 0.08)),
}

PROPERTIES = {"Prm": "parameters only, no image texture", "Tex": "uses image textures"}

# Texture usage (scanner roles) -> map type codes; a packed image is ORM or MRA by its channel order.
MAP_TYPES = {
    'BASE_COLOR': ("BC",), 'NORMAL': ("N",), 'METALLIC': ("M",), 'ROUGHNESS': ("R",),
    'EMISSION': ("E",), 'ALPHA': ("A",), 'SUBSURFACE': ("SSS",), 'COAT': ("CC",),
    'TRANSMISSION': ("TR",), 'HEIGHT': ("H",), 'SPECULAR': ("S",), 'PACKED': ("ORM", "MRA"),
}
MAP_CODES = tuple(code for codes in MAP_TYPES.values() for code in codes)
MAP_LABELS = {
    "BC": "Base Color (Albedo)", "N": "Normal", "M": "Metallic", "R": "Roughness",
    "ORM": "Occlusion · Roughness · Metallic (R G B)", "MRA": "Metallic · Roughness · AO (R G B)",
    "E": "Emissive", "A": "Alpha (Opacity)", "SSS": "Subsurface Scattering", "CC": "Clear Coat",
    "TR": "Transmission", "H": "Height (Displacement)", "S": "Specular",
}

# Words in an old name that tell the type, the surface or the color (wood_floor -> Wod, red -> Red).
TYPE_WORDS = {
    "stone": "Stn", "marble": "Stn", "brick": "Stn", "granite": "Stn",
    "metal": "Met", "steel": "Met", "iron": "Met", "aluminum": "Met", "aluminium": "Met", "chrome": "Met",
    "plastic": "Pla", "acrylic": "Pla", "concrete": "Con", "cement": "Con",
    "wood": "Wod", "wooden": "Wod", "oak": "Wod", "walnut": "Wod", "plywood": "Wod",
    "fabric": "Fab", "cloth": "Fab", "textile": "Fab", "glass": "Gls", "rubber": "Rub", "silicone": "Rub",
    "paint": "Pnt", "emissive": "Emi", "emission": "Emi", "led": "Emi", "screen": "Emi",
    "ceramic": "Cer", "porcelain": "Cer", "tile": "Cer", "leather": "Lth", "paper": "Ppr", "cardboard": "Ppr",
}
COLOR_WORDS = {label.lower(): code for code, (label, _rgb) in COLORS.items()}
COLOR_WORDS.update({"grey": "Gry", "transparent": "Trp", "clear": "Trp"})


def numbered(token, digits):
    return token.isdigit() and len(token) == digits


class Parsed:
    """A structured material or texture name split into its parts."""

    def __init__(self, kind, parts, tail):
        self.kind = kind    # 'SHARED' / 'UNIQUE'
        self.parts = parts  # Shared: Type, MaterialName, Color, NN; Unique: Category, AssetName, Part, NN
        self.tail = tail    # Property (materials) or map type (textures)

    @property
    def stem(self):
        return "_".join(self.parts)


# MARK: words a project adds (convention settings, shared through the JSON preset)

_CODE_RE = re.compile(r"[A-Z][a-z]{2}")
_WORD_RE = re.compile(r"[A-Z][A-Za-z]*")
_HEX_RE = re.compile(r"#?([0-9A-Fa-f]{6})")


def _entries(text):
    return [part.strip() for part in (text or "").split(",") if part.strip()]


def types(s=None):
    """Type code -> description: the list above plus the project's own (custom_types "Brk:Brick, ...")."""
    result = dict(TYPES)
    for entry in _entries(getattr(s, "custom_types", "")):
        code, _, label = entry.partition(":")
        if _CODE_RE.fullmatch(code.strip()):
            result.setdefault(code.strip(), label.strip() or code.strip())
    return result


def material_names(s=None):
    return tuple(name for _group, names in material_name_groups(s) for name in names)


def material_name_groups(s=None):
    extra = tuple(w for w in _entries(getattr(s, "custom_material_names", ""))
                  if _WORD_RE.fullmatch(w) and w not in MATERIAL_NAMES)
    return MATERIAL_NAME_GROUPS + ((("Project", extra),) if extra else ())


def colors(s=None):
    """Color code -> (label, linear RGB or None): the list above plus custom_colors "Tel:Teal:#008080, ..."."""
    result = dict(COLORS)
    for entry in _entries(getattr(s, "custom_colors", "")):
        code, _, rest = entry.partition(":")
        label, _, hex_ = rest.partition(":")
        code = code.strip()
        if not _CODE_RE.fullmatch(code) or code in result:
            continue
        match = _HEX_RE.fullmatch(hex_.strip())
        rgb = tuple((int(match.group(1)[i:i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4)) if match else None
        result[code] = (label.strip() or code, rgb)
    return result


def add_type(s, code, label, categories):
    """Add a Type to the convention; "" when added, else why not."""
    code, label = code.strip(), label.strip().replace(",", " ").replace(":", " ")
    if not _CODE_RE.fullmatch(code):
        return "A Type code is three letters, the first upper case (e.g. Brk)"
    if code in types(s):
        return f"{code} is a Type already"
    if code.upper() in categories or code.lower() in {c.lower() for c in categories}:
        return f"{code} reads like the object category {code.upper()}"
    s.custom_types = ", ".join(_entries(s.custom_types) + [f"{code}:{label or code}"])
    return ""


def add_material_name(s, word):
    word = word.strip()
    if not _WORD_RE.fullmatch(word):
        return "A material name is one PascalCase word of letters (e.g. Sandblasted)"
    if word in material_names(s):
        return f"{word} is in the list already"
    s.custom_material_names = ", ".join(_entries(s.custom_material_names) + [word])
    return ""


def add_color(s, code, label, hex_):
    code, label = code.strip(), label.strip().replace(",", " ").replace(":", " ")
    if not _CODE_RE.fullmatch(code):
        return "A color code is three letters, the first upper case (e.g. Tel)"
    if code in colors(s):
        return f"{code} is a color already"
    hex_ = hex_.strip()
    if hex_ and not _HEX_RE.fullmatch(hex_):
        return "The color is written as #RRGGBB"
    entry = f"{code}:{label or code}" + (f":#{_HEX_RE.fullmatch(hex_).group(1)}" if hex_ else "")
    s.custom_colors = ", ".join(_entries(s.custom_colors) + [entry])
    return ""


def kind_of(first, categories, type_codes=TYPES):
    if first in type_codes:
        return 'SHARED'
    if first in categories:
        return 'UNIQUE'
    return None


def parse(core, prefix, categories, type_codes=TYPES):
    """Split <prefix><4 parts>_<tail>; None when the second part is no Type or category, or parts are missing."""
    if not core.startswith(prefix):
        return None
    tokens = core[len(prefix):].split("_")
    if len(tokens) != 5:
        return None
    kind = kind_of(tokens[0], categories, type_codes)
    return Parsed(kind, tokens[:4], tokens[4]) if kind else None


def form(prefix, tail, kind=None):
    """The expected form; only the one for kind ('SHARED' / 'UNIQUE') when it is known."""
    shared = f"{prefix}<Type>_<MaterialName>_<Color>_<NN>_{tail}"
    unique = f"{prefix}<CATEGORY>_<AssetName>_<Part>_<NN>_{tail}"
    return {'SHARED': shared, 'UNIQUE': unique}.get(kind, f"{shared}  or  {unique}")


def stem_of(material_name, categories, type_codes=TYPES):
    """The parts a texture of this material repeats (Met_Painted_Yel_01), or None."""
    parsed = parse(re.sub(r"\.\d{3,}$", "", material_name), MATERIAL_PREFIX, categories, type_codes)
    return parsed.stem if parsed else None


def nearest_color(rgb, alpha=1.0, palette=COLORS):
    if alpha < 0.5:
        return "Trp"
    best, best_distance = None, None
    for code, (_label, ref) in palette.items():
        if ref is None:
            continue
        distance = sum((a - b) ** 2 for a, b in zip(rgb, ref))
        if best_distance is None or distance < best_distance:
            best, best_distance = code, distance
    return best
