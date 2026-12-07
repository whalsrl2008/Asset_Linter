"""Show one checked asset in the 3D View: colour it by material, or mark the faces a check found."""

import os

import bpy
import numpy as np

from . import scene_io

ATTRIBUTE = "AV_highlight"
MATERIAL_COLOURS = [(0.85, 0.85, 0.85), (0.95, 0.55, 0.15), (0.30, 0.60, 0.95), (0.40, 0.80, 0.40),
                    (0.85, 0.35, 0.75), (0.95, 0.85, 0.25)]
BASE = (0.55, 0.55, 0.55)
MARK = (0.95, 0.15, 0.15)

_shown = {"imported": None, "folder": None}


def shown_folder():
    obj = _object()
    return _shown["folder"] if obj is not None else None


def _object():
    imported = _shown["imported"]
    if imported is None:
        return None
    try:
        imported.obj.name
    except ReferenceError:
        _shown["imported"] = None
        return None
    return imported.obj


def clear():
    if _shown["imported"] is not None:
        _shown["imported"].remove()
    _shown["imported"] = None
    _shown["folder"] = None


def show(folder, override):
    """Load the folder's model.glb into the Asset Validator collection, replacing the one shown before."""
    if shown_folder() == folder:
        return _object()
    clear()
    imported = scene_io.import_glb(os.path.join(folder, "model.glb"), scene_io.PREVIEW_COLLECTION, override)
    _shown["imported"] = imported
    _shown["folder"] = folder
    frame(override)
    return imported.obj


def frame(override):
    obj = _object()
    if obj is None or "area" not in override:
        return
    with bpy.context.temp_override(**override):
        for o in bpy.context.view_layer.objects:
            o.select_set(o == obj)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.view3d.view_selected()


def _paint(face_colours, override):
    """face_colours: (n_polygons, 3). Written as a corner colour attribute and shown in Solid mode."""
    obj = _object()
    me = obj.data
    attr = me.color_attributes.get(ATTRIBUTE) or me.color_attributes.new(ATTRIBUTE, 'FLOAT_COLOR', 'CORNER')
    totals = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("loop_total", totals)
    per_loop = np.repeat(face_colours, totals, axis=0)
    rgba = np.concatenate([per_loop, np.ones((len(per_loop), 1))], 1).astype(np.float32)
    attr.data.foreach_set("color", rgba.ravel())
    me.color_attributes.active_color = attr
    me.update()
    _set_shading(override, 'VERTEX')


def _set_shading(override, color_type):
    screen = override.get("screen")
    if screen is None:
        return
    for area in screen.areas:
        if area.type != 'VIEW_3D':
            continue
        shading = area.spaces.active.shading
        if shading.type not in {'SOLID'}:
            shading.type = 'SOLID'
        shading.color_type = color_type
        area.tag_redraw()


def by_material(override):
    obj = _object()
    if obj is None:
        return []
    me = obj.data
    mi = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", mi)
    palette = np.array(MATERIAL_COLOURS)
    _paint(palette[mi % len(palette)], override)
    legend = []
    for k, mat in enumerate(me.materials):
        legend.append((mat.name if mat else f"slot {k}", MATERIAL_COLOURS[k % len(MATERIAL_COLOURS)],
                       int((mi == k).sum())))
    return legend


def faces(polys, override):
    obj = _object()
    if obj is None:
        return 0
    colours = np.tile(np.array(BASE), (len(obj.data.polygons), 1))
    polys = np.asarray(polys if polys is not None else [], np.int64)
    polys = polys[polys < len(colours)]
    colours[polys] = MARK
    _paint(colours, override)
    return len(polys)


def textures(override):
    _set_shading(override, 'TEXTURE')
