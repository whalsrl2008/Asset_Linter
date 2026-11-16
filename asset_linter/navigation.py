"""Showing a sheet item to the user: View Selected in the 3D View, shader nodes in the Shader Editor."""

import bpy

# Set while the linter itself changes active_index, so the update callback does not focus twice.
suppress_focus = False

# Pointers of windows opened to show the sheet; their panels poll on this.
sheet_windows = set()


def _window_region(area):
    return next((r for r in area.regions if r.type == 'WINDOW'), None)


def _has_view3d(window):
    return any(a.type == 'VIEW_3D' for a in window.screen.areas)


def main_window(context):
    """The window to show items in: the current one, unless it is a sheet window without a 3D View."""
    window = context.window
    if window is not None and _has_view3d(window):
        return window
    return next((w for w in context.window_manager.windows if _has_view3d(w)), window)


def open_sheet_window(context):
    """Duplicate an area into a new window and turn it into a Properties editor showing the sheet."""
    window = main_window(context)
    if window is None:
        return None
    area = max(window.screen.areas, key=lambda a: a.width * a.height)
    before = {w.as_pointer() for w in context.window_manager.windows}
    with context.temp_override(window=window, screen=window.screen, area=area, region=_window_region(area)):
        bpy.ops.screen.area_dupli('INVOKE_DEFAULT')
    new_window = next((w for w in context.window_manager.windows if w.as_pointer() not in before), None)
    if new_window is None:
        return None
    sheet_area = new_window.screen.areas[0]
    sheet_area.ui_type = 'PROPERTIES'
    sheet_windows.add(new_window.as_pointer())
    _show_scene_tab_later(sheet_area)
    return new_window


def _show_scene_tab_later(area):
    """The Properties tabs only exist after the first redraw, so pick the Scene tab from a timer."""
    attempts = [0]

    def show():
        try:
            area.spaces.active.context = 'SCENE'
        except TypeError:
            attempts[0] += 1
            return 0.05 if attempts[0] < 20 else None
        except ReferenceError:
            pass
        return None

    bpy.app.timers.register(show, first_interval=0.05)


def focus_item(context, item, state):
    """Select and frame the item. Returns a message for the user, or ""."""
    target = item.target
    if target is None:
        return "Data-block no longer exists, scan again"
    if item.kind in {'OBJECT', 'PLACE', 'FRONT', 'ORIGIN', 'SCALE', 'NORMALS'}:
        return focus_object(context, target)

    material = item.mat
    obj, slot_index = _find_user(context, material)
    message = ""
    if obj is not None:
        message = focus_object(context, obj)
        obj.active_material_index = slot_index
    node_name = item.node_name if item.kind == 'TEXTURE' else ""
    if item.kind == 'FLATTEN':
        from . import flatten
        node_name = next((issue.node_name for issue in flatten.check(material) if issue.node_name), "")
    show_in_shader_editor(context, material, pin=obj is None, node_name=node_name,
                          open_new=state.open_shader_editor)
    return message


def _find_user(context, material):
    """Object in the view layer using the material, preferring the active and visible ones."""
    candidates = []
    active = context.view_layer.objects.active
    if active is not None:
        candidates.append(active)
    candidates.extend(context.view_layer.objects)
    fallback = (None, 0)
    for obj in candidates:
        for index, slot in enumerate(obj.material_slots):
            if slot.material == material:
                if obj.visible_get():
                    return obj, index
                if fallback[0] is None:
                    fallback = (obj, index)
    return fallback


def focus_object(context, obj):
    view_layer = context.view_layer
    if view_layer.objects.get(obj.name) != obj:
        return f"'{obj.name}' is not in the current view layer"
    if context.mode != 'OBJECT' and view_layer.objects.active is not None:
        bpy.ops.object.mode_set(mode='OBJECT')
    for other in context.selected_objects:
        other.select_set(False)
    obj.select_set(True)
    view_layer.objects.active = obj
    view_selected_3d(context)
    return "" if obj.visible_get() else f"'{obj.name}' is hidden"


def view_selected_3d(context):
    window = main_window(context)
    if window is None:
        return
    for area in window.screen.areas:
        if area.type != 'VIEW_3D':
            continue
        region = _window_region(area)
        if region is None:
            continue
        with context.temp_override(window=window, area=area, region=region):
            bpy.ops.view3d.view_selected()


def _shader_editor(context, window, open_new):
    screen = window.screen
    node_editors = [a for a in screen.areas if a.type == 'NODE_EDITOR']
    for area in node_editors:
        if area.ui_type == 'ShaderNodeTree':
            return area
    if node_editors:
        node_editors[0].ui_type = 'ShaderNodeTree'
        return node_editors[0]
    if not open_new:
        return None

    views = [a for a in screen.areas if a.type == 'VIEW_3D']
    if not views:
        return None
    host = max(views, key=lambda a: a.width * a.height)
    before = {a.as_pointer() for a in screen.areas}
    with context.temp_override(window=window, screen=screen, area=host, region=_window_region(host)):
        bpy.ops.screen.area_split(direction='HORIZONTAL', factor=0.45)
    new_area = next((a for a in screen.areas if a.as_pointer() not in before), None)
    if new_area is not None:
        new_area.ui_type = 'ShaderNodeTree'
    return new_area


def show_in_shader_editor(context, material, pin=False, node_name="", open_new=True):
    window = main_window(context)
    if window is None or material.node_tree is None:
        return
    area = _shader_editor(context, window, open_new)
    if area is None:
        return
    space = area.spaces.active
    space.shader_type = 'OBJECT'
    if pin:
        # No object uses this material, so pin its tree directly.
        space.pin = True
        space.node_tree = material.node_tree
    elif space.pin:
        space.pin = False
    _frame_nodes_later(window, area, material, node_name)


def _frame_nodes_later(window, area, material, node_name):
    """The editor only picks up the new tree on redraw, so frame the nodes from a timer."""
    attempts = [0]

    def frame():
        try:
            tree = material.node_tree
            space = area.spaces.active
            if space.type != 'NODE_EDITOR' or tree is None:
                return None
            if space.edit_tree != tree:
                attempts[0] += 1
                return 0.05 if attempts[0] < 20 else None
            node = tree.nodes.get(node_name) if node_name else None
            if node is not None:
                for other in tree.nodes:
                    other.select = False
                node.select = True
                tree.nodes.active = node
            region = _window_region(area)
            with bpy.context.temp_override(window=window, screen=window.screen, area=area, region=region):
                if node is not None:
                    bpy.ops.node.view_selected()
                else:
                    bpy.ops.node.view_all()
        except (ReferenceError, RuntimeError):
            pass
        return None

    bpy.app.timers.register(frame, first_interval=0.05)
