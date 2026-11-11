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
from bpy.types import PropertyGroup

from . import conventions, isolate, navigation

KIND_ITEMS = [
    ('OBJECT', "Objects", "Object names", 'OBJECT_DATA', 1),
    ('MATERIAL', "Materials", "Material names", 'MATERIAL', 2),
    ('TEXTURE', "Textures", "Image texture names used in shaders", 'IMAGE_DATA', 3),
    ('FLATTEN', "Flatten", "Material shader setups that USD / USDZ export would lose", 'NODETREE', 4),
]

# The checks run in this order: object names, then material and texture names, then export readiness.
STAGE_ITEMS = [
    ('OBJECTS', "Objects", "Step 1: object names", 'OBJECT_DATA', 0),
    ('MATERIALS', "Materials", "Step 2: material and texture names", 'MATERIAL', 1),
    ('EXPORT', "Export", "Step 3: shaders must be flat (image textures only) before USDZ export", 'EXPORT', 2),
]
STAGE_KINDS = {'OBJECTS': {'OBJECT'}, 'MATERIALS': {'MATERIAL', 'TEXTURE'}, 'EXPORT': {'FLATTEN'}}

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

    @property
    def target(self):
        if self.kind == 'OBJECT':
            return self.obj
        if self.kind in {'MATERIAL', 'FLATTEN'}:
            return self.mat
        return self.image


def _on_active_index(self, context):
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
    ghost_alpha: FloatProperty(name="Ghost", default=0.15, min=0.0, max=1.0, subtype='FACTOR',
                               update=_on_ghost_alpha,
                               description="Opacity of the other objects while isolating")


classes = (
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
