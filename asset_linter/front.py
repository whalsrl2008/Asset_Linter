"""Front of a model: which side of its bounding box faces the convention's front axis.

The front cannot be told from the shape, so a person picks it: one of the six faces of the local
bounding box. The mesh is then turned about its origin in 90° steps until that face points along the
front axis (around Z for a side face; the top or bottom face tips the mesh over, for a model built
lying down), and the object is turned back the same amount, so nothing moves on screen; only the
local axes change. A tip keeps the origin on the same snap point of the box (bottom center stays
bottom center), so the origin rule still holds. The axis the front was set against is kept on the data
("front_axis"), shared by every instance, so changing the convention later is a fix, not a redo.
Only meshes have a front: curves, lights, empties and the like are not checked.

When the front does not matter (a round table, a pot, a symmetric light), Keep As Is leaves the mesh as
it is and stores ANY instead of an axis: it passes under any front axis. Picking a face later sets it.
"""

import math
from typing import NamedTuple

import bpy
from mathutils import Matrix, Vector

from . import hierarchy, normals, origin

FRONT_KEY = "front_axis"
AXIS_ITEMS = [
    ('-Y', "-Y", "Front faces -Y, toward Blender's Front view (numpad 1)"),
    ('+Y', "+Y", "Front faces +Y"),
    ('-X', "-X", "Front faces -X"),
    ('+X', "+X", "Front faces +X"),
]
AXES = tuple(key for key, *_ in AXIS_ITEMS)
# Faces of the local box, by the axis they face. The front axis itself is always level (AXIS_ITEMS).
FACES = {"+X": (0, 1), "-X": (0, -1), "+Y": (1, 1), "-Y": (1, -1), "+Z": (2, 1), "-Z": (2, -1)}

ANY = "ANY"  # stored instead of an axis: the front does not matter

OK, UNSET, STALE, KEPT = "OK", "UNSET", "STALE", "KEPT"


class Result(NamedTuple):
    state: str  # OK / UNSET / STALE / KEPT (front does not matter)
    stored: str  # the axis the front was set against, ANY, "" when never set


def direction(face):
    axis, side = FACES[face]
    vector = Vector()
    vector[axis] = side
    return vector


def face_name(axis, side):
    return f"{'+' if side > 0 else '-'}{'XYZ'[axis]}"


def applies(obj, s):
    """Mesh models; curves, lights and empties have no front worth setting, floor planes and walls none to pick."""
    return obj.type == 'MESH' and hierarchy.is_model(obj, s)


def check(obj, s):
    stored = str(obj.data.get(FRONT_KEY, "")) if obj.data is not None else ""
    if stored == ANY:
        return Result(KEPT, ANY)
    if stored not in AXES:
        return Result(UNSET, "")
    return Result(OK if stored == s.front_axis else STALE, stored)


def rotation(face, s):
    """Rotation that turns the local face toward the front axis: a quarter or half turn around Z for
    a side face, a quarter turn around a level axis for the top or bottom face."""
    a, b = direction(face), direction(s.front_axis)
    if a.dot(b) < -0.5:
        turn = Matrix.Rotation(math.pi, 4, 'Z')  # opposite; the front axis is level, so around Z
    else:
        turn = a.rotation_difference(b).to_matrix().to_4x4()
    return Matrix([[round(v) for v in row] for row in turn])  # exact quarter turns, no float noise


def set_front(obj, face, s):
    """Make the local face the front: the mesh turns, the object turns back, nothing moves on screen."""
    data = obj.data
    turn = rotation(face, s)
    if turn != Matrix.Identity(4):
        low, high = origin.box(obj)
        tips = turn[2][2] != 1  # the up axis changes: another face of the box is the bottom now
        key = origin.point_at(low, high, Vector()) if tips else None
        data.transform(turn)
        if isinstance(data, bpy.types.Mesh):
            data.update()
            normals.forget(data)
        back = turn.inverted()
        for user in [o for o in bpy.data.objects if o.data == data]:
            user.matrix_basis = user.matrix_basis @ back
            for child in user.children:
                child.matrix_parent_inverse = turn @ child.matrix_parent_inverse
        if key is not None:
            # The box after the turn, from the old one: bound_box waits for a depsgraph update.
            corners = [turn @ origin.point(low, high, (i, j, k)) for i in (0, 2) for j in (0, 2) for k in (0, 2)]
            new_low = Vector(tuple(min(c[a] for c in corners) for a in range(3)))
            new_high = Vector(tuple(max(c[a] for c in corners) for a in range(3)))
            origin.move(obj, origin.point(new_low, new_high, key))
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
    """The local face that is the front now, or None when it was never set or does not matter."""
    stored = check(obj, s).stored
    return stored if stored in FACES else None


def keep(obj):
    """The front does not matter: nothing turns, and it passes under any front axis."""
    obj.data[FRONT_KEY] = ANY
