"""Isolate: show the sheet's active item as usual and everything else as a translucent ghost.

Other objects get their material slots switched to object-linked slots holding one ghost material, so
mesh data and its materials stay untouched. Each changed object keeps what it had in a custom property,
which makes restoring work from the file data alone: after undo, or in a file saved by a crashed session.
Saving restores first and isolates again afterwards, so files are never written with ghosts in them.
"""

import contextlib

import bpy
from bpy.app.handlers import persistent

GHOST_NAME = ".AssetLinter Ghost"
GHOST_COLOR = (0.55, 0.6, 0.65)
# Leading underscore: Blender hides the property from the Custom Properties panel.
_KEY = "_asset_linter_ghost"
SLOT_TYPES = {'MESH', 'CURVE', 'SURFACE', 'META', 'FONT', 'CURVES', 'POINTCLOUD', 'VOLUME'}


def _ghost_material(alpha):
    material = bpy.data.materials.get(GHOST_NAME)
    if material is None:
        material = bpy.data.materials.new(GHOST_NAME)
        if material.node_tree is None:
            material.use_nodes = True
        if hasattr(material, "surface_render_method"):
            material.surface_render_method = 'BLENDED'  # smooth transparency instead of dithering
        if hasattr(material, "use_transparency_overlap"):
            material.use_transparency_overlap = False  # no inner faces showing through
        bsdf = next(n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        bsdf.inputs["Base Color"].default_value = (*GHOST_COLOR, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.8
    set_alpha(alpha)
    return material


def set_alpha(alpha):
    material = bpy.data.materials.get(GHOST_NAME)
    if material is None:
        return
    material.diffuse_color = (*GHOST_COLOR, alpha)
    bsdf = next((n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is not None:
        bsdf.inputs["Alpha"].default_value = alpha


def related(obj, view_layer):
    """The object plus what it stands for: an Empty's hierarchy, an Armature's children and skinned meshes."""
    objects = {obj}
    if obj.type in {'EMPTY', 'ARMATURE'}:
        objects.update(obj.children_recursive)
    if obj.type == 'ARMATURE':
        objects.update(o for o in view_layer.objects
                       if any(m.type == 'ARMATURE' and m.object == obj for m in o.modifiers))
    return objects


def focus_of(state, view_layer):
    """(names of objects shown as usual, material shown on them or None for all of their materials)."""
    if not 0 <= state.active_index < len(state.items):
        return set(), None
    item = state.items[state.active_index]
    if item.kind in {'OBJECT', 'PLACE', 'FRONT', 'ORIGIN', 'SCALE', 'NORMALS'}:
        return ({o.name for o in related(item.obj, view_layer)} if item.obj else set()), None
    material = item.mat
    if material is None:
        return set(), None
    users = {obj.name for obj in view_layer.objects
             if any(slot.material == material for slot in obj.material_slots)}
    return users, material


def real_materials(obj):
    """The object's materials per slot, as they are without the ghost."""
    record = obj.get(_KEY, {})
    materials = []
    for index, slot in enumerate(obj.material_slots):
        entry = record.get(str(index))
        if entry is None:
            materials.append(slot.material)
        elif entry.get("link", 'DATA') == 'OBJECT':
            materials.append(entry.get("material"))
        else:
            materials.append(obj.data.materials[index])
    return materials


def _ghostable(obj):
    if obj.type not in SLOT_TYPES or obj.library is not None or obj.data is None:
        return False
    # An object without slots gets one added to its data, which linked data does not allow.
    return len(obj.material_slots) > 0 or obj.data.library is None


def _ghost(obj, ghost, keep):
    record = {"added": obj.get(_KEY, {}).get("added", 0)}
    if len(obj.material_slots) == 0:
        obj.data.materials.append(None)
        record["added"] = 1
    for index, slot in enumerate(obj.material_slots):
        if keep is not None and slot.material == keep:
            continue
        entry = {"link": slot.link}
        slot.link = 'OBJECT'
        if slot.material is not None:
            entry["material"] = slot.material  # the object-level material, usually empty
        record[str(index)] = entry
        slot.material = ghost
    obj[_KEY] = record


def apply(context, state):
    """Ghost everything but the active item. Returns the number of ghosted objects."""
    restore()
    view_layer = context.view_layer or bpy.context.view_layer
    names, material = focus_of(state, view_layer)
    if not names:
        return 0
    ghost = _ghost_material(state.ghost_alpha)
    count = 0
    for obj in view_layer.objects:
        if not _ghostable(obj):
            continue
        if obj.name in names:
            # A material item: the object's other materials are ghosted too.
            if material is not None and any(slot.material != material for slot in obj.material_slots):
                _ghost(obj, ghost, material)
            continue
        _ghost(obj, ghost, None)
        count += 1
    return count


def _remove_slot(obj):
    # materials.pop() empties the data but leaves the object's own slot count at 1.
    obj.active_material_index = 0
    with bpy.context.temp_override(object=obj, active_object=obj):
        bpy.ops.object.material_slot_remove()


def restore():
    """Put every ghosted slot back and remove the ghost material."""
    for obj in bpy.data.objects:
        record = obj.get(_KEY)
        if record is None:
            continue
        slots = obj.material_slots
        for key, entry in record.items():
            if not key.isdigit() or int(key) >= len(slots):
                continue
            slot = slots[int(key)]
            slot.link = 'OBJECT'
            slot.material = entry.get("material")
            slot.link = entry.get("link", 'DATA')
        if record.get("added") and len(slots) == 1 and slots[0].material is None:
            # Blender cannot remove material slots while any object is in edit mode.
            # Restore all materials now and retry the empty slot on the next restore.
            if bpy.context.mode.startswith('EDIT_'):
                obj[_KEY] = {"added": 1}
                continue
            _remove_slot(obj)
        del obj[_KEY]
    ghost = bpy.data.materials.get(GHOST_NAME)
    if ghost is not None:
        bpy.data.materials.remove(ghost)


def is_active():
    return bpy.data.materials.get(GHOST_NAME) is not None or any(_KEY in obj for obj in bpy.data.objects)


def refresh(context, state):
    if state.isolate:
        apply(context, state)
    elif is_active():
        restore()


@contextlib.contextmanager
def suspended(context):
    """Show the real materials while scanning or exporting, then isolate again."""
    if not is_active():
        yield
        return
    restore()
    try:
        yield
    finally:
        state = context.scene.asset_linter
        if state.isolate:
            apply(context, state)


# MARK: handlers

@persistent
def _on_save_pre(*_args):
    if is_active():
        restore()


@persistent
def _on_save_post(*_args):
    context = bpy.context
    if context.scene is not None and context.scene.asset_linter.isolate:
        apply(context, context.scene.asset_linter)


@persistent
def _on_load_post(*_args):
    # Files open without ghosts, also when a crashed session saved them isolated.
    if is_active():
        restore()
    for scene in bpy.data.scenes:
        if scene.asset_linter.isolate:
            scene.asset_linter["isolate"] = False  # raw write: no update callback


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
