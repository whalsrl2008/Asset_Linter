import bpy
from bpy.types import Panel, UIList

from . import conventions as cv
from . import front, i18n, navigation, origin, qt_sheet, rules
from .properties import ROLE_LABELS, SCOPE_ITEMS, STAGE_ITEMS

# Regions wider than this (in pixels) get the extra Info column.
WIDE_REGION = 900


def _is_wide(context):
    return context.region is not None and context.region.width > WIDE_REGION


def _sheet_columns(layout, wide=False):
    """Name | Issue | Suggestion [| Info], shared by the header and every row so the columns line up."""
    if not wide:
        split = layout.split(factor=0.4, align=True)
        name = split.row(align=True)
        rest = split.split(factor=0.55, align=True)
        return name, rest.row(align=True), rest.row(align=True), None
    split = layout.split(factor=0.25, align=True)
    name = split.row(align=True)
    rest = split.split(factor=0.4, align=True)
    issue = rest.row(align=True)
    rest = rest.split(factor=0.45, align=True)
    return name, issue, rest.row(align=True), rest.row(align=True)


class ASSETLINTER_UL_sheet(UIList):
    bl_idname = "ASSETLINTER_UL_sheet"

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout = i18n.Layout(layout)
        target = item.target
        if target is None:
            layout.label(text="(removed - scan again)", icon='GHOST_DISABLED')
            return
        evaluation = rules.evaluate(item, context.scene.asset_linter_conv)
        name, issue, suggestion, info = _sheet_columns(layout, _is_wide(context))
        name.label(text="", icon=rules.kind_icon(item))
        name.prop(target, "name", text="", emboss=False)
        if evaluation.issues:
            extra = len(evaluation.issues) - 1
            text = evaluation.issues[0][1] + (f" (+{extra})" if extra else "")
            issue.label(text=text, icon=rules.STATUS_ICONS[evaluation.status])
        else:
            issue.label(text="OK", icon='CHECKMARK')
        suggestion.active = False
        suggestion.label(text=_suggestion_text(item, evaluation))
        if info is not None:
            info.active = False
            info.label(text=rules.info_text(item))

    def filter_items(self, context, data, propname):
        items = getattr(data, propname)
        visible = set(rules.visible_indices(data, context.scene.asset_linter_conv, self.filter_name))
        flags = [self.bitflag_filter_item if i in visible else 0 for i in range(len(items))]
        return flags, []


def _stage_icon(errors, warnings):
    return 'CANCEL' if errors else 'ERROR' if warnings else 'CHECKMARK'


def _steps(layout, state, s):
    """1 Objects → 2 Materials → 3 Export tabs with their status, plus a button to the next step."""
    counts = rules.stage_counts(state, s)
    row = layout.row(align=True)
    for number, (key, label, *_) in enumerate(STAGE_ITEMS, 1):
        errors, warnings = counts[key]
        row.prop_enum(state, "stage", key, text=f"{number} {label}", icon=_stage_icon(errors, warnings))

    errors, warnings = counts[state.stage]
    keys = [key for key, *_ in STAGE_ITEMS]
    index = keys.index(state.stage)
    row = layout.row(align=True)
    if errors or warnings:
        row.label(text=f"{errors} errors · {warnings} warnings")
    else:
        row.label(text="All clear", icon='CHECKMARK')
    if index + 1 < len(keys) and not errors:
        following = STAGE_ITEMS[index + 1]
        row.prop_enum(state, "stage", following[0], text=f"Next: {following[1]}", icon='FORWARD')


def _suggestion_text(item, evaluation):
    if item.kind == 'PLACE' and not item.is_wall:
        return f"Group under {evaluation.suggestion}"
    return evaluation.suggestion


def _front_buttons(layout, target, s):
    current = front.current_face(target, s)
    layout.label(text="Front side (local):")
    row = layout.row(align=True)
    for face in front.FACES:
        row.operator("asset_linter.set_front", text=face, depress=face == current).face = face
    layout.label(text="Or click its front face in the sheet window's preview", icon='INFO')


def _details(layout, state, s):
    if not 0 <= state.active_index < len(state.items):
        return
    item = state.items[state.active_index]
    target = item.target
    box = layout.box()
    if target is None:
        box.label(text="Data-block was removed, scan again", icon='ERROR')
        return

    evaluation = rules.evaluate(item, s)
    box.prop(target, "name", text="", icon=rules.kind_icon(item))

    col = box.column(align=True)
    if item.kind in {'PLACE', 'FRONT', 'ORIGIN', 'SCALE', 'NORMALS'}:
        col.label(text=rules.info_text(item))
    elif item.kind == 'OBJECT':
        kind = "Skinned Mesh" if rules.is_skinned(target) else target.type.title()
        col.label(text=f"Type: {kind}")
        if item.instances > 1:
            col.label(text=f"Instances: {item.instances} objects share {target.data.name}")
    elif item.kind in {'MATERIAL', 'FLATTEN'}:
        col.label(text=f"Used by: {item.used_in or '-'}")
    else:
        col.prop(item, "role")
        col.label(text=f"Used in: {item.used_in}")

    if item.kind == 'FLATTEN':
        col.label(text="Expected: image textures straight into the Principled BSDF", icon='INFO')
    elif item.kind == 'PLACE':
        col.label(text="Expected: grouped under its floor plane's space", icon='INFO')
    elif item.kind == 'FRONT':
        col.label(text=f"Expected: front faces {s.front_axis}", icon='INFO')
        _front_buttons(box.column(), target, s)
    elif item.kind == 'NORMALS':
        col.label(text="Expected: faces point the way the mesh is seen from", icon='INFO')
    elif item.kind == 'SCALE':
        col.label(text="Expected: scale 1, 1, 1", icon='INFO')
        row = box.row(align=True)
        row.operator("asset_linter.scale_split", icon='DUPLICATE')
        row.operator("asset_linter.scale_reset", icon='LOOP_BACK')
    elif item.kind == 'ORIGIN':
        col.label(text="Expected: by its mount (custom property 'mount')", icon='INFO')
        sub = box.column(align=True)
        if origin.is_manual(target):
            sub.operator("asset_linter.origin_auto", icon='LOOP_BACK')
        elif rules.can_keep(item, s):
            sub.operator("asset_linter.keep_as_is", icon='CHECKMARK')
        sub.label(text="Or click a point on its box in the sheet window's preview", icon='INFO')
    else:
        expected = rules.expected(item, s)
        col.label(text=f"Expected: {expected}", icon='INFO')

    if evaluation.issues:
        col = box.column(align=True)
        for severity, message in evaluation.issues:
            col.label(text=message, icon=rules.STATUS_ICONS[severity])
    elif item.kind == 'FLATTEN':
        box.label(text="Flat: exports as shown", icon='CHECKMARK')
    elif item.kind == 'FRONT':
        box.label(text=f"Front faces {s.front_axis}", icon='CHECKMARK')
    elif item.kind == 'SCALE':
        box.label(text="Scale 1, 1, 1", icon='CHECKMARK')
    elif item.kind == 'NORMALS':
        box.label(text="Every face facing the right way", icon='CHECKMARK')
    elif item.kind == 'ORIGIN':
        box.label(text="Set by hand" if origin.is_manual(target) else "Where its mount puts it", icon='CHECKMARK')
    elif item.kind == 'PLACE':
        text = ("Wall: ifc_class set" if item.is_wall else
                "Grouped" if item.used_in or item.is_plane else "Not on a floor plane")
        box.label(text=text, icon='CHECKMARK')
    else:
        box.label(text="Follows the convention", icon='CHECKMARK')

    if evaluation.suggestion:
        row = box.row(align=True)
        row.label(text=_suggestion_text(item, evaluation), icon='SORT_ASC')
        row.operator("asset_linter.apply_suggestion", text="Apply", icon='CHECKMARK').mode = 'ACTIVE'


class _LinterPanel:
    bl_region_type = 'UI'
    bl_category = "Asset Linter"


class _MainPanel(_LinterPanel):
    bl_label = "Asset Linter"
    sheet_rows = 10
    in_window = False

    def draw(self, context):
        layout = i18n.Layout(self.layout)
        state = context.scene.asset_linter
        s = context.scene.asset_linter_conv

        row = layout.row(align=True)
        for key, label, _description in SCOPE_ITEMS:  # one button each, so the labels can be translated
            row.prop_enum(state, "scope", key, text=label)
        row = layout.row(align=True)
        row.operator("asset_linter.scan", icon='VIEWZOOM')
        if not self.in_window:
            row.operator("asset_linter.open_window", text="", icon='WINDOW')
            if qt_sheet.available():
                row.operator("asset_linter.open_qt_sheet", text="Qt", icon='SPREADSHEET')
        row = layout.row(align=True)
        row.operator("asset_linter.export_objects", text="Objects CSV", icon='SPREADSHEET')
        row.operator("asset_linter.export_csv", text="Sheet CSV", icon='SPREADSHEET')
        if not state.items:
            layout.label(text="Press Scan to build the sheet")
            return

        _steps(layout, state, s)

        row = layout.row(align=True)
        row.prop(state, "issues_only", icon='FILTER')

        header = layout.row()
        name, issue, suggestion, info = _sheet_columns(header, _is_wide(context))
        name.label(text="Name")
        issue.label(text="Issue")
        suggestion.label(text="Suggestion")
        if info is not None:
            info.label(text="Info")
        layout.template_list(ASSETLINTER_UL_sheet.bl_idname, "", state, "items", state, "active_index",
                             rows=self.sheet_rows)

        row = layout.row(align=True)
        row.operator("asset_linter.step", text="", icon='TRIA_LEFT').direction = 'PREV'
        row.operator("asset_linter.focus", icon='ZOOM_SELECTED')
        row.operator("asset_linter.step", text="", icon='TRIA_RIGHT').direction = 'NEXT'
        op = row.operator("asset_linter.step", text="Next Issue", icon='FF')
        op.direction = 'NEXT'
        op.issues_only = True

        row = layout.row(align=True)
        row.prop(state, "auto_focus", toggle=True)
        row.prop(state, "open_shader_editor", toggle=True)
        row = layout.row(align=True)
        row.prop(state, "isolate", toggle=True, icon='GHOST_ENABLED')
        sub = row.row(align=True)
        sub.active = state.isolate
        sub.prop(state, "ghost_alpha", slider=True)

        _details(layout, state, s)
        if state.stage == 'EXPORT':
            layout.operator("asset_linter.export_usdz", icon='EXPORT')
        else:
            text = "Group All Visible" if state.stage == 'HIERARCHY' else "Apply All Visible Suggestions"
            layout.operator("asset_linter.apply_suggestion", text=text, icon='FILE_REFRESH').mode = 'VISIBLE'


class _ConventionPanel(_LinterPanel):
    bl_label = "Naming Convention"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = i18n.Layout(self.layout)
        layout.use_property_split = True
        layout.use_property_decorate = False
        s = context.scene.asset_linter_conv

        row = layout.row(align=True)
        row.operator("asset_linter.preset_load", icon='IMPORT')
        row.operator("asset_linter.preset_save", icon='EXPORT')

        col = layout.column(heading="General")
        col.prop(s, "max_length")
        col.prop(s, "ascii_only")
        col.prop(s, "forbid_numbered")

        box = layout.box()
        box.label(text="Objects", icon='OBJECT_DATA')
        col = box.column()
        col.prop(s, "object_case")
        col.prop(s, "object_categories")
        sub = col.row()
        sub.active = s.object_categories
        sub.prop(s, "number_digits")
        for prop in ("prefix_mesh", "prefix_skinned", "prefix_armature", "prefix_light",
                     "prefix_camera", "prefix_empty", "prefix_curve", "prefix_other"):
            col.prop(s, prop)
        col.prop(s, "object_pattern")

        box = layout.box()
        box.label(text="Hierarchy", icon='OUTLINER')
        col = box.column()
        col.prop(s, "floor_pattern")
        col.prop(s, "wall_pattern")
        col.prop(s, "front_axis")

        box = layout.box()
        box.label(text="Materials", icon='MATERIAL')
        col = box.column()
        col.prop(s, "material_structure")
        col.prop(s, "texture_folders")
        col.prop(s, "custom_types")
        col.prop(s, "custom_material_names")
        col.prop(s, "custom_colors")
        col.prop(s, "material_case")
        col.prop(s, "prefix_material")
        col.prop(s, "material_pattern")

        box = layout.box()
        box.label(text="Textures", icon='IMAGE_DATA')
        col = box.column()
        col.prop(s, "texture_case")
        col.prop(s, "prefix_texture")
        col.prop(s, "texture_require_suffix")
        sub = col.column()
        sub.active = s.texture_require_suffix
        for role in ROLE_LABELS:
            if role != 'NONE':
                sub.prop(s, "suffix_" + role.lower())
        col.prop(s, "texture_pattern")


def _shader_editor_poll(cls, context):
    return getattr(context.space_data, "tree_type", None) == 'ShaderNodeTree'


def _sheet_window_poll(cls, context):
    return context.window is not None and context.window.as_pointer() in navigation.sheet_windows


# The sheet window is a Properties editor; the panels live in its main region on the Scene tab.
_WINDOW_ATTRS = {"bl_region_type": 'WINDOW', "bl_context": "scene"}


def _make_panels(space, suffix, poll=None, extra=None):
    extra = extra or {}
    main_id = f"ASSETLINTER_PT_main_{suffix}"
    attrs = {"bl_space_type": space, "bl_idname": main_id, **extra}
    if poll:
        attrs["poll"] = classmethod(poll)
    if extra:
        attrs.update(sheet_rows=25, in_window=True)
    main = type(main_id, (_MainPanel, Panel), attrs)

    conv_id = f"ASSETLINTER_PT_convention_{suffix}"
    conv = type(conv_id, (_ConventionPanel, Panel),
                {"bl_space_type": space, "bl_idname": conv_id, "bl_parent_id": main_id, **extra})
    return main, conv


classes = (
    ASSETLINTER_UL_sheet,
    *_make_panels('VIEW_3D', "view3d"),
    *_make_panels('NODE_EDITOR', "node", _shader_editor_poll),
    *_make_panels('PROPERTIES', "window", _sheet_window_poll, _WINDOW_ATTRS),
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
