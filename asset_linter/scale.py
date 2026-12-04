"""Scale step (Scale Normalize): every object at scale 1, 1, 1.

A scale left on an object is applied by exporters and engines in different ways, and every later step
(bounding box, origin, front) reads the local box, so the scale is applied to the data first: the data is
scaled, the object goes back to 1 and its children are held in place, so nothing moves on screen.

Instances share their data, so they are applied together when they all carry the same scale. Instances at
different scales cannot share one scaled copy of the data; those are reported and left to a person.
"""

from typing import NamedTuple

import bpy
from mathutils import Matrix, Vector

from . import normals

TOLERANCE = 1e-4

OK, SCALED, MIXED, MANUAL = "OK", "SCALED", "MIXED", "MANUAL"


class Result(NamedTuple):
    state: str  # OK / SCALED (fixable) / MIXED (instances differ) / MANUAL (type the fix cannot handle)
    scale: Vector


def scale_of(obj):
    """The object's own scale, the delta scale included."""
    return Vector(a * b for a, b in zip(obj.scale, obj.delta_scale))


def is_unit(scale):
    return all(abs(v - 1) <= TOLERANCE for v in scale)


def _same(a, b):
    return all(abs(x - y) <= TOLERANCE for x, y in zip(a, b))


def users(obj):
    """Objects sharing obj's data (obj itself included)."""
    if obj.data is None:
        return [obj]
    return [o for o in bpy.data.objects if o.data == obj.data]


def check(obj):
    scale = scale_of(obj)
    if is_unit(scale):
        return Result(OK, scale)
    if obj.type == 'ARMATURE':
        # Bones, poses and the meshes they deform all depend on the armature's scale.
        return Result(MANUAL, scale)
    if any(not _same(scale_of(other), scale) for other in users(obj)):
        return Result(MIXED, scale)
    return Result(SCALED, scale)


def text(scale):
    return ", ".join(f"{v:.4g}" for v in scale)


def mirrored(scale):
    return scale.x * scale.y * scale.z < 0


def can_split(obj):
    """Instances at different scales whose data can be scaled: split_apply can sort them out."""
    data = obj.data
    return (check(obj).state == MIXED and data is not None and hasattr(data, "transform")
            and obj.type != 'ARMATURE')


def split_apply(obj):
    """Make Single User & Apply: the instances sharing obj's data are grouped by scale; each group gets data of
    its own (the group at scale 1, or else the largest, keeps the original) and the scale is applied to it.
    Instances at the same scale stay instances of each other; nothing moves on screen."""
    if not can_split(obj):
        return False
    groups = {}
    for user in users(obj):
        key = tuple(round(v, 4) for v in scale_of(user))
        groups.setdefault(key, []).append(user)
    keep = next((key for key in groups if is_unit(key)), None) or max(groups, key=lambda key: len(groups[key]))
    original = obj.data
    for key, members in groups.items():
        if key != keep:
            copy = original.copy()
            for member in members:
                member.data = copy
    # Every group has data of its own now, so each one is a plain fix.
    for key, members in groups.items():
        if not is_unit(key):
            fix(members[0])
    return True


def reset(obj):
    """Set the scale back to 1, 1, 1 without applying it: the object shrinks or grows on screen."""
    if is_unit(scale_of(obj)):
        return False
    obj.scale = (1, 1, 1)
    obj.delta_scale = (1, 1, 1)
    return True


def fix(obj):
    """Apply the scale to the data for every instance; nothing moves on screen. False when it can't."""
    result = check(obj)
    if result.state != SCALED:
        return False
    scale = result.scale
    matrix = Matrix.Diagonal((*scale, 1.0))
    data = obj.data
    if data is not None and hasattr(data, "transform"):
        data.transform(matrix)
        if isinstance(data, bpy.types.Mesh):
            if mirrored(scale):
                data.flip_normals()  # a mirror turns the faces inside out
            data.update()
            normals.forget(data)
    elif obj.type == 'EMPTY':
        obj.empty_display_size *= max(abs(v) for v in scale)
    for user in users(obj):
        # Location @ rotation @ scale: the scale comes last, so dropping it moves nothing else.
        user.scale = (1, 1, 1)
        user.delta_scale = (1, 1, 1)
        for child in user.children:
            child.matrix_parent_inverse = matrix @ child.matrix_parent_inverse
    return True
