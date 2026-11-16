import csv
import json

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import conventions as cv
from . import bake, front, inventory, isolate, navigation, rules, scanner
from .properties import ROLE_LABELS, SCOPE_ITEMS, STAGE_ITEMS


def _state(context):
    return context.scene.asset_linter, context.scene.asset_linter_conv


def set_active_index(state, index):
    navigation.suppress_focus = True
    try:
        state.active_index = index
    finally:
        navigation.suppress_focus = False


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
        self.report({'INFO'}, f"{n_obj} objects, {n_mat} materials, {n_tex} textures - {issues} with issues")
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
            self.report({'INFO'}, "Nothing left to check")
            return {'CANCELLED'}

        current = state.active_index
        if self.direction == 'NEXT':
            index = next((i for i in candidates if i > current), candidates[0])
        else:
            index = next((i for i in reversed(candidates) if i < current), candidates[-1])
        set_active_index(state, index)
        message = navigation.focus_item(context, state.items[index], state)
        if message:
            self.report({'WARNING'}, message)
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
            self.report({'WARNING'}, message)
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

        fixed = sum(rules.apply_fix(state.items[index], s) for index in indices)
        if state.stage == 'HIERARCHY':
            rescan_keeping_stage(context, state)
            self.report({'INFO'}, f"Grouped {fixed} item(s)")
        elif state.stage == 'FRONT':
            self.report({'INFO'}, f"Turned {fixed} model(s)")
        else:
            self.report({'INFO'}, f"Renamed {fixed} item(s)")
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
        self.report({'INFO'}, f"Front of {obj.name}: {self.face} now faces {s.front_axis}")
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
        self.report({'INFO'}, f"Saved {self.filepath}")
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
            self.report({'ERROR'}, f"Could not read preset: {error}")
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
            self.report({'WARNING'}, "Ignored: " + ", ".join(skipped))
        else:
            self.report({'INFO'}, "Convention loaded")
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
        self.report({'INFO'}, f"Exported {len(state.items)} rows")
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

    def execute(self, context):
        state, s = _state(context)
        failing = [label for key, label, *_ in STAGE_ITEMS if rules.stage_counts(state, s)[key][0]]
        if failing and not self.export_anyway:
            open_first_failing_stage(state, s)
            self.report({'ERROR'}, f"Fix the errors first ({', '.join(failing)}) or check 'Export Anyway'")
            return {'CANCELLED'}
        selected_only = state.scope == 'SELECTED'
        objects = scanner.scope_objects(context, 'SELECTED' if selected_only else 'SCENE')
        try:
            with isolate.suspended(context), bake.BakedExport(context, objects) as baked:
                result = bpy.ops.wm.usd_export(filepath=self.filepath, selected_objects_only=selected_only)
        except RuntimeError as error:
            self.report({'ERROR'}, f"Export failed: {error}")
            return {'CANCELLED'}
        if 'FINISHED' in result:
            note = f" (baked {baked.count} texture(s))" if baked.count else ""
            self.report({'INFO'}, f"Exported {self.filepath}{note}")
        return result


class ASSETLINTER_OT_open_window(Operator):
    bl_idname = "asset_linter.open_window"
    bl_label = "Open Sheet Window"
    bl_description = "Show the sheet in a separate window that can be resized and moved"

    def execute(self, context):
        if navigation.open_sheet_window(context) is None:
            self.report({'WARNING'}, "Could not open a window")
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
        self.report({'INFO'}, f"Exported {count} objects")
        return {'FINISHED'}


classes = (
    ASSETLINTER_OT_scan,
    ASSETLINTER_OT_step,
    ASSETLINTER_OT_focus,
    ASSETLINTER_OT_apply_suggestion,
    ASSETLINTER_OT_set_front,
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
