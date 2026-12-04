"""Hierarchy step: find the objects standing on floor planes and group each plane with them.

Floor planes are meshes whose name matches the convention's floor pattern (e.g. SLB_*). An object belongs to
the nearest plane below its origin, provided the origin lies inside the plane when seen from above. Each
plane gets a space Empty (IfcSpace, SPC_<body>) holding the plane and the objects on it.

An origin far outside the object's own footprint would put the object on the wrong plane, so such objects
are flagged and left out until the origin is fixed.
"""

import fnmatch
import re

import bpy
from mathutils import Matrix, Vector

from . import conventions as cv
from . import origin

SPACE_CLASS = "IfcSpace"
SPACE_PREFIX = "SPC_"
# Objects at these levels are containers of the hierarchy, not things standing on a floor.
SPATIAL_PREFIXES = {
    "IfcProject": "PRJ_", "IfcSite": "SITE_", "IfcBuilding": "BLDG_", "IfcBuildingStorey": "LV_", "IfcSpace": "SPC_",
}
# An object standing exactly on the plane may sit a hair below it.
_Z_TOLERANCE = 0.001


def patterns(s):
    return [p.strip() for p in s.floor_pattern.split(",") if p.strip()]


def is_plane(obj, s):
    return obj.type == 'MESH' and any(fnmatch.fnmatchcase(obj.name, p) for p in patterns(s))


def is_wall(obj, s):
    """Walls (the convention's wall pattern) bound the spaces rather than stand in them."""
    walls = [p.strip() for p in s.wall_pattern.split(",") if p.strip()]
    return obj.type == 'MESH' and any(fnmatch.fnmatchcase(obj.name, p) for p in walls)


def is_model(obj, s):
    """Objects with geometry of their own that stand in a space: not floor planes or walls."""
    return origin.applies(obj) and not is_plane(obj, s) and not is_wall(obj, s)


def planes(objects, s):
    return [obj for obj in objects if is_plane(obj, s)]


def spatial_class(obj):
    """The spatial level the object stands for: its ifc_class, or for an Empty without one, its name's prefix
    (SPC_Entrance is a space). None for anything else, also when another ifc_class was set on purpose."""
    own = obj.get("ifc_class")
    if own:
        return own if own in SPATIAL_PREFIXES else None
    if obj.type != 'EMPTY':
        return None
    return next((ifc_class for ifc_class, prefix in SPATIAL_PREFIXES.items()
                 if obj.name.startswith(prefix) and len(obj.name) > len(prefix)), None)


def is_spatial_group(obj):
    """A level of the spatial structure: a spatial object, or an Empty holding one (Unit01 holding the
    apartment's SPC_ spaces), which groups the spaces rather than stands in one."""
    if spatial_class(obj):
        return True
    return obj.type == 'EMPTY' and any(spatial_class(child) for child in obj.children_recursive)


def is_candidate(obj, s):
    """Objects that can be grouped: hierarchy roots, or objects sitting directly in a spatial container."""
    if is_spatial_group(obj) or is_plane(obj, s) or is_wall(obj, s):
        return False
    parent = obj.parent
    return parent is None or is_spatial_group(parent)


# MARK: Keep As Is

KEPT_KEY = "space_kept"  # on the object: the space it was accepted in ("-" for none)


def current_space(obj):
    """The nearest spatial group above the object, or None."""
    parent = obj.parent
    while parent is not None and not is_spatial_group(parent):
        parent = parent.parent
    return parent


def _space_label(obj):
    space = current_space(obj)
    return space.name if space is not None else "-"


def keep_space(obj):
    """Accept the object in the space it is in now (a switch or a sign on a room's edge); nothing moves."""
    obj[KEPT_KEY] = _space_label(obj)


def space_kept(obj):
    """True when the object was accepted where it is and has not moved to another space since."""
    stored = obj.get(KEPT_KEY)
    return stored is not None and str(stored) == _space_label(obj)


# MARK: geometry

def _world_corners(obj):
    """Bounding box corners of the object and everything parented under it, in world space."""
    corners = []
    for part in (obj, *obj.children_recursive):
        if part.type in {'MESH', 'CURVE', 'SURFACE', 'META', 'FONT', 'ARMATURE'}:
            corners.extend(part.matrix_world @ Vector(c) for c in part.bound_box)
    return corners


def origin_outside(obj):
    """True when, seen from above, the origin lies clearly outside the object's footprint.

    Floor, wall and ceiling objects keep their origin at the bottom, back or top, which are all inside
    the footprint, so this holds for any of them.
    """
    corners = _world_corners(obj)
    if not corners:
        return False  # lights, cameras, lone empties: no footprint to compare with
    xs = [c.x for c in corners]
    ys = [c.y for c in corners]
    margin = max(max(xs) - min(xs), max(ys) - min(ys)) * 0.05 + 0.01
    x, y = obj.matrix_world.translation.xy
    return not (min(xs) - margin <= x <= max(xs) + margin and min(ys) - margin <= y <= max(ys) + margin)


def _surface_height(plane, point):
    """World height of the plane under the point, or None when the point is not above the plane."""
    local = plane.matrix_world.inverted() @ point
    xs = [c[0] for c in plane.bound_box]
    ys = [c[1] for c in plane.bound_box]
    if not (min(xs) <= local.x <= max(xs) and min(ys) <= local.y <= max(ys)):
        return None
    top = max(c[2] for c in plane.bound_box)
    height = (plane.matrix_world @ Vector((local.x, local.y, top))).z
    return height if point.z >= height - _Z_TOLERANCE else None


def plane_below(obj, floor_planes):
    """The nearest plane under the object's origin, or None."""
    point = obj.matrix_world.translation
    best, best_gap = None, None
    for plane in floor_planes:
        height = _surface_height(plane, point)
        if height is None:
            continue
        gap = point.z - height
        if best_gap is None or gap < best_gap:
            best, best_gap = plane, gap
    return best


# MARK: groups

def group_name(plane, s, prefixes, body=None):
    """SPC_<body>: the plane's name without its prefix, Blender numbering or the pattern's fixed start
    (or the body given)."""
    if body is not None:
        prefixes = ()
    body = cv.NUMBERED_RE.sub("", plane.name) if body is None else body
    for prefix in sorted((p for p in prefixes if p), key=len, reverse=True):
        if body.startswith(prefix):
            body = body[len(prefix):]
            break
    else:
        for pattern in patterns(s):
            head = re.split(r"[*?\[]", pattern, maxsplit=1)[0]
            if head and body.startswith(head) and len(body) > len(head):
                body = body[len(head):]
                break
    name = SPACE_PREFIX + (body.strip("_") or plane.name)
    # A mesh or other non-empty object already holding the name gets a numbered space instead.
    candidate, number = name, 0
    while (taken := bpy.data.objects.get(candidate)) is not None and taken.type != 'EMPTY':
        number += 1
        candidate = f"{name}_{number:02d}"
    return candidate


def group_of(obj, name):
    """The ancestor called `name`, or None."""
    parent = obj.parent
    while parent is not None:
        if parent.name == name:
            return parent
        parent = parent.parent
    return None


def _ensure_group(plane, name):
    group = bpy.data.objects.get(name)
    if group is not None and group.type == 'EMPTY':
        return group
    group = bpy.data.objects.new(name, None)
    group.empty_display_type = 'PLAIN_AXES'
    group.empty_display_size = 0.5
    group["ifc_class"] = SPACE_CLASS
    for collection in plane.users_collection or (bpy.context.scene.collection,):
        collection.objects.link(group)
    # The space takes the plane's place in the hierarchy (e.g. under its storey).
    group.matrix_world = Matrix.Translation(plane.matrix_world.translation)
    _parent_keep(group, plane.parent)
    return group


def _parent_keep(obj, parent):
    """Parent without moving the object."""
    world = obj.matrix_world.copy()
    obj.parent = parent
    if parent is not None:
        obj.matrix_parent_inverse = parent.matrix_world.inverted()
    else:
        obj.matrix_parent_inverse.identity()
    obj.matrix_world = world


SLAB_CLASS = "IfcSlab"
WALL_CLASS = "IfcWall"


def group(obj, plane, name):
    """Put the plane (and the object, when it isn't the plane) under the plane's space Empty.
    A plane without an ifc_class becomes an IfcSlab, so its SLB_ name follows the convention."""
    if not plane.get("ifc_class"):
        plane["ifc_class"] = SLAB_CLASS
    space = _ensure_group(plane, name)
    for member in (plane, obj):
        if member.parent != space:
            _parent_keep(member, space)
    return space
