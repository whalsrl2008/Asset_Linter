import contextlib
import csv
import json
import os

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import conventions as cv
from . import bake, front, guid, i18n, inventory, isolate, navigation, normals, origin, rules, scale, scanner, similar, steps, texfile
from .properties import ROLE_LABELS, SCOPE_ITEMS, STAGE_ITEMS


def _state(context):
    return context.scene.asset_linter, context.scene.asset_linter_conv


def _report(operator, level, text):
    """Blender's status line message, in the UI language."""
    operator.report(level, i18n.tr_any(text))


def set_active_index(state, index):
    navigation.suppress_focus = True
    try:
        state.active_index = index
    finally:
        navigation.suppress_focus = False


def active_key(state):
    """The active row's (kind, data-block), which survives rescans that renumber the rows."""
    if not 0 <= state.active_index < len(state.items):
        return None
    item = state.items[state.active_index]
    return (item.kind, item.target.as_pointer()) if item.target is not None else None


def index_of(state, key):
    return next((i for i, item in enumerate(state.items)
                 if item.target is not None and (item.kind, item.target.as_pointer()) == key), None)


def move_on(state, s, key):
    """After the row `key` was worked on: once it has no issues left (or is gone), the next row of the step
    that still has issues becomes active; otherwise the row stays active, wherever a rescan put it."""
    if key is None:
        return
    index = index_of(state, key)
    if index is not None and rules.evaluate(state.items[index], s, False).status != cv.OK:
        if index != state.active_index:
            set_active_index(state, index)
        return
    issues = [i for i in rules.visible_indices(state, s)
              if i != index and rules.evaluate(state.items[i], s, False).status != cv.OK]
    if not issues:
        if index is not None and index != state.active_index:
            set_active_index(state, index)
        return
    start = index if index is not None else state.active_index - 1  # gone: the next one slid into its place
    state.active_index = next((i for i in issues if i > start), issues[0])  # focuses as a click would


class ASSETLINTER_OT_scan(Operator):
    bl_idname = "asset_linter.scan"
    bl_label = "Scan"
    bl_description = "Collect objects, materials and shader textures into the sheet"
    bl_options = {'REGISTER'}

    def execute(self, context):
        state, s = _state(context)
        n_obj, n_mat, n_tex = scanner.scan(context, state)
        open_first_failing_stage(state, s)
        counts = rules.stage_counts(state, s)
        issues = sum(errors + warnings for errors, warnings in counts.values())
        given = guid.auto_assign(state, counts)
        note = f", GUIDs given to {given}" if given else ""
        _report(self, {'INFO'}, f"{n_obj} objects, {n_mat} materials, {n_tex} textures - {issues} with issues{note}")
        return {'FINISHED'}


def open_first_failing_stage(state, s):
    """Go to the first step that still has errors (the last step when everything passes)."""
    counts = rules.stage_counts(state, s)
    state.stage = next((key for key, *_ in STAGE_ITEMS if counts[key][0]), STAGE_ITEMS[-1][0])
    visible = rules.visible_indices(state, s)
    set_active_index(state, visible[0] if visible else 0)


class ASSETLINTER_OT_step(Operator):
    bl_idname = "asset_linter.step"
    bl_label = "Step"
    bl_description = "Go to the previous / next item in the sheet and show it"

    direction: EnumProperty(items=[('NEXT', "Next", ""), ('PREV', "Previous", "")])
    issues_only: BoolProperty(name="Issues Only", default=False,
                              description="Skip items that already follow the convention")

    @classmethod
    def poll(cls, context):
        return len(context.scene.asset_linter.items) > 0

    def execute(self, context):
        state, s = _state(context)
        candidates = rules.visible_indices(state, s)
        if self.issues_only:
            candidates = [i for i in candidates
                          if rules.evaluate(state.items[i], s, False).status != cv.OK]
        if not candidates:
            _report(self, {'INFO'}, "Nothing left to check")
            return {'CANCELLED'}

        current = state.active_index
        if self.direction == 'NEXT':
            index = next((i for i in candidates if i > current), candidates[0])
        else:
            index = next((i for i in reversed(candidates) if i < current), candidates[-1])
        set_active_index(state, index)
        message = navigation.focus_item(context, state.items[index], state)
        if message:
            _report(self, {'WARNING'}, message)
        return {'FINISHED'}


class ASSETLINTER_OT_focus(Operator):
    bl_idname = "asset_linter.focus"
    bl_label = "Show"
    bl_description = "Frame the active item in the 3D View and Shader Editor"

    @classmethod
    def poll(cls, context):
        state = context.scene.asset_linter
        return 0 <= state.active_index < len(state.items)

    def execute(self, context):
        state, _ = _state(context)
        message = navigation.focus_item(context, state.items[state.active_index], state)
        if message:
            _report(self, {'WARNING'}, message)
        return {'FINISHED'}


class ASSETLINTER_OT_apply_suggestion(Operator):
    bl_idname = "asset_linter.apply_suggestion"
    bl_label = "Apply Suggestion"
    bl_description = "Rename to the suggested name (Hierarchy step: group under the suggested space)"
    bl_options = {'REGISTER', 'UNDO'}

    mode: EnumProperty(items=[
        ('ACTIVE', "Active", "Rename the active item"),
        ('VISIBLE', "All Visible", "Rename every item shown in the sheet that has a suggestion"),
    ])

    @classmethod
    def poll(cls, context):
        return len(context.scene.asset_linter.items) > 0

    def invoke(self, context, event):
        if self.mode == 'VISIBLE':
            return context.window_manager.invoke_confirm(self, event)
        return self.execute(context)

    def execute(self, context):
        state, s = _state(context)
        if self.mode == 'ACTIVE':
            indices = [state.active_index] if 0 <= state.active_index < len(state.items) else []
        else:
            indices = rules.visible_indices(state, s)

        key = active_key(state) if self.mode == 'ACTIVE' else None
        fixed = sum(rules.apply_fix(state.items[index], s) for index in indices)
        if steps.rescans(state.stage):
            rescan_keeping_stage(context, state)
        if fixed:
            move_on(state, s, key)
        _report(self, {'INFO'}, f"{steps.stage(state.stage).verb} {fixed} item(s)")
        guid.auto_assign(state, rules.stage_counts(state, s))
        return {'FINISHED'}


class ASSETLINTER_OT_set_front(Operator):
    bl_idname = "asset_linter.set_front"
    bl_label = "Set Front"
    bl_description = ("Make this local side the model's front: the mesh turns toward the convention's front axis "
                      "and the object turns back, so nothing moves on screen (instances follow)")
    bl_options = {'REGISTER', 'UNDO'}

    face: EnumProperty(items=[(key, key, f"The local {key} side is the front") for key in front.FACES])

    @classmethod
    def poll(cls, context):
        state = context.scene.asset_linter
        return 0 <= state.active_index < len(state.items) and state.items[state.active_index].kind == 'FRONT'

    def execute(self, context):
        state, s = _state(context)
        obj = state.items[state.active_index].target
        if obj is None:
            return {'CANCELLED'}
        front.set_front(obj, self.face, s)
        move_on(state, s, ('FRONT', obj.as_pointer()))
        _report(self, {'INFO'}, f"Front of {obj.name}: {self.face} now faces {s.front_axis}")
        return {'FINISHED'}


class ASSETLINTER_OT_origin_auto(Operator):
    bl_idname = "asset_linter.origin_auto"
    bl_label = "Back to Auto"
    bl_description = "Let the mount rule check this origin again (it stays where it is until you fix it)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        state = context.scene.asset_linter
        return 0 <= state.active_index < len(state.items) and state.items[state.active_index].kind == 'ORIGIN'

    def execute(self, context):
        state = context.scene.asset_linter
        obj = state.items[state.active_index].target
        if obj is None:
            return {'CANCELLED'}
        origin.set_auto(obj)
        return {'FINISHED'}


class ASSETLINTER_OT_keep_as_is(Operator):
    bl_idname = "asset_linter.keep_as_is"
    bl_label = "Keep As Is"
    bl_description = ("Already right: accept this row as it is, without changing the model "
                      "(an origin counts as set by hand, normals pass until the mesh changes, "
                      "a front no longer matters)")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        state, s = context.scene.asset_linter, context.scene.asset_linter_conv
        return 0 <= state.active_index < len(state.items) and rules.can_keep(state.items[state.active_index], s)

    def execute(self, context):
        state, s = _state(context)
        item = state.items[state.active_index]
        key, rescan = active_key(state), steps.of(item.kind).rescan_after_fix
        if not rules.keep_as_is(item, s):
            return {'CANCELLED'}
        if rescan:
            rescan_keeping_stage(context, state)  # item is stale from here on
        move_on(state, s, key)
        guid.auto_assign(state, rules.stage_counts(state, s))
        _report(self, {'INFO'}, "Kept as is")
        return {'FINISHED'}


class ASSETLINTER_OT_use_material(Operator):
    bl_idname = "asset_linter.use_material"
    bl_label = "Use Instead"
    bl_description = ("Put this alike material on every object using the selected one, instead of keeping a "
                      "near copy (the copy is removed once nothing uses it)")
    bl_options = {'REGISTER', 'UNDO'}

    target: StringProperty(options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        state = context.scene.asset_linter
        return 0 <= state.active_index < len(state.items) and state.items[state.active_index].kind == 'MATERIAL'

    def execute(self, context):
        return _use_material(self, context, self.target)


def _use_material(operator, context, name):
    """Put the material `name` on every object using the active row's material, which then goes away."""
    state = context.scene.asset_linter
    material, target = state.items[state.active_index].target, bpy.data.materials.get(name)
    if material is None or target is None or material == target:
        return {'CANCELLED'}
    old, key = material.name, active_key(state)
    changed = similar.reuse(material, target)
    rescan_keeping_stage(context, state)
    move_on(state, context.scene.asset_linter_conv, key)  # the replaced material's row is gone
    _report(operator, {'INFO'}, f"{changed} object(s) use {target.name} instead of {old}")
    return {'FINISHED'}


_existing_items = []  # Blender needs the enum's strings kept alive while the search popup is open


def _existing_materials(self, context):
    state = context.scene.asset_linter
    _existing_items.clear()
    if 0 <= state.active_index < len(state.items) and state.items[state.active_index].kind == 'MATERIAL':
        material = state.items[state.active_index].target
        for other in similar.following(material, context.scene.asset_linter_conv):
            _existing_items.append((other.name, other.name, f"{len(similar.users(other))} objects", 'MATERIAL',
                                    len(_existing_items)))
    return _existing_items or [("", "No material follows the convention", "")]


class ASSETLINTER_OT_pick_material(Operator):
    bl_idname = "asset_linter.pick_material"
    bl_label = "Use an Existing Material"
    bl_description = ("Pick one of the file's materials whose name follows the convention and put it on every "
                      "object using the selected one (the selected one is removed once nothing uses it)")
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = "target"

    target: EnumProperty(name="Material", items=_existing_materials)

    @classmethod
    def poll(cls, context):
        state = context.scene.asset_linter
        return 0 <= state.active_index < len(state.items) and state.items[state.active_index].kind == 'MATERIAL'

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        return _use_material(self, context, self.target) if self.target else {'CANCELLED'}


class ASSETLINTER_OT_match_texture_file(Operator):
    bl_idname = "asset_linter.match_texture_file"
    bl_label = "Copy File as Named"
    bl_description = ("Copy the texture's file next to it under the image's name and use the copy; the original "
                      "stays for other .blend files (delete it yourself when nothing uses it)")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        state = context.scene.asset_linter
        if not 0 <= state.active_index < len(state.items):
            return False
        item = state.items[state.active_index]
        return item.kind == 'TEXTURE' and item.target is not None and texfile.mismatch(item.target) is not None

    def execute(self, context):
        state, s = _state(context)
        key = active_key(state)
        path = texfile.match(state.items[state.active_index].target)
        if path is None:
            return {'CANCELLED'}
        move_on(state, s, key)
        _report(self, {'INFO'}, f"Texture file copied as {os.path.basename(path)}")
        return {'FINISHED'}


class ASSETLINTER_OT_normals_check_again(Operator):
    bl_idname = "asset_linter.normals_check_again"
    bl_label = "Check Again"
    bl_description = "Forget Keep As Is and check the faces again"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        state = context.scene.asset_linter
        return 0 <= state.active_index < len(state.items) and state.items[state.active_index].kind == 'NORMALS'

    def execute(self, context):
        state = context.scene.asset_linter
        obj = state.items[state.active_index].target
        if obj is None:
            return {'CANCELLED'}
        normals.check_again(obj)
        rescan_keeping_stage(context, state)
        return {'FINISHED'}


class ASSETLINTER_OT_scale_split(Operator):
    bl_idname = "asset_linter.scale_split"
    bl_label = "Make Single User & Apply"
    bl_description = ("Give each scale its own copy of the data (instances at the same scale keep sharing one), "
                      "then apply the scale; nothing moves on screen")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        state = context.scene.asset_linter
        if not 0 <= state.active_index < len(state.items):
            return False
        item = state.items[state.active_index]
        return item.kind == 'SCALE' and item.target is not None and scale.can_split(item.target)

    def execute(self, context):
        state, s = _state(context)
        key = active_key(state)
        scale.split_apply(state.items[state.active_index].target)
        rescan_keeping_stage(context, state)
        move_on(state, s, key)
        return {'FINISHED'}


class ASSETLINTER_OT_scale_reset(Operator):
    bl_idname = "asset_linter.scale_reset"
    bl_label = "Reset to 1, 1, 1"
    bl_description = "Set the scale to 1, 1, 1 without applying it: the object shrinks or grows on screen"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        state = context.scene.asset_linter
        if not 0 <= state.active_index < len(state.items):
            return False
        item = state.items[state.active_index]
        return item.kind == 'SCALE' and item.target is not None and not scale.is_unit(scale.scale_of(item.target))

    def execute(self, context):
        state, s = _state(context)
        key = active_key(state)
        scale.reset(state.items[state.active_index].target)
        rescan_keeping_stage(context, state)
        move_on(state, s, key)
        return {'FINISHED'}


def rescan_keeping_stage(context, state):
    """Scan again (new space empties become rows of their own) without leaving the current step."""
    stage = state.stage
    scanner.scan(context, state)
    state.stage = stage


def _settings_dict(s):
    # "name" is the built-in PropertyGroup name, not a convention setting.
    return {p.identifier: getattr(s, p.identifier) for p in s.bl_rna.properties
            if p.identifier not in {"rna_type", "name"}}


class ASSETLINTER_OT_preset_save(Operator, ExportHelper):
    bl_idname = "asset_linter.preset_save"
    bl_label = "Save Convention"
    bl_description = "Save the naming convention to a JSON file to share with the team"

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def execute(self, context):
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(_settings_dict(context.scene.asset_linter_conv), f, indent=2, ensure_ascii=False)
        _report(self, {'INFO'}, f"Saved {self.filepath}")
        return {'FINISHED'}


class ASSETLINTER_OT_preset_load(Operator, ImportHelper):
    bl_idname = "asset_linter.preset_load"
    bl_label = "Load Convention"
    bl_description = "Load a naming convention from a JSON file"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def execute(self, context):
        s = context.scene.asset_linter_conv
        try:
            with open(self.filepath, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as error:
            _report(self, {'ERROR'}, f"Could not read preset: {error}")
            return {'CANCELLED'}

        known = set(_settings_dict(s))
        skipped = []
        for key, value in data.items():
            if key not in known:
                skipped.append(key)
                continue
            try:
                setattr(s, key, value)
            except (TypeError, ValueError):
                skipped.append(key)
        if skipped:
            _report(self, {'WARNING'}, "Ignored: " + ", ".join(skipped))
        else:
            _report(self, {'INFO'}, "Convention loaded")
        return {'FINISHED'}


class ASSETLINTER_OT_export_csv(Operator, ExportHelper):
    bl_idname = "asset_linter.export_csv"
    bl_label = "Export Sheet (CSV)"
    bl_description = "Write the sheet with issues and suggestions to a CSV file"

    filename_ext = ".csv"
    filter_glob: StringProperty(default="*.csv", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return len(context.scene.asset_linter.items) > 0

    def execute(self, context):
        state, s = _state(context)
        with open(self.filepath, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["Type", "Name", "Status", "Issues", "Suggestion", "Usage", "Used In"])
            for item in state.items:
                evaluation = rules.evaluate(item, s)
                target = item.target
                writer.writerow([
                    item.kind.title(),
                    target.name if target else "",
                    evaluation.status,
                    "; ".join(message for _, message in evaluation.issues),
                    evaluation.suggestion,
                    ROLE_LABELS[item.role] if item.kind == 'TEXTURE' else "",
                    item.used_in,
                ])
        _report(self, {'INFO'}, f"Exported {len(state.items)} rows")
        return {'FINISHED'}


class ASSETLINTER_OT_export_usdz(Operator, ExportHelper):
    bl_idname = "asset_linter.export_usdz"
    bl_label = "Export USDZ"
    bl_description = ("Scan again, then export to USDZ. Color adjustments that can be baked are baked into "
                      "textures inside the USDZ only. Refuses while object or material names have errors, "
                      "unless 'Export Anyway' is checked")

    filename_ext = ".usdz"
    filter_glob: StringProperty(default="*.usdz", options={'HIDDEN'})
    export_anyway: BoolProperty(name="Export Anyway", default=False,
                                description="Export even though some checks still have errors")
    selected_only: BoolProperty(name="Selected Objects", default=False,
                                description="Export only the selected objects")
    visible_only: BoolProperty(name="Visible Objects", default=False,
                               description="Export only the objects visible in the viewport")
    ifc_properties: BoolProperty(name="IFC Properties", default=True,
                                 description="Write the ifc_* custom properties (ifc_class, ifc_type, ifc_guid) "
                                             "into the USDZ as user properties")

    def invoke(self, context, event):
        state, s = _state(context)
        scanner.scan(context, state)
        open_first_failing_stage(state, s)
        return super().invoke(context, event)

    def draw(self, context):
        state, s = _state(context)
        counts = rules.stage_counts(state, s)
        col = self.layout.column(align=True)
        for key, label, _, icon, _ in STAGE_ITEMS:
            errors, warnings = counts[key]
            status = 'CANCEL' if errors else 'ERROR' if warnings else 'CHECKMARK'
            col.label(text=f"{label}: {errors} errors, {warnings} warnings", icon=status)
        self.layout.prop(self, "export_anyway")
        # Nothing checked exports every object in the scene.
        col = self.layout.column(heading="Limit to", align=True)
        col.prop(self, "selected_only")
        col.prop(self, "visible_only")
        col = self.layout.column(heading="Include", align=True)
        col.prop(self, "ifc_properties")

    def execute(self, context):
        state, s = _state(context)
        failing = [label for key, label, *_ in STAGE_ITEMS if rules.stage_counts(state, s)[key][0]]
        if failing and not self.export_anyway:
            open_first_failing_stage(state, s)
            _report(self, {'ERROR'}, f"Fix the errors first ({', '.join(failing)}) or check 'Export Anyway'")
            return {'CANCELLED'}
        if not failing:
            guid.auto_assign(state, rules.stage_counts(state, s))
        objects = self.limited(context)
        if not objects:
            _report(self, {'ERROR'}, "Nothing to export: no object matches the limits")
            return {'CANCELLED'}
        limited = self.selected_only or self.visible_only
        # The USD exporter only limits to the selection, so the objects to export are selected for the
        # export and the selection is put back afterwards.
        selection = [obj for obj in context.view_layer.objects if obj.select_get()]
        active = context.view_layer.objects.active
        try:
            if limited:
                self._select(context, objects)
            with isolate.suspended(context), bake.BakedExport(context, objects) as baked,                     _without_properties(objects, ifc=not self.ifc_properties):
                result = bpy.ops.wm.usd_export(filepath=self.filepath, selected_objects_only=limited)
        except RuntimeError as error:
            _report(self, {'ERROR'}, f"Export failed: {error}")
            return {'CANCELLED'}
        finally:
            if limited:
                self._select(context, selection)
                context.view_layer.objects.active = active
        if 'FINISHED' in result:
            note = f" (baked {baked.count} texture(s))" if baked.count else ""
            _report(self, {'INFO'}, f"Exported {len(objects)} object(s) to {self.filepath}{note}")
        return result

    def limited(self, context):
        """The scene's objects within the limits; every object when none is checked."""
        objects = list(context.view_layer.objects)
        if self.selected_only:
            objects = [obj for obj in objects if obj.select_get()]
        if self.visible_only:
            objects = [obj for obj in objects if obj.visible_get()]
        return objects

    @staticmethod
    def _select(context, objects):
        keep = {obj.name for obj in objects}
        for obj in context.view_layer.objects:
            selected = obj.name in keep
            if obj.select_get() != selected:
                obj.select_set(selected)


# The addon's own working marks: on objects, and on the data shared by instances.
_INTERNAL_OBJECT_KEYS = (origin.MOUNT_KEY,)
_INTERNAL_DATA_KEYS = (front.FRONT_KEY, origin.MANUAL_KEY, normals.KEPT_KEY)
IFC_PREFIX = "ifc_"


@contextlib.contextmanager
def _without_properties(objects, ifc):
    """Leave the addon's working marks (and the ifc_* properties when `ifc`) out of the export: they are
    taken off for the export and put back afterwards."""
    removed = []
    seen = set()
    for obj in objects:
        owners = [(obj, lambda key: key in _INTERNAL_OBJECT_KEYS or (ifc and key.startswith(IFC_PREFIX)))]
        data = obj.data
        if data is not None and hasattr(data, "keys") and data.as_pointer() not in seen:
            seen.add(data.as_pointer())
            owners.append((data, lambda key: key in _INTERNAL_DATA_KEYS))
        for owner, drop in owners:
            for key in [key for key in owner.keys() if drop(key)]:
                value = owner[key]
                # Groups and arrays are views into the property: copy them before it goes.
                value = value.to_dict() if hasattr(value, "to_dict") else                     value.to_list() if hasattr(value, "to_list") else value
                removed.append((owner, key, value))
                del owner[key]
    try:
        yield
    finally:
        for owner, key, value in removed:
            owner[key] = value


class ASSETLINTER_OT_open_window(Operator):
    bl_idname = "asset_linter.open_window"
    bl_label = "Open Sheet Window"
    bl_description = "Show the sheet in a separate window that can be resized and moved"

    def execute(self, context):
        if navigation.open_sheet_window(context) is None:
            _report(self, {'WARNING'}, "Could not open a window")
            return {'CANCELLED'}
        return {'FINISHED'}


class ASSETLINTER_OT_open_qt_sheet(Operator):
    bl_idname = "asset_linter.open_qt_sheet"
    bl_label = "Open Qt Sheet"
    bl_description = "Show the sheet in a Qt window with sorting, column resizing and multi-row editing (prototype)"

    @classmethod
    def poll(cls, context):
        from . import qt_sheet
        return qt_sheet.available()

    def execute(self, context):
        from . import qt_sheet
        qt_sheet.open_window()
        return {'FINISHED'}


class ASSETLINTER_OT_export_objects(Operator, ExportHelper):
    bl_idname = "asset_linter.export_objects"
    bl_label = "Export Objects (CSV)"
    bl_description = "Write every object with its class, spatial location in the hierarchy and custom properties"

    filename_ext = ".csv"
    filter_glob: StringProperty(default="*.csv", options={'HIDDEN'})
    scope: EnumProperty(name="Scope", items=SCOPE_ITEMS, default='SCENE')
    include_custom: BoolProperty(name="Custom Properties", default=True,
                                 description="Add a column for every other custom property found on the objects")

    def invoke(self, context, event):
        self.scope = context.scene.asset_linter.scope
        return ExportHelper.invoke(self, context, event)

    def execute(self, context):
        objects = scanner.scope_objects(context, self.scope)
        with isolate.suspended(context):
            count = inventory.write_csv(self.filepath, objects, self.include_custom)
        _report(self, {'INFO'}, f"Exported {count} objects")
        return {'FINISHED'}


classes = (
    ASSETLINTER_OT_scan,
    ASSETLINTER_OT_step,
    ASSETLINTER_OT_focus,
    ASSETLINTER_OT_apply_suggestion,
    ASSETLINTER_OT_set_front,
    ASSETLINTER_OT_origin_auto,
    ASSETLINTER_OT_keep_as_is,
    ASSETLINTER_OT_normals_check_again,
    ASSETLINTER_OT_use_material,
    ASSETLINTER_OT_pick_material,
    ASSETLINTER_OT_match_texture_file,
    ASSETLINTER_OT_scale_split,
    ASSETLINTER_OT_scale_reset,
    ASSETLINTER_OT_preset_save,
    ASSETLINTER_OT_preset_load,
    ASSETLINTER_OT_export_csv,
    ASSETLINTER_OT_export_objects,
    ASSETLINTER_OT_export_usdz,
    ASSETLINTER_OT_open_window,
    ASSETLINTER_OT_open_qt_sheet,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
