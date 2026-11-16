"""Origin rule: where an object's origin belongs depends on what it is mounted on.

- floor:   center of the bounding box's bottom face
- wall:    center of the side face touching the wall (the nearest wall mesh decides which side)
- ceiling: center of the top face

The mount comes from the custom property "mount" (floor / wall / ceiling). Without it, the face the origin
already sits on tells the mount. An origin on no face at all is a wall object when one of its sides touches
a wall, otherwise a floor object.
"""

from typing import NamedTuple

import fnmatch

import bpy
from mathutils import Matrix, Vector

MOUNT_KEY = "mount"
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
           tuple(tuple(c) for c in obj.bound_box), s.wall_pattern)
    cached = _cache.get(key)
    if cached is not None:
        return cached
    if len(_cache) > 4096:
        _cache.clear()
    result = _check(obj, s, mount)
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


def fix(obj, result):
    """Move the origin to the target without moving the geometry, children or other instances."""
    data = obj.data
    data.transform(Matrix.Translation(-result.target))
    if isinstance(data, bpy.types.Mesh):
        data.update()
    for user in [o for o in bpy.data.objects if o.data == data]:
        # The object moves by the offset in its own axes; its children are held in place.
        user.matrix_basis = user.matrix_basis @ Matrix.Translation(result.target)
        for child in user.children:
            child.matrix_parent_inverse = Matrix.Translation(-result.target) @ child.matrix_parent_inverse
    _cache.clear()
