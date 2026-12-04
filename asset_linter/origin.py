"""Origin rule: where an object's origin belongs depends on what it is mounted on.

- floor:   center of the bounding box's bottom face
- wall:    center of the side face touching the wall (the nearest wall mesh decides which side)
- ceiling: center of the top face

The mount comes from the custom property "mount" (floor / wall / ceiling). Without it, the face the origin
already sits on tells the mount. An origin on no face at all is a wall object when one of its sides touches
a wall, otherwise a floor object.

A person can also put the origin on any of the 27 snap points of the box (corners, edge middles, face
centers, the center) by hand. The data is then marked "origin_manual", shared by every instance, and the
rule leaves it alone until it is set back to automatic. When the origin is already where the person wants
it but the rule disagrees (a custom point, say), "keep" marks it the same way without moving anything.
"""

from typing import NamedTuple

import fnmatch

import bpy
from mathutils import Matrix, Vector

from . import normals

MOUNT_KEY = "mount"
MANUAL_KEY = "origin_manual"
MOUNTS = ("floor", "wall", "ceiling")
GEOMETRY_TYPES = {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}
# How far a side face may be from a wall to count as touching it (m).
WALL_REACH = 0.5
TOLERANCE = 0.01  # 1% of the box size along each axis
# Local face centers as (axis, side): side -1 is the low end of the axis, +1 the high end.
_SIDES = ((0, -1), (0, 1), (1, -1), (1, 1))
_LABELS = {"floor": "bottom face", "ceiling": "top face", "wall": "wall side face"}


class Result(NamedTuple):
    mount: str  # floor / wall / ceiling
    guessed: bool  # True when the mount was not set in the "mount" property
    target: Vector  # local position where the origin belongs, or None when the rule cannot be checked
    ok: bool
    note: str  # what the target is, for messages
    manual: bool = False  # set by hand: always ok


def applies(obj):
    return obj.type in GEOMETRY_TYPES and obj.data is not None and any(any(c) for c in obj.bound_box)


def box(obj):
    corners = [Vector(c) for c in obj.bound_box]
    low = Vector(tuple(min(c[i] for c in corners) for i in range(3)))
    high = Vector(tuple(max(c[i] for c in corners) for i in range(3)))
    return low, high


def _face_center(low, high, axis, side):
    center = (low + high) / 2
    center[axis] = low[axis] if side < 0 else high[axis]
    return center


def _near(point, target, low, high):
    """Within 1% of the box size along every axis."""
    size = high - low
    return all(abs(point[i] - target[i]) <= max(size[i] * TOLERANCE, 1e-5) for i in range(3))


def walls(s, objects=None):
    patterns = [p.strip() for p in s.wall_pattern.split(",") if p.strip()]
    if not patterns:
        return []
    objects = bpy.context.scene.objects if objects is None else objects
    return [o for o in objects if o.type == 'MESH' and any(fnmatch.fnmatchcase(o.name, p) for p in patterns)]


def wall_side(obj, low, high, wall_objects):
    """(axis, side) of the side face nearest to a wall, or None when no wall is within reach."""
    best, best_distance = None, WALL_REACH
    for axis, side in _SIDES:
        point = obj.matrix_world @ _face_center(low, high, axis, side)
        for wall in wall_objects:
            if wall == obj:
                continue
            found, location, _normal, _index = wall.closest_point_on_mesh(
                wall.matrix_world.inverted() @ point, distance=WALL_REACH * 4)
            if not found:
                continue
            distance = (wall.matrix_world @ location - point).length
            if distance < best_distance:
                best, best_distance = (axis, side), distance
    return best


def _guess(low, high):
    """The mount the current origin suggests, or None when it sits on no face center."""
    origin = Vector()
    if _near(origin, _face_center(low, high, 2, -1), low, high):
        return "floor"
    if _near(origin, _face_center(low, high, 2, 1), low, high):
        return "ceiling"
    if any(_near(origin, _face_center(low, high, axis, side), low, high) for axis, side in _SIDES):
        return "wall"
    return None


_cache = {}


def clear_cache():
    _cache.clear()


def check(obj, s):
    """Result for the object, or None when it has no geometry of its own."""
    if not applies(obj):
        return None
    mount = str(obj.get(MOUNT_KEY, "")).lower()
    key = (obj.name, mount, tuple(tuple(row) for row in obj.matrix_world), obj.data.name,
           tuple(tuple(c) for c in obj.bound_box), s.wall_pattern, is_manual(obj))
    cached = _cache.get(key)
    if cached is not None:
        return cached
    if len(_cache) > 4096:
        _cache.clear()
    result = _check(obj, s, mount)
    if is_manual(obj):
        result = result._replace(ok=True, manual=True)
    _cache[key] = result
    return result


def _check(obj, s, mount):
    low, high = box(obj)
    guessed = mount not in MOUNTS
    side = None
    if guessed:
        mount = _guess(low, high)
        if mount is None:
            side = wall_side(obj, low, high, walls(s))
            mount = "wall" if side is not None else "floor"
    origin = Vector()
    if mount == "floor":
        target = _face_center(low, high, 2, -1)
    elif mount == "ceiling":
        target = _face_center(low, high, 2, 1)
    else:
        side = side or wall_side(obj, low, high, walls(s))
        if side is None:
            # No wall nearby: any side face center will do, the nearest one is the fix.
            centers = [_face_center(low, high, axis, sign) for axis, sign in _SIDES]
            target = min(centers, key=lambda c: (c - origin).length)
            note = "a side face (no wall within reach)"
            return Result(mount, guessed, target, _near(origin, target, low, high), note)
        target = _face_center(low, high, *side)
    return Result(mount, guessed, target, _near(origin, target, low, high), _LABELS[mount])


def message(result):
    how = f"{result.mount}, guessed" if result.guessed else result.mount
    return f"Origin should be at the center of the {result.note} ({how} object)"


def is_manual(obj):
    return obj.data is not None and bool(obj.data.get(MANUAL_KEY))


# MARK: snap points

def point(low, high, key):
    """Local position of a snap point; key is (i, j, k), each 0 = low end, 1 = middle, 2 = high end."""
    return Vector(tuple((low[a], (low[a] + high[a]) / 2, high[a])[key[a]] for a in range(3)))


POINT_KEYS = tuple((i, j, k) for k in range(3) for j in range(3) for i in range(3))


def point_name(key):
    i, j, k = key
    if key == (1, 1, 1):
        return "box center"
    level = ("bottom", "middle", "top")[k]
    sides = " ".join(f"{('-', '', '+')[n]}{axis}" for n, axis in ((i, "X"), (j, "Y")) if n != 1)
    if not sides:
        return f"{level} center"
    return f"{level} {sides} {'corner' if i != 1 and j != 1 else 'edge'}"


def point_at(low, high, position):
    """Key of the snap point at a local position, or None."""
    return next((key for key in POINT_KEYS if _near(position, point(low, high, key), low, high)), None)


def current_point(obj):
    low, high = box(obj)
    return point_at(low, high, Vector())


# MARK: moving the origin

def move(obj, target):
    """Move the origin to the local target without moving the geometry, children or other instances."""
    data = obj.data
    data.transform(Matrix.Translation(-target))
    if isinstance(data, bpy.types.Mesh):
        data.update()
        normals.forget(data)
    for user in [o for o in bpy.data.objects if o.data == data]:
        # The object moves by the offset in its own axes; its children are held in place.
        user.matrix_basis = user.matrix_basis @ Matrix.Translation(target)
        for child in user.children:
            child.matrix_parent_inverse = Matrix.Translation(-target) @ child.matrix_parent_inverse
    _cache.clear()


def fix(obj, result):
    """Move the origin where the rule puts it."""
    move(obj, result.target)


def set_point(obj, key):
    """Put the origin on a snap point by hand; the rule no longer checks it."""
    low, high = box(obj)
    move(obj, point(low, high, key))
    obj.data[MANUAL_KEY] = True
    _cache.clear()


def keep(obj):
    """Accept the origin where it is now: marked as set by hand, nothing moves."""
    obj.data[MANUAL_KEY] = True
    _cache.clear()


def set_auto(obj):
    """Back to the rule (the origin stays where it is until the rule's fix moves it)."""
    if obj.data is not None and MANUAL_KEY in obj.data:
        del obj.data[MANUAL_KEY]
    _cache.clear()
