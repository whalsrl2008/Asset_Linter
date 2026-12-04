"""Normals (Geometry step): every face of a mesh should face the way the mesh is seen from.

Most models are seen from outside, so their faces point outward. An interior space (a room shell) is seen
from inside, so its faces point inward. The expected direction comes from the custom property "normals"
("outward" / "inward"); without it, a closed mesh with other objects inside it, or an IfcSpace, is taken as
an interior.

What can be told for sure:
- A closed mesh: which faces point the other way than expected (Blender's Recalculate Outside tells outward).
- An open mesh (a single plane, a one-sided wall) has no inside, so only faces turned against their
  neighbours count: the side with less area is the wrong one.
The fix flips those faces; instances share the mesh, so they are fixed together.

When the normals are right as they are (a guess gone wrong, two-sided foliage, a decal), Keep As Is
accepts them: the mesh data remembers a fingerprint of its normals ("normals_kept"), and the mesh passes
until its faces change. Check Again forgets it.
"""

import contextlib
import zlib
from typing import NamedTuple

import bmesh
import bpy
import numpy as np
from mathutils import Vector

KEY = "normals"
KEPT_KEY = "normals_kept"  # on the mesh data: fingerprint of the normals accepted as they are
OUTWARD, INWARD = "outward", "inward"
DIRECTIONS = (OUTWARD, INWARD)
INTERIOR_CLASSES = {"IfcSpace"}


class Result(NamedTuple):
    expected: str  # outward / inward
    guessed: bool  # True when the "normals" property is not set
    closed: bool
    wrong: tuple  # indices of the faces facing the wrong way (none when kept)
    faces: int
    kept: bool = False  # accepted as they are (Keep As Is) and unchanged since


def applies(obj):
    """Meshes whose faces are seen: not wireframe or bounds helpers, nor meshes left out of renders."""
    return (obj.type == 'MESH' and obj.data is not None and len(obj.data.polygons) > 0
            and obj.display_type not in {'WIRE', 'BOUNDS'} and not obj.hide_render)


def _contains_others(obj):
    """True when another object lies wholly inside the mesh's bounding box (a room with things in it)."""
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    low = Vector(tuple(min(c[i] for c in corners) for i in range(3)))
    high = Vector(tuple(max(c[i] for c in corners) for i in range(3)))
    if any(high[i] - low[i] < 1e-4 for i in range(3)):
        return False  # flat: holds nothing
    family = {obj, *obj.children_recursive}  # its own parts (a chair's legs, a wall's door) don't count
    for other in bpy.context.scene.objects:
        if other in family or other.type != 'MESH' or not applies(other):
            continue
        # All of it inside, not just its center: a leg's thin box must not "hold" the chair around it.
        # Touching counts as inside: furniture stands on the room's floor.
        if all(all(low[i] - 1e-4 <= point[i] <= high[i] + 1e-4 for i in range(3))
               for point in (other.matrix_world @ Vector(c) for c in other.bound_box)):
            return True
    return False


_held = {}


def _holds_others(obj):
    """_contains_others, kept until the object moves or the scene gains or loses objects (it is asked on
    every refresh of the sheet)."""
    key = (obj.as_pointer(), tuple(round(v, 4) for row in obj.matrix_world for v in row),
           tuple(tuple(c) for c in obj.bound_box), len(bpy.context.scene.objects))
    if key not in _held:
        if len(_held) > 2048:
            _held.clear()
        _held[key] = _contains_others(obj)
    return _held[key]


def expected(obj, closed):
    """(direction, guessed)."""
    stored = str(obj.get(KEY, "")).lower()
    if stored in DIRECTIONS:
        return stored, False
    if obj.get("ifc_class") in INTERIOR_CLASSES or (closed and _holds_others(obj)):
        return INWARD, True
    return OUTWARD, True


_cache = {}
# The last signature of each mesh, reused inside cached() until a depsgraph update reports new geometry.
_signatures = {}
_wrong = {}
_trusting = 0


@contextlib.contextmanager
def cached():
    """For what is only shown: trust the last signature instead of reading every face of every mesh.
    Fixes and the export gate run outside this and always read the mesh."""
    global _trusting
    _trusting += 1
    try:
        yield
    finally:
        _trusting -= 1


def forget(mesh=None):
    """The mesh (or every mesh) may have changed."""
    if mesh is None:
        _signatures.clear()
    else:
        _signatures.pop(mesh.as_pointer(), None)


def note_updates(depsgraph):
    for update in depsgraph.updates:
        if isinstance(update.id, bpy.types.Mesh) and update.is_updated_geometry:
            forget(update.id.original)


def _current_signature(mesh):
    if _trusting:
        known = _signatures.get(mesh.as_pointer())
        if known is not None and known[1:3] == (len(mesh.polygons), len(mesh.vertices)):
            return known
    signature = _signature(mesh)
    _signatures[mesh.as_pointer()] = signature
    return signature


def _signature(mesh):
    """Changes whenever the faces or their winding change."""
    count = len(mesh.polygons)
    normals = np.empty(count * 3, dtype=np.float32)
    mesh.polygons.foreach_get("normal", normals)
    coords = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", coords)
    return (mesh.as_pointer(), count, len(mesh.vertices), _crc(normals.round(3)), _crc(coords.round(4)))


def _crc(values):
    """Stable across sessions (unlike hash()), so it can be saved in the file; -0.0 counts as 0.0."""
    return f"{zlib.crc32((values + 0.0).tobytes()):08x}"


def _fingerprint(mesh):
    """The faces, their winding and the vertices, as saved by Keep As Is."""
    _, count, verts, normals, coords = _signature(mesh)
    return f"{count}:{verts}:{normals}:{coords}"


def _analyze(mesh):
    """(signature, closed, faces flipped against Recalculate Outside, face count, area of those faces, all area)."""
    key = _current_signature(mesh)
    known = _cache.get(key)
    if known is not None:
        return known
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()
    closed = all(len(edge.link_faces) == 2 for edge in bm.edges) and len(bm.edges) > 0
    before = [face.normal.copy() for face in bm.faces]
    areas = [face.calc_area() for face in bm.faces]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    against = tuple(i for i, face in enumerate(bm.faces) if face.normal.dot(before[i]) < 0)
    bm.free()
    if len(_cache) > 512:
        _cache.clear()
        _wrong.clear()
    result = (key, closed, against, len(areas), sum(areas[i] for i in against), sum(areas))
    _cache[key] = result
    return result


def _wrong_faces(analysis, direction):
    """Indices of the faces facing the wrong way, worked out once per mesh state and direction."""
    key, closed, against, faces, flipped_area, all_area = analysis
    if closed:
        keep_against = direction == OUTWARD
    else:
        # No inside to tell: the faces with less area against the rest are the wrong ones.
        keep_against = flipped_area <= all_area - flipped_area
    if keep_against:
        return against
    wrong = _wrong.get(key)
    if wrong is None:
        against_set = set(against)
        wrong = _wrong[key] = tuple(i for i in range(faces) if i not in against_set)
    return wrong


def check(obj):
    """Result, or None for objects without faces."""
    if not applies(obj):
        return None
    analysis = _analyze(obj.data)
    closed, faces = analysis[1], analysis[3]
    direction, guessed = expected(obj, closed)
    # Recalculate Outside points every face outward: on a closed mesh, faces turned against it point inward.
    wrong = _wrong_faces(analysis, direction)
    if wrong and is_kept(obj):
        return Result(direction, guessed, closed, (), faces, True)
    return Result(direction, guessed, closed, wrong, faces)


def is_kept(obj):
    """True when the normals were accepted as they are and the mesh has not changed since."""
    stored = obj.data.get(KEPT_KEY) if obj.data is not None else None
    if not stored:
        return False
    _, count, verts, normals, coords = _current_signature(obj.data)
    return str(stored) == f"{count}:{verts}:{normals}:{coords}"


def keep(obj):
    """Accept the normals as they are now: nothing turns. The mesh is shared, so instances pass too."""
    obj.data[KEPT_KEY] = _fingerprint(obj.data)


def check_again(obj):
    """Forget Keep As Is: the faces are checked again."""
    if obj.data is not None and KEPT_KEY in obj.data:
        del obj.data[KEPT_KEY]


def fix(obj):
    """Flip the faces facing the wrong way; the mesh is shared by its instances. False when nothing to do."""
    result = check(obj)
    if result is None or not result.wrong:
        return False
    check_again(obj)
    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()
    for index in result.wrong:
        bm.faces[index].normal_flip()
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    _cache.clear()
    _wrong.clear()
    forget(mesh)
    return True
