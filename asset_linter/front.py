"""Front of a model: which side of its bounding box faces the convention's front axis.

The front cannot be told from the shape, so a person picks it: one of the four side faces of the
local bounding box. The mesh is then turned about its origin (in 90° steps around Z) until that face
points along the front axis, and the object is turned back the same amount, so nothing moves on
screen; only the local axes change. The axis the front was set against is kept on the data
("front_axis"), shared by every instance, so changing the convention later is a fix, not a redo.
Only meshes have a front: curves, lights, empties and the like are not checked.
"""

import math
from typing import NamedTuple

import bpy
from mathutils import Matrix, Vector

from . import hierarchy, origin

FRONT_KEY = "front_axis"
AXIS_ITEMS = [
    ('-Y', "-Y", "Front faces -Y, toward Blender's Front view (numpad 1)"),
    ('+Y', "+Y", "Front faces +Y"),
    ('-X', "-X", "Front faces -X"),
    ('+X', "+X", "Front faces +X"),
]
AXES = tuple(key for key, *_ in AXIS_ITEMS)
# Side faces of the local box, by the axis they face.
FACES = {"+X": (0, 1), "-X": (0, -1), "+Y": (1, 1), "-Y": (1, -1)}

OK, UNSET, STALE = "OK", "UNSET", "STALE"


class Result(NamedTuple):
    state: str  # OK / UNSET / STALE
    stored: str  # the axis the front was set against, "" when never set


def direction(face):
    axis, side = FACES[face]
    vector = Vector()
    vector[axis] = side
    return vector


def face_name(axis, side):
    return f"{'+' if side > 0 else '-'}{'XY'[axis]}"


def applies(obj, s):
    """Mesh models; curves, lights and empties have no front worth setting, floor planes and walls none to pick."""
    return obj.type == 'MESH' and hierarchy.is_model(obj, s)


def check(obj, s):
    stored = str(obj.data.get(FRONT_KEY, "")) if obj.data is not None else ""
    if stored not in AXES:
        return Result(UNSET, "")
    return Result(OK if stored == s.front_axis else STALE, stored)


def rotation(face, s):
    """Rotation around Z that turns the local face toward the front axis (a multiple of 90°)."""
    a, b = direction(face), direction(s.front_axis)
    angle = math.atan2(a.x * b.y - a.y * b.x, a.dot(b))
    return Matrix.Rotation(round(angle / (math.pi / 2)) * (math.pi / 2), 4, 'Z')


def set_front(obj, face, s):
    """Make the local face the front: the mesh turns, the object turns back, nothing moves on screen."""
    data = obj.data
    turn = rotation(face, s)
    if turn != Matrix.Identity(4):
        data.transform(turn)
        if isinstance(data, bpy.types.Mesh):
            data.update()
        back = turn.inverted()
        for user in [o for o in bpy.data.objects if o.data == data]:
            user.matrix_basis = user.matrix_basis @ back
            for child in user.children:
                child.matrix_parent_inverse = turn @ child.matrix_parent_inverse
    data[FRONT_KEY] = s.front_axis
    origin.clear_cache()


def wall_face(obj, s):
    """For an object mounted on a wall (set in its "mount" property): the side facing away from the wall."""
    if str(obj.get(origin.MOUNT_KEY, "")).lower() != "wall":
        return None
    low, high = origin.box(obj)
    side = origin.wall_side(obj, low, high, origin.walls(s))
    return face_name(side[0], -side[1]) if side is not None else None


def auto_face(obj, s):
    """The face a fix can make the front without asking: the old front after the axis changed,
    or the side away from the wall for a wall object. None when a person has to pick."""
    result = check(obj, s)
    if result.state == STALE:
        return result.stored
    if result.state == UNSET:
        return wall_face(obj, s)
    return None


def current_face(obj, s):
    """The local face that is the front now, or None when it was never set."""
    return check(obj, s).stored or None
