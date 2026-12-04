import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    FloatProperty,
    EnumProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import AddonPreferences, PropertyGroup

from . import conventions, front, i18n, isolate, navigation

KIND_ITEMS = [
    ('OBJECT', "Objects", "Object names", 'OBJECT_DATA', 1),
    ('MATERIAL', "Materials", "Material names", 'MATERIAL', 2),
    ('TEXTURE', "Textures", "Image texture names used in shaders", 'IMAGE_DATA', 3),
    ('FLATTEN', "Flatten", "Material shader setups that USD / USDZ export would lose", 'NODETREE', 4),
    ('PLACE', "Placement", "Objects standing on floor planes, grouped per plane", 'OUTLINER', 5),
    ('FRONT', "Front", "Which side of each model is its front", 'ORIENTATION_LOCAL', 6),
    ('ORIGIN', "Origin", "Where each model's origin sits", 'OBJECT_ORIGIN', 7),
    ('SCALE', "Scale", "Objects whose scale is not 1, 1, 1", 'FULLSCREEN_ENTER', 8),
    ('NORMALS', "Normals", "Meshes with faces facing the wrong way", 'NORMALS_FACE', 9),
]
# Kinds whose target is an object.
OBJECT_KINDS = {'OBJECT', 'PLACE', 'FRONT', 'ORIGIN', 'SCALE', 'NORMALS'}
# Object kinds whose rows of instances sharing one data-block fold into one (placement differs per object).
INSTANCE_KINDS = OBJECT_KINDS - {'PLACE'}

# The checks run in this order: object names, then material and texture names, then export readiness.
STAGE_ITEMS = [
    ('SCALE', "Geometry", "Step 1: every object at scale 1, 1, 1, and every face facing the way it is seen from",
     'FULLSCREEN_ENTER', 6),
    ('ORIGIN', "Origin", "Step 2: each model's origin, by its mount or picked in the preview", 'OBJECT_ORIGIN', 5),
    ('HIERARCHY', "Hierarchy", "Step 3: group the objects standing on each floor plane", 'OUTLINER', 3),
    ('FRONT', "Front", "Step 4: pick each model's front face in the preview", 'ORIENTATION_LOCAL', 4),
    ('OBJECTS', "Objects", "Step 5: object names", 'OBJECT_DATA', 0),
    ('MATERIALS', "Materials", "Step 6: material and texture names", 'MATERIAL', 1),
    ('EXPORT', "Export", "Step 7: shaders must be flat (image textures only) before USDZ export", 'EXPORT', 2),
]
STAGE_KINDS = {'SCALE': {'SCALE', 'NORMALS'}, 'ORIGIN': {'ORIGIN'}, 'HIERARCHY': {'PLACE'}, 'FRONT': {'FRONT'}, 'OBJECTS': {'OBJECT'},
               'MATERIALS': {'MATERIAL', 'TEXTURE'}, 'EXPORT': {'FLATTEN'}}

ROLE_ITEMS = [
    ('NONE', "Unknown", "Usage could not be detected, no suffix is required"),
    ('BASE_COLOR', "Base Color", ""),
    ('NORMAL', "Normal", ""),
    ('ROUGHNESS', "Roughness", ""),
    ('METALLIC', "Metallic", ""),
    ('SPECULAR', "Specular", ""),
    ('EMISSION', "Emission", ""),
    ('ALPHA', "Alpha", ""),
    ('HEIGHT', "Height", "Bump / displacement"),
    ('PACKED', "Packed", "Several channels packed into one image (e.g. ORM)"),
    ('SUBSURFACE', "Subsurface", "Subsurface scattering"),
    ('COAT', "Clear Coat", ""),
    ('TRANSMISSION', "Transmission", ""),
]
ROLE_LABELS = {key: label for key, label, _ in ROLE_ITEMS}

SCOPE_ITEMS = [
    ('SELECTED', "Selected", "Selected objects and their materials"),
    ('SCENE', "Scene", "Objects in the current scene and their materials"),
    ('FILE', "File", "Every object and material in the file, including unused ones"),
]


def _case(default):
    return EnumProperty(name="Case", items=conventions.CASE_ITEMS, default=default)


def _pattern():
    return StringProperty(
        name="Regex",
        description="Optional regular expression the whole name must match, on top of the rules above",
    )


class ASSETLINTER_Conventions(PropertyGroup):
    max_length: IntProperty(name="Max Length", default=64, min=0, description="0 = unlimited")
    ascii_only: BoolProperty(name="ASCII Only", default=True,
                             description="Flag names with non-ASCII characters (e.g. Korean)")
    forbid_numbered: BoolProperty(name="Flag '.001'", default=True,
                                  description="Flag Blender's automatic duplicate numbering")

    object_case: _case('PASCAL')
    object_categories: BoolProperty(
        name="Category Codes", default=True,
        description="Mesh names as <type>_<CATEGORY>_<Name><NN>[_<Part>] (SM_FUR_Chair01, SM_STR_Room01_Wall), "
                    "the category following ifc_class; other objects as <type>_<Name><NN>. "
                    "Off: one prefix per IFC class (FUR_, LT_ ...)",
    )
    number_digits: IntProperty(
        name="Number Digits", default=2, min=1, max=6,
        description="Digits in the number after an object's name (2: Chair01, 3: Chair001 for larger projects); "
                    "exactly this many",
    )
    prefix_mesh: StringProperty(name="Static Mesh", default="SM_")
    prefix_skinned: StringProperty(name="Skinned Mesh", default="SK_",
                                   description="Mesh deformed by an armature")
    prefix_armature: StringProperty(name="Armature", default="SKEL_")
    prefix_light: StringProperty(name="Light", default="LGT_")
    prefix_camera: StringProperty(name="Camera", default="CAM_")
    prefix_empty: StringProperty(name="Empty", default="")
    prefix_curve: StringProperty(name="Curve", default="")
    prefix_other: StringProperty(name="Other", default="")
    object_pattern: _pattern()
    floor_pattern: StringProperty(
        name="Floor Planes", default="SM_STR_*_Floor*",
        description="Names of the planes objects stand on, with * and ? wildcards; separate several with commas",
    )
    wall_pattern: StringProperty(
        name="Walls", default="SM_STR_*_Wall*",
        description="Names of the wall meshes; a wall object's origin belongs on the side touching the nearest one",
    )
    front_axis: EnumProperty(
        name="Front Axis", items=front.AXIS_ITEMS, default='-Y',
        description="Local axis every model's front faces after the Front step",
    )

    material_structure: BoolProperty(
        name="Structured Names", default=True,
        description="Materials as M_<Type>_<MaterialName>_<Color>_<NN>_<Prm|Tex> (shared) or "
                    "M_<CATEGORY>_<AssetName>_<Part>_<NN>_<Prm|Tex> (unique), textures as T_<material parts>_<MapType>. "
                    "Off: prefix, case and usage suffix only",
    )
    texture_folders: StringProperty(
        name="Texture Folders", default="03_Textures, textures",
        description="Image files are expected inside one of these folders (comma separated); "
                    "with Structured Names on",
    )
    custom_types: StringProperty(
        name="Extra Types", default="",
        description="Material Types the project adds, as Code:Description separated by commas (e.g. Brk:Brick)",
    )
    custom_material_names: StringProperty(
        name="Extra Material Names", default="",
        description="Surface words the project adds, separated by commas (e.g. Sandblasted, Embossed)",
    )
    custom_colors: StringProperty(
        name="Extra Colors", default="",
        description="Colors the project adds, as Code:Name:#RRGGBB separated by commas (e.g. Tel:Teal:#008080)",
    )
    material_case: _case('PASCAL')
    prefix_material: StringProperty(name="Prefix", default="M_")
    material_pattern: _pattern()

    texture_case: _case('PASCAL')
    prefix_texture: StringProperty(name="Prefix", default="T_")
    texture_require_suffix: BoolProperty(name="Require Usage Suffix", default=True,
                                         description="Require a suffix based on which shader input the texture feeds")
    suffix_base_color: StringProperty(name="Base Color", default="_D")
    suffix_normal: StringProperty(name="Normal", default="_N")
    suffix_roughness: StringProperty(name="Roughness", default="_R")
    suffix_metallic: StringProperty(name="Metallic", default="_M")
    suffix_specular: StringProperty(name="Specular", default="_S")
    suffix_emission: StringProperty(name="Emission", default="_E")
    suffix_alpha: StringProperty(name="Alpha", default="_A")
    suffix_height: StringProperty(name="Height", default="_H")
    suffix_packed: StringProperty(name="Packed", default="_ORM")
    suffix_subsurface: StringProperty(name="Subsurface", default="_SSS")
    suffix_coat: StringProperty(name="Clear Coat", default="_CC")
    suffix_transmission: StringProperty(name="Transmission", default="_TR")
    texture_pattern: _pattern()


class ASSETLINTER_Item(PropertyGroup):
    kind: EnumProperty(items=KIND_ITEMS)
    obj: PointerProperty(type=bpy.types.Object)
    mat: PointerProperty(type=bpy.types.Material)
    image: PointerProperty(type=bpy.types.Image)
    node_name: StringProperty(description="Image node (or group node) inside mat's node tree")
    role: EnumProperty(name="Usage", items=ROLE_ITEMS, default='NONE',
                       description="What the texture is used for; decides the required suffix")
    used_in: StringProperty()
    # Materials: the material it is so alike that it could be used instead ("" when none).
    similar: StringProperty()
    # Objects: how many scanned objects share this object's data (Alt+D duplicates), and the shared data's key.
    instances: IntProperty(default=1)
    instance_key: StringProperty()
    # Placement: the plane the object stands on ("" when none); plane rows count the objects on them.
    is_plane: BoolProperty()
    is_wall: BoolProperty()
    members: IntProperty()

    @property
    def target(self):
        if self.kind in OBJECT_KINDS:
            return self.obj
        if self.kind in {'MATERIAL', 'FLATTEN'}:
            return self.mat
        return self.image


def _on_active_index(self, context):
    if self.hide_done:  # first: the row picked may be a hidden model
        from . import hide_done
        hide_done.apply(context, self)
    if self.isolate:
        isolate.apply(context, self)
    if navigation.suppress_focus or not self.auto_focus:
        return
    if 0 <= self.active_index < len(self.items):
        navigation.focus_item(context, self.items[self.active_index], self)


def _on_stage(self, context):
    """Keep the active row inside the step being shown, without jumping the viewport."""
    kinds = STAGE_KINDS[self.stage]
    if 0 <= self.active_index < len(self.items) and self.items[self.active_index].kind in kinds:
        return
    first = next((i for i, item in enumerate(self.items) if item.kind in kinds), None)
    if first is not None:
        navigation.suppress_focus = True
        try:
            self.active_index = first
        finally:
            navigation.suppress_focus = False


def _on_isolate(self, context):
    isolate.refresh(context, self)


def _on_hide_done(self, context):
    from . import hide_done
    hide_done.refresh(context, self)


def _on_ghost_alpha(self, context):
    isolate.set_alpha(self.ghost_alpha)


class ASSETLINTER_State(PropertyGroup):
    items: CollectionProperty(type=ASSETLINTER_Item)
    active_index: IntProperty(update=_on_active_index)
    scope: EnumProperty(name="Scope", items=SCOPE_ITEMS, default='SCENE')
    stage: EnumProperty(name="Step", items=STAGE_ITEMS, default='OBJECTS', update=_on_stage)
    issues_only: BoolProperty(name="Issues Only", default=False)
    auto_focus: BoolProperty(name="Focus on Select", default=True,
                             description="Frame the item in the 3D View / Shader Editor when it is selected in the sheet")
    open_shader_editor: BoolProperty(name="Open Shader Editor", default=True,
                                     description="Split the 3D View to show a Shader Editor when none is open")
    isolate: BoolProperty(name="Isolate", default=False, update=_on_isolate,
                          description="Show the active item as usual and everything else as a translucent ghost "
                                      "(Material Preview). Undone before saving and when turned off")
    hide_done: BoolProperty(name="Hide Done", default=False, update=_on_hide_done,
                            description="Hide the models that passed every step, with their materials and textures. "
                                        "The selected item stays visible. Undone before saving and when turned off")
    ghost_alpha: FloatProperty(name="Ghost", default=0.15, min=0.0, max=1.0, subtype='FACTOR',
                               update=_on_ghost_alpha,
                               description="Opacity of the other objects while isolating")


def _on_language(self, context):
    """Redraw Blender's panels and rebuild an open sheet window in the new language."""
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()
    from . import qt_sheet
    qt_sheet.rebuild()


class ASSETLINTER_Preferences(AddonPreferences):
    bl_idname = __package__

    language: EnumProperty(
        name="Language", items=i18n.LANGUAGE_ITEMS, default='EN', update=_on_language,
        description="Language of the interface. Names and their rules are always English",
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "language", expand=True)
        layout.label(text=i18n.tr("Names and their rules (prefixes, codes) are always English."), icon='INFO')


classes = (
    ASSETLINTER_Preferences,
    ASSETLINTER_Conventions,
    ASSETLINTER_Item,
    ASSETLINTER_State,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.asset_linter_conv = PointerProperty(type=ASSETLINTER_Conventions)
    bpy.types.Scene.asset_linter = PointerProperty(type=ASSETLINTER_State)


def unregister():
    del bpy.types.Scene.asset_linter
    del bpy.types.Scene.asset_linter_conv
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
