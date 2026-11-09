"""Loads the linter from this repo without installing it, then scans the open file.

Run with:  Blender examples/apartment_1203.blend --python examples/open_with_linter.py
"""

import os
import sys

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
# PySide6 + blender-qt for the Qt sheet prototype, installed with:
#   <Blender python> -m pip install --target .qtlibs --no-deps PySide6-Essentials shiboken6 blender-qt
if os.path.isdir(os.path.join(REPO, ".qtlibs")):
    sys.path.insert(0, os.path.join(REPO, ".qtlibs"))

import asset_linter  # noqa: E402

asset_linter.register()


def scan_and_show():
    window = bpy.context.window_manager.windows[0]
    area = next((a for a in window.screen.areas if a.type == 'VIEW_3D'), None)
    if area is None:
        return None
    area.spaces.active.show_region_ui = True
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(window=window, area=area, region=region):
        bpy.ops.asset_linter.scan()
        bpy.ops.view3d.view_all()
    return None


bpy.app.timers.register(scan_and_show, first_interval=0.5)
