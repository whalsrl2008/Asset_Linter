"""Hide Done: leave the models that passed every step out of the view, to see what is still to do.

A model is done when all of its own rows pass and so do its materials and their textures. The row being worked
on stays visible. Each hidden object records it in a custom property, so objects a person hid stay hidden when
this is turned off. Saving, scanning and exporting see every object as it was; files are never saved hidden.
"""

import contextlib

import bpy
from bpy.app.handlers import persistent

from . import conventions as cv
from . import isolate, rules, scanner
from .properties import OBJECT_KINDS

# Leading underscore: Blender hides the property from the Custom Properties panel.
_KEY = "_asset_linter_done"


def finished(state, s):
    """The scanned objects with geometry whose rows, materials and textures all pass."""
    objects = {}
    unfinished = set()
    for item in state.items:
        target = item.target
        if target is None:
            continue
        if item.kind in OBJECT_KINDS and target.type in isolate.SLOT_TYPES:
            objects[target.as_pointer()] = target
        if rules.evaluate(item, s, False).status != cv.OK:
            unfinished.add(target.as_pointer())

    material_open = {}

    def is_open(material):
        key = material.as_pointer()
        if key not in material_open:
            material_open[key] = key in unfinished or any(image.as_pointer() in unfinished
                                                           for _top, _node, image in scanner.iter_textures(material))
        return material_open[key]

    return [obj for key, obj in objects.items()
            if key not in unfinished
            and not any(material is not None and is_open(material) for material in isolate.real_materials(obj))]


def _layer_of(record):
    scene = bpy.data.scenes.get(record.get("scene", ""))
    return scene.view_layers.get(record.get("layer", "")) if scene is not None else None


def _show(obj):
    record = obj[_KEY]
    layer = _layer_of(record)
    if layer is not None and obj.name in layer.objects:
        obj.hide_set(False, view_layer=layer)
        if record.get("selected"):
            obj.select_set(True, view_layer=layer)
    del obj[_KEY]


def apply(context, state):
    """Hide what is done and bring back what no longer is. Returns the number of objects hidden by this."""
    if context.mode != 'OBJECT':
        return sum(_KEY in obj for obj in bpy.data.objects)  # objects cannot be hidden safely while editing
    view_layer = context.view_layer or bpy.context.view_layer
    scene = context.scene
    working, _material = isolate.focus_of(state, view_layer)
    wanted = {obj.name for obj in finished(state, context.scene.asset_linter_conv)
              if obj.name not in working and obj.name in view_layer.objects}
    for obj in bpy.data.objects:
        if _KEY in obj and obj.name not in wanted:
            layer = _layer_of(obj[_KEY])
            if layer is None or layer == view_layer:
                _show(obj)
    for name in wanted:
        obj = bpy.data.objects[name]
        if _KEY in obj or obj.hide_get(view_layer=view_layer):
            continue  # already hidden, by this or by a person
        obj[_KEY] = {"scene": scene.name, "layer": view_layer.name, "selected": obj.select_get(view_layer=view_layer)}
        obj.hide_set(True, view_layer=view_layer)
    return sum(_KEY in obj for obj in bpy.data.objects)


def restore():
    for obj in bpy.data.objects:
        if _KEY in obj:
            _show(obj)


def is_active():
    return any(_KEY in obj for obj in bpy.data.objects)


def refresh(context, state):
    if state.hide_done:
        apply(context, state)
    elif is_active():
        restore()


@contextlib.contextmanager
def suspended(context):
    """Every object as it was while scanning or exporting, then hide what is done again."""
    restore()
    try:
        yield
    finally:
        state = context.scene.asset_linter
        if state.hide_done:
            apply(context, state)


# MARK: handlers

@persistent
def _on_save_pre(*_args):
    if is_active():
        restore()


@persistent
def _on_save_post(*_args):
    context = bpy.context
    if context.scene is not None and context.scene.asset_linter.hide_done:
        apply(context, context.scene.asset_linter)


@persistent
def _on_load_post(*_args):
    if is_active():
        restore()
    for scene in bpy.data.scenes:
        if scene.asset_linter.hide_done:
            scene.asset_linter["hide_done"] = False  # raw write: no update callback


_HANDLERS = (("save_pre", _on_save_pre), ("save_post", _on_save_post), ("load_post", _on_load_post))


def register():
    for name, handler in _HANDLERS:
        getattr(bpy.app.handlers, name).append(handler)


def unregister():
    for name, handler in _HANDLERS:
        handlers = getattr(bpy.app.handlers, name)
        if handler in handlers:
            handlers.remove(handler)
    try:
        restore()
    except AttributeError:
        pass  # bpy.data is restricted while Blender quits
