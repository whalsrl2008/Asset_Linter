"""Blender operators: opening the window, and the file browsers the window borrows from Blender."""

import bpy
from bpy.props import StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import preset as presets
from . import qt_app, report


class ASSETVALIDATOR_OT_open(Operator):
    bl_idname = "asset_validator.open"
    bl_label = "Open Asset Validator"
    bl_description = "Open the Asset Validator window"

    @classmethod
    def poll(cls, context):
        return qt_app.available()

    def execute(self, context):
        qt_app.open_window()
        return {'FINISHED'}


class ASSETVALIDATOR_OT_choose_folder(Operator):
    bl_idname = "asset_validator.choose_folder"
    bl_label = "Choose Folder"
    bl_description = "Choose the folder that holds the product folders"

    directory: StringProperty(subtype='DIR_PATH')
    filter_folder: bpy.props.BoolProperty(default=True, options={'HIDDEN'})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        window = qt_app.window()
        if window is not None:
            window.set_folder(self.directory.rstrip("\\/"))
        return {'FINISHED'}


class ASSETVALIDATOR_OT_load_preset(Operator, ImportHelper):
    bl_idname = "asset_validator.load_preset"
    bl_label = "Load Preset"
    bl_description = "Load thresholds and weights from a JSON preset"

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def execute(self, context):
        window = qt_app.window()
        if window is not None:
            window.set_preset(self.filepath)
        return {'FINISHED'}


class ASSETVALIDATOR_OT_save_preset(Operator, ExportHelper):
    bl_idname = "asset_validator.save_preset"
    bl_label = "Save Preset"
    bl_description = "Save the current thresholds and weights as a JSON preset to edit"

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        self.filepath = "asset_validator_preset.json"
        return super().invoke(context, event)

    def execute(self, context):
        window = qt_app.window()
        presets.save(window.preset if window is not None else presets.load(), self.filepath)
        if window is not None:
            window.status.setText(f"프리셋을 저장했습니다: {self.filepath}")
        return {'FINISHED'}


class ASSETVALIDATOR_OT_export_csv(Operator, ExportHelper):
    bl_idname = "asset_validator.export_csv"
    bl_label = "Save Report"
    bl_description = "Save the summary CSV and, next to it, the per-check details CSV"

    filename_ext = ".csv"
    filter_glob: StringProperty(default="*.csv", options={'HIDDEN'})

    def invoke(self, context, event):
        window = qt_app.window()
        root = getattr(window, "_root", None) if window is not None else None
        self.filepath = report.default_name(root or "")
        return super().invoke(context, event)

    def execute(self, context):
        window = qt_app.window()
        if window is not None:
            window.export(self.filepath)
        return {'FINISHED'}


class ASSETVALIDATOR_PT_launcher(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Asset Validator"
    bl_label = "Asset Validator"

    def draw(self, context):
        if qt_app.available():
            self.layout.operator("asset_validator.open", text="Open Asset Validator", icon='CHECKMARK')
        else:
            self.layout.label(text="Qt is not available in this install", icon='ERROR')


classes = (ASSETVALIDATOR_OT_open, ASSETVALIDATOR_OT_choose_folder, ASSETVALIDATOR_OT_load_preset,
           ASSETVALIDATOR_OT_save_preset, ASSETVALIDATOR_OT_export_csv, ASSETVALIDATOR_PT_launcher)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
