"""Blender's side of the add-on: one button that opens the Qt sheet, where all the work happens.

Blender redraws panels whenever the mouse moves over them, so nothing here reads the sheet or checks a row.
"""

import bpy
from bpy.types import Panel

from . import i18n, qt_sheet


class _LauncherPanel:
    bl_region_type = 'UI'
    bl_category = "Asset Linter"
    bl_label = "Asset Linter"

    def draw(self, context):
        layout = i18n.Layout(self.layout)
        if qt_sheet.available():
            layout.operator("asset_linter.open_qt_sheet", text="Open Asset Linter", icon='SPREADSHEET')
        else:
            layout.label(text="The Qt sheet is not available in this install", icon='ERROR')


class ASSETLINTER_PT_main_view3d(_LauncherPanel, Panel):
    bl_space_type = 'VIEW_3D'
    bl_idname = "ASSETLINTER_PT_main_view3d"


class ASSETLINTER_PT_main_node(_LauncherPanel, Panel):
    bl_space_type = 'NODE_EDITOR'
    bl_idname = "ASSETLINTER_PT_main_node"

    @classmethod
    def poll(cls, context):
        return getattr(context.space_data, "tree_type", None) == 'ShaderNodeTree'


classes = (ASSETLINTER_PT_main_view3d, ASSETLINTER_PT_main_node)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
