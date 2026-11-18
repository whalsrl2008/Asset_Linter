"""3D preview for the Qt sheet: Blender draws the scene off screen and the widget shows the pixels.

Blender's own viewport cannot live inside a Qt window, so the preview borrows the main window's
3D View (for its region and settings), switches its shading only for the duration of the draw,
and orbits its own camera. Clicks in the preview don't select anything; in the Front step they
pick a side of the model's bounding box, in the Origin step one of its snap points (see set_pick).
"""

import math
import time

import bpy
import gpu
import numpy as np
from mathutils import Matrix, Vector
from PySide6 import QtCore, QtGui, QtWidgets

from . import front, i18n, navigation, origin

SHADING_ITEMS = (('MATERIAL', "Material Preview"), ('SOLID', "Solid"))
FOV = math.radians(40)
_PITCH_LIMIT = math.radians(89)
# A press that moves less than this (px) is a click, not an orbit.
_CLICK_SLOP = 4
# Render fewer pixels during navigation; restore full resolution when it stops.
_DRAG_RESOLUTION = 0.25
_ZOOM_SETTLE_SECONDS = 0.2
_BOX_EDGES = ((0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7))
_HOVER = QtGui.QColor(255, 160, 40)
_FRONT = QtGui.QColor(90, 200, 120)
_HINT = QtGui.QColor(110, 170, 255)
# How close (px) the cursor must be to a snap point to pick it.
_POINT_REACH = 12
# Box faces as (axis, side), all six: a snap point is in sight when it lies on one turned to the camera.
_ALL_FACES = tuple((axis, side) for axis in range(3) for side in (-1, 1))

# True while the preview draws, so handlers can ignore the updates the draw itself causes.
drawing = False
# Objects whose show_in_front the last draw toggled; their (flagless) updates arrive after the draw.
_toggled = set()


def is_own_update(depsgraph):
    """True when a depsgraph update only reports the preview's own show_in_front toggling."""
    updates = depsgraph.updates
    return len(updates) > 0 and all(
        isinstance(u.id, bpy.types.Object) and u.id.name in _toggled
        and not (u.is_updated_geometry or u.is_updated_transform or u.is_updated_shading)
        for u in updates)


def temporary_window_open():
    """True while Blender shows a temporary window such as the file browser. An off-screen EEVEE draw
    while that window sets up its GPU context crashed Blender 5.1 (GLStateManager::texture_bind)."""
    for window in bpy.context.window_manager.windows:
        screen = window.screen
        if screen is not None and screen.is_temporary:
            return True
    return False


def _view3d():
    """(space, region) of the main window's largest 3D View, or None."""
    window = navigation.main_window(bpy.context)
    if window is None:
        return None
    areas = [a for a in window.screen.areas if a.type == 'VIEW_3D']
    if not areas:
        return None
    area = max(areas, key=lambda a: a.width * a.height)
    region = next((r for r in area.regions if r.type == 'WINDOW'), None)
    return (area.spaces.active, region) if region is not None else None


def _draw_shading(requested):
    """(shading type, solid color type or None) the off-screen draw uses for the requested shading.

    On the Metal backend (macOS) Blender 5.1's GPUOffScreen.draw_view3d draws EEVEE's Material Preview
    as the world background only, without any object, while the 3D View itself draws it fine; 5.2
    draws it. Solid with texture colors draws there and still shows the image textures and material
    colors.
    """
    if requested == 'MATERIAL' and bpy.app.version < (5, 2, 0) and gpu.platform.backend_type_get() == 'METAL':
        return 'SOLID', 'TEXTURE'
    return requested, None


def _perspective(aspect, near, far):
    f = 1 / math.tan(FOV / 2)
    return Matrix((
        (f / aspect, 0, 0, 0),
        (0, f, 0, 0),
        (0, 0, (far + near) / (near - far), 2 * far * near / (near - far)),
        (0, 0, -1, 0),
    ))


GEOMETRY_TYPES = {'MESH', 'CURVE', 'SURFACE', 'META', 'FONT', 'CURVES', 'POINTCLOUD', 'VOLUME'}
# Objects without a bounding box (Empty, Light, Camera, ...) are framed as a cube of this half size.
_HELPER_SIZE = 0.5

# Overlays drawn for objects that only exist as overlays (Empty, Armature, Light, Camera):
# the objects and the selection outline, without the grid and the other clutter.
HELPER_OVERLAYS = {
    "show_overlays": True, "show_extras": True, "show_bones": True, "show_outline_selected": True,
    "show_floor": False, "show_ortho_grid": False, "show_axis_x": False, "show_axis_y": False,
    "show_axis_z": False, "show_cursor": False, "show_text": False, "show_stats": False,
    "show_object_origins": False, "show_relationship_lines": False,
}


def _corners(obj):
    if obj.type in GEOMETRY_TYPES or obj.type == 'ARMATURE':
        return [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    size = obj.empty_display_size if obj.type == 'EMPTY' else _HELPER_SIZE
    return [obj.matrix_world @ Vector((x, y, z)) for x in (-size, size) for y in (-size, size) for z in (-size, size)]


def bounds(objects):
    """(center, radius) around the objects' world bounding boxes, or None."""
    corners = []
    for obj in objects:
        corners.extend(_corners(obj))
    if not corners:
        return None
    low = Vector(tuple(min(c[i] for c in corners) for i in range(3)))
    high = Vector(tuple(max(c[i] for c in corners) for i in range(3)))
    center = (low + high) / 2
    return center, max((high - low).length / 2, 0.05)


class PreviewWidget(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 160)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setFocusPolicy(QtCore.Qt.ClickFocus)
        self.setToolTip("Drag: orbit · Shift+drag or middle drag: pan · Wheel: zoom · Double-click: frame")
        self.shading = 'MATERIAL'
        self.overlays = False
        self.helpers = False
        self.radius = 0.0  # bounding sphere of the framed objects, around self.target
        self.yaw = math.radians(35)
        self.pitch = math.radians(20)
        self.distance = 6.0
        self.target = Vector()
        self.message = ""
        self._framed = []  # names of the objects the camera was framed on
        self._image = None
        self._bytes = None
        self._offscreen = None
        self._drag_offscreen = None
        self._pending = False
        self._drag = None
        self._interactive = False
        self._zoom_deadline = 0.0
        self._zoom_pending = False
        self._press = None  # where the left button went down, to tell a click from an orbit
        self._mvp = None  # projection @ view of the last draw, to put the box on the image
        # Picking: the model, the conventions, what a click calls with (object name, face or snap point key)
        # and what is picked ('FRONT': a face of the box, 'ORIGIN': a snap point).
        self.pick_object = ""
        self.pick_settings = None
        self.on_pick = None
        self.pick_mode = 'FRONT'
        self._hover = None
        self.setMouseTracking(True)

    # MARK: camera

    def frame(self, objects):
        """Point the camera at the objects; keeps the current viewing angle."""
        self._framed = [obj.name for obj in objects]
        # Empties, armatures, lights and cameras are only drawn as overlays.
        self.helpers = any(obj.type not in GEOMETRY_TYPES for obj in objects)
        box = bounds(objects)
        if box is None:
            self.message = "Nothing to show: no object in the view layer uses this"
            self.radius = 0.0
        else:
            self.message = ""
            self.target, radius = box
            self.radius = radius
            # FOV is vertical; a tall preview sees less sideways, so fit the narrower of the two.
            aspect = max(self.width(), 1) / max(self.height(), 1)
            fov = min(FOV, 2 * math.atan(math.tan(FOV / 2) * aspect))
            self.distance = radius / math.sin(fov / 2) * 1.2
        self.request()

    def reframe(self):
        objects = [bpy.data.objects.get(name) for name in self._framed]
        self.frame([obj for obj in objects if obj is not None])

    def _eye(self):
        direction = Vector((math.cos(self.pitch) * math.sin(self.yaw),
                            -math.cos(self.pitch) * math.cos(self.yaw),
                            math.sin(self.pitch)))
        return self.target + direction * self.distance

    def _view_matrix(self):
        eye = self._eye()
        rotation = (self.target - eye).to_track_quat('-Z', 'Y').to_matrix().to_4x4()
        return (Matrix.Translation(eye) @ rotation).inverted()

    # MARK: drawing

    def request(self):
        """Draw on the next Blender timer tick; many requests in a row cause one draw."""
        if not self._pending:
            self._pending = True
            bpy.app.timers.register(self._draw_later, first_interval=0.0)

    def _draw_later(self):
        if temporary_window_open():
            return 0.5  # stay pending and try again once the window is gone
        self._pending = False
        try:
            if self.isVisible():
                self._draw()
        except RuntimeError:
            pass  # the Qt object was destroyed
        except ReferenceError:
            pass  # Blender data went away mid-draw
        return None

    def _draw(self):
        global drawing
        view = _view3d()
        if view is None:
            self._image = None
            self.message = "Open a 3D View in the Blender window to see the preview"
            self.update()
            return
        space, region = view
        ratio = self.devicePixelRatioF() * (_DRAG_RESOLUTION if self._interactive else 1.0)
        width, height = max(1, int(self.width() * ratio)), max(1, int(self.height() * ratio))
        name = '_drag_offscreen' if self._interactive else '_offscreen'
        offscreen = getattr(self, name)
        if offscreen is None or (offscreen.width, offscreen.height) != (width, height):
            if offscreen is not None:
                offscreen.free()
            offscreen = gpu.types.GPUOffScreen(width, height, format='RGBA8')
            setattr(self, name, offscreen)

        near, far = self.distance * 0.01, self.distance * 100 + 100
        projection = _perspective(width / height, near, far)
        # Settings borrowed from the 3D View for this draw only, put back right after.
        if self.overlays:
            overlay_settings = {"show_overlays": True}
        elif self.helpers:
            overlay_settings = HELPER_OVERLAYS
        else:
            overlay_settings = {"show_overlays": False}
        saved = {key: getattr(space.overlay, key) for key in overlay_settings}
        shading, color_type = space.shading.type, space.shading.color_type
        draw_shading, draw_color_type = _draw_shading(self.shading)
        # Empties, bones, lights and cameras inside or behind meshes are drawn on top of them.
        in_front = [obj for obj in (bpy.data.objects.get(name) for name in self._framed)
                    if obj is not None and obj.type not in GEOMETRY_TYPES and not obj.show_in_front]
        _toggled.clear()
        _toggled.update(obj.name for obj in in_front)
        drawing = True
        try:
            for obj in in_front:
                obj.show_in_front = True
            if in_front:
                bpy.context.evaluated_depsgraph_get()  # the draw reads the evaluated objects
            if shading != draw_shading:
                space.shading.type = draw_shading
            if draw_color_type is not None and color_type != draw_color_type:
                space.shading.color_type = draw_color_type
            for key, value in overlay_settings.items():
                if saved[key] != value:
                    setattr(space.overlay, key, value)
            context = bpy.context
            view_matrix = self._view_matrix()
            offscreen.draw_view3d(context.scene, context.view_layer, space, region,
                                  view_matrix, projection, do_color_management=True)
            self._mvp = projection @ view_matrix
        finally:
            for obj in in_front:
                obj.show_in_front = False
            if space.shading.type != shading:
                space.shading.type = shading
            if space.shading.color_type != color_type:
                space.shading.color_type = color_type
            for key, value in saved.items():
                if getattr(space.overlay, key) != value:
                    setattr(space.overlay, key, value)
            drawing = False

        buffer = offscreen.texture_color.read()
        buffer.dimensions = width * height * 4
        pixels = np.array(buffer, dtype=np.uint8).reshape(height, width, 4)[::-1]  # GPU rows start at the bottom
        pixels = np.ascontiguousarray(pixels)
        pixels[..., 3] = 255
        self._bytes = pixels.tobytes()  # QImage does not copy; keep the bytes alive
        image = QtGui.QImage(self._bytes, width, height, width * 4, QtGui.QImage.Format_RGBA8888)
        image.setDevicePixelRatio(ratio)
        self._image = image
        self.update()

    def free(self):
        for name in ('_offscreen', '_drag_offscreen'):
            offscreen = getattr(self, name)
            if offscreen is not None:
                offscreen.free()
                setattr(self, name, None)

    # MARK: picking

    def set_pick(self, obj, settings, on_pick, mode='FRONT'):
        """Show obj's bounding box and let a click pick its front side (mode 'FRONT') or the snap point
        its origin goes to (mode 'ORIGIN'); obj None ends picking."""
        name = obj.name if obj is not None else ""
        if name != self.pick_object or mode != self.pick_mode:
            self._hover = None
        self.pick_object, self.pick_settings, self.on_pick, self.pick_mode = name, settings, on_pick, mode
        self.update()

    def _picked(self):
        obj = bpy.data.objects.get(self.pick_object) if self.pick_object else None
        return obj if obj is not None and self.pick_settings is not None and origin.applies(obj) else None

    def _project(self, point):
        clip = self._mvp @ Vector((point.x, point.y, point.z, 1.0))
        if clip.w <= 1e-6:
            return None
        return QtCore.QPointF((clip.x / clip.w + 1) / 2 * self.width(), (1 - clip.y / clip.w) / 2 * self.height())

    def _box_screen(self, obj):
        """(box corners on screen, None when behind the camera; [(face, polygon)] of the box faces
        turned to the camera, which never overlap on a box)."""
        low, high = origin.box(obj)
        world = obj.matrix_world
        corners = [world @ Vector((x, y, z)) for x in (low.x, high.x) for y in (low.y, high.y) for z in (low.z, high.z)]
        points = [self._project(c) for c in corners]
        eye = self._eye()
        normal_matrix = world.to_3x3().inverted_safe().transposed()
        faces = []
        for face, (axis, side) in front.FACES.items():
            u, v = (a for a in range(3) if a != axis)
            quad = []
            for i, j in ((0, 0), (1, 0), (1, 1), (0, 1)):
                local = Vector()
                local[axis] = low[axis] if side < 0 else high[axis]
                local[u] = (low, high)[i][u]
                local[v] = (low, high)[j][v]
                quad.append(world @ local)
            center = sum(quad, Vector()) / 4
            if (normal_matrix @ front.direction(face)).dot(eye - center) <= 0:
                continue  # turned away from the camera
            screen = [self._project(p) for p in quad]
            if None not in screen:
                faces.append((face, QtGui.QPolygonF(screen)))
        return points, faces

    def _face_at(self, position):
        obj = self._picked()
        if obj is None or self._mvp is None or self.message:
            return None
        for face, polygon in self._box_screen(obj)[1]:
            if polygon.containsPoint(position, QtCore.Qt.OddEvenFill):
                return face
        return None

    def _points_screen(self, obj):
        """[(key, screen point, in sight)] for the box's snap points in front of the camera."""
        low, high = origin.box(obj)
        world = obj.matrix_world
        eye = self._eye()
        normal_matrix = world.to_3x3().inverted_safe().transposed()
        facing = set()
        for axis, side in _ALL_FACES:
            local = (low + high) / 2
            local[axis] = low[axis] if side < 0 else high[axis]
            normal = Vector()
            normal[axis] = side
            if (normal_matrix @ normal).dot(eye - world @ local) > 0:
                facing.add((axis, side))
        result = []
        for key in origin.POINT_KEYS:
            screen = self._project(world @ origin.point(low, high, key))
            if screen is None:
                continue
            on_faces = {(axis, -1 if key[axis] == 0 else 1) for axis in range(3) if key[axis] != 1}
            # The center is on no face but is always worth offering.
            result.append((key, screen, bool(on_faces & facing) or not on_faces))
        return result

    def _point_at(self, position):
        obj = self._picked()
        if obj is None or self._mvp is None or self.message:
            return None
        best, best_rank = None, None
        for key, screen, in_sight in self._points_screen(obj):
            distance = (screen - position).manhattanLength()
            if distance > _POINT_REACH * 1.5:
                continue
            rank = (not in_sight, distance)  # a point in sight wins over one behind the box
            if best_rank is None or rank < best_rank:
                best, best_rank = key, rank
        return best

    def _target_at(self, position):
        return self._point_at(position) if self.pick_mode == 'ORIGIN' else self._face_at(position)

    @staticmethod
    def _tag(painter, anchor, text, align=QtCore.Qt.AlignCenter):
        """Text on a dark rounded backing, readable over any scene; centered on anchor (a QPointF)
        or, for AlignLeft, starting at it."""
        text = i18n.tr_any(text)
        metrics = painter.fontMetrics()
        box = metrics.boundingRect(QtCore.QRect(0, 0, 1000, 1000), QtCore.Qt.AlignCenter, text)
        box = QtCore.QRectF(box).adjusted(-6, -3, 6, 3)
        if align == QtCore.Qt.AlignCenter:
            box.moveCenter(anchor)
        else:
            box.moveTopLeft(anchor)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(20, 20, 20, 190))
        painter.drawRoundedRect(box, 4, 4)
        painter.setPen(QtGui.QColor(240, 240, 240))
        painter.drawText(box, QtCore.Qt.AlignCenter, text)

    def _face_label(self, face, current, suggested, axis):
        if face == self._hover:
            return "Front" if face == current else f"Set as front\n({face} → {axis})"
        if face == current:
            return "Front"
        return "Suggested" if face == suggested else ""

    def _paint_box(self, painter, points):
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 170), 1))
        painter.setBrush(QtCore.Qt.NoBrush)
        for a, b in _BOX_EDGES:
            if points[a] is not None and points[b] is not None:
                painter.drawLine(points[a], points[b])

    def _paint_origin(self, painter, obj):
        s = self.pick_settings
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        self._paint_box(painter, self._box_screen(obj)[0])
        for key, screen, in_sight in self._points_screen(obj):
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QColor(255, 255, 255, 220 if in_sight else 70))
            painter.drawEllipse(screen, 3, 3)
        labels = []
        current = self._project(obj.matrix_world.translation)
        rule = origin.check(obj, s)
        if rule is not None and (not rule.ok or rule.manual) and rule.target.length > 1e-4:
            # Where the mount rule would put it, when that is not where the origin is.
            target = self._project(obj.matrix_world @ rule.target)
            if target is not None:
                painter.setBrush(QtCore.Qt.NoBrush)
                painter.setPen(QtGui.QPen(_HINT, 2, QtCore.Qt.DashLine))
                painter.drawEllipse(target, 9, 9)
                labels.append((target + QtCore.QPointF(0, 22), f"By mount ({rule.mount})"))
        if current is not None:
            painter.setPen(QtGui.QPen(QtGui.QColor(20, 20, 20), 1))
            painter.setBrush(_FRONT)
            painter.drawEllipse(current, 6, 6)
            labels.append((current + QtCore.QPointF(0, -20), "Origin (by hand)" if rule and rule.manual else "Origin"))
        if self._hover is not None:
            low, high = origin.box(obj)
            hover = self._project(obj.matrix_world @ origin.point(low, high, self._hover))
            if hover is not None:
                painter.setPen(QtGui.QPen(QtGui.QColor(20, 20, 20), 1))
                painter.setBrush(_HOVER)
                painter.drawEllipse(hover, 7, 7)
                labels = [(hover + QtCore.QPointF(0, -26), f"Set origin here\n{origin.point_name(self._hover)}")]
        for anchor, text in labels:
            self._tag(painter, anchor, text)
        self._tag(painter, QtCore.QPointF(10, 8), "Click a point to set the origin by hand", QtCore.Qt.AlignLeft)

    def _paint_pick(self, painter):
        obj = self._picked()
        if obj is None or self._mvp is None:
            return
        if self.pick_mode == 'ORIGIN':
            self._paint_origin(painter, obj)
            return
        s = self.pick_settings
        points, faces = self._box_screen(obj)
        current = front.current_face(obj, s)
        suggested = front.auto_face(obj, s)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        for face, polygon in faces:
            color = _HOVER if face == self._hover else _FRONT if face == current else None
            if color is not None:
                fill = QtGui.QColor(color)
                fill.setAlpha(110 if face == self._hover else 70)
                painter.setPen(QtCore.Qt.NoPen)
                painter.setBrush(fill)
                painter.drawPolygon(polygon)
            if face == suggested and face != self._hover:
                painter.setBrush(QtCore.Qt.NoBrush)
                painter.setPen(QtGui.QPen(_HINT, 2, QtCore.Qt.DashLine))
                painter.drawPolygon(polygon)
        self._paint_box(painter, points)
        for face, polygon in faces:  # labels last, over the box lines
            label = self._face_label(face, current, suggested, s.front_axis)
            if label:
                self._tag(painter, polygon.boundingRect().center(), label)
        self._tag(painter, QtCore.QPointF(10, 8), f"Click the side that is the front · front axis {s.front_axis}",
                  QtCore.Qt.AlignLeft)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor(40, 40, 40))
        if self._image is not None and not self.message:
            painter.drawImage(self.rect(), self._image)
            self._paint_pick(painter)
        if self.message:
            painter.setPen(QtGui.QColor(160, 160, 160))
            painter.drawText(self.rect().adjusted(16, 16, -16, -16),
                             QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap, self.message)
        painter.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.request()

    def showEvent(self, event):
        super().showEvent(event)
        self.request()

    # MARK: mouse

    def mousePressEvent(self, event):
        pan = event.button() == QtCore.Qt.MiddleButton or (
            event.button() == QtCore.Qt.LeftButton and event.modifiers() & QtCore.Qt.ShiftModifier)
        self._drag = ('PAN' if pan else 'ORBIT', event.position())
        self._press = event.position() if event.button() == QtCore.Qt.LeftButton and not pan else None

    def _set_hover(self, target):
        if target != self._hover:
            self._hover = target
            self.setCursor(QtCore.Qt.PointingHandCursor if target is not None else QtCore.Qt.ArrowCursor)
            self.update()

    def mouseMoveEvent(self, event):
        if self._drag is None:
            self._set_hover(self._target_at(event.position()))
            return
        if self._press is not None:
            if (event.position() - self._press).manhattanLength() < _CLICK_SLOP:
                return  # still a click
            self._press = None
            self._set_hover(None)
        mode, last = self._drag
        delta = event.position() - last
        self._drag = (mode, event.position())
        self._interactive = True
        if mode == 'ORBIT':
            self.yaw -= delta.x() * 0.01
            self.pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, self.pitch + delta.y() * 0.01))
        else:
            rotation = self._view_matrix().inverted().to_3x3()
            scale = self.distance * 2 * math.tan(FOV / 2) / max(self.height(), 1)
            self.target += rotation @ Vector((-delta.x() * scale, delta.y() * scale, 0))
        self.request()

    def mouseReleaseEvent(self, event):
        self._drag = None
        if self._interactive and not self._zoom_pending:
            self._interactive = False
            self.request()
        if self._press is not None:
            self._press = None
            target = self._target_at(event.position())
            if target is not None and self.on_pick is not None:
                self.on_pick(self.pick_object, target)
        self._set_hover(self._target_at(event.position()))

    def leaveEvent(self, event):
        self._set_hover(None)

    def mouseDoubleClickEvent(self, event):
        self.reframe()

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120
        if not steps:
            return
        self.distance = max(0.01, self.distance * 0.85 ** steps)
        self._interactive = True
        self._zoom_deadline = time.monotonic() + _ZOOM_SETTLE_SECONDS
        if not self._zoom_pending:
            self._zoom_pending = True
            bpy.app.timers.register(self._finish_zoom, first_interval=_ZOOM_SETTLE_SECONDS)
        self.request()

    def _finish_zoom(self):
        try:
            if not self.isVisible():
                self._zoom_pending = False
                self._interactive = False
                return None
        except RuntimeError:
            return None  # the Qt object was destroyed
        remaining = self._zoom_deadline - time.monotonic()
        if remaining > 0:
            return remaining
        if self._drag is not None:
            return _ZOOM_SETTLE_SECONDS
        self._zoom_pending = False
        self._interactive = False
        self.request()
        return None
