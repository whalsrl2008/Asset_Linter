"""Reading a product folder: spec.json, and model.glb imported into a collection of its own that is removed after."""

import json
import os

import bpy
import numpy as np

WORK_COLLECTION = "Asset Validator (work)"
PREVIEW_COLLECTION = "Asset Validator"

_ID_KINDS = ("objects", "meshes", "materials", "images", "node_groups", "textures", "cameras", "lights",
             "actions", "collections")


def load_spec(folder):
    """spec.json next to the model, or the `spec.json` text inside model.blend. None when neither has one."""
    path = os.path.join(folder, "spec.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    blend = os.path.join(folder, "model.blend")
    if not os.path.isfile(blend):
        return None
    before = set(bpy.data.texts)
    with bpy.data.libraries.load(blend) as (src, dst):
        dst.texts = [name for name in src.texts if name == "spec.json"]
    texts = [t for t in bpy.data.texts if t not in before]
    try:
        text = next((t for t in texts), None)
        return json.loads(text.as_string()) if text else None
    finally:
        for t in texts:
            bpy.data.texts.remove(t)


def _snapshot():
    return {kind: set(getattr(bpy.data, kind)) for kind in _ID_KINDS}


def _added(snapshot):
    out = []
    for kind in _ID_KINDS:
        out.extend(i for i in getattr(bpy.data, kind) if i not in snapshot[kind])
    return out


def _layer_collection(layer, collection):
    if layer.collection == collection:
        return layer
    for child in layer.children:
        found = _layer_collection(child, collection)
        if found:
            return found
    return None


class Imported:
    """One imported model.glb: its mesh object and everything the import added, so it can be removed again."""

    def __init__(self, obj, added):
        self.obj = obj
        self.added = added

    def remove(self):
        alive = []
        for block in self.added:
            try:
                block.name  # raises once the block is gone
                alive.append(block)
            except ReferenceError:
                pass
        bpy.data.batch_remove(alive)
        self.added = []


def import_glb(path, collection_name=WORK_COLLECTION, context_override=None):
    """Import into `collection_name` (made if needed) and join the meshes into one object."""
    context_override = context_override or {}
    with bpy.context.temp_override(**context_override):
        return _import_glb(path, collection_name, context_override)


def _import_glb(path, collection_name, context_override):
    scene = bpy.context.scene
    collection = bpy.data.collections.get(collection_name)
    if collection is None:
        collection = bpy.data.collections.new(collection_name)
    if collection.name not in scene.collection.children:
        scene.collection.children.link(collection)
    view_layer = bpy.context.view_layer
    previous = view_layer.active_layer_collection
    target = _layer_collection(view_layer.layer_collection, collection)
    if target is not None:
        view_layer.active_layer_collection = target
    snapshot = _snapshot()
    try:
        if bpy.context.object and bpy.context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.import_scene.gltf(filepath=path)
    finally:
        view_layer.active_layer_collection = previous
    added = _added(snapshot)
    meshes = [o for o in added if isinstance(o, bpy.types.Object) and o.type == 'MESH']
    if not meshes:
        Imported(None, added).remove()
        raise ValueError("GLB에 메시가 없습니다")
    obj = meshes[0]
    if len(meshes) > 1:
        with bpy.context.temp_override(active_object=obj, selected_editable_objects=meshes):
            bpy.ops.object.join()
    return Imported(obj, _added(snapshot) if len(meshes) > 1 else added)


class MeshData:
    """Triangles of the object as numpy arrays, in world space. Triangle order is `mesh.loop_triangles`."""

    def __init__(self, obj):
        me = obj.data
        me.calc_loop_triangles()
        self.obj = obj
        self.mesh = me
        nt = len(me.loop_triangles)
        self.n = nt
        self.loops = self._get(me.loop_triangles, "loops", nt * 3, np.int32).reshape(-1, 3)
        self.verts = self._get(me.loop_triangles, "vertices", nt * 3, np.int32).reshape(-1, 3)
        self.mat = self._get(me.loop_triangles, "material_index", nt, np.int32)
        self.poly = self._get(me.loop_triangles, "polygon_index", nt, np.int32)
        co = self._get(me.vertices, "co", len(me.vertices) * 3, np.float64).reshape(-1, 3)
        m = np.array(obj.matrix_world)
        self.co = co @ m[:3, :3].T + m[:3, 3]
        self.scale = tuple(obj.matrix_world.to_scale())
        layer = me.uv_layers.active
        self.uv = (self._get(layer.data, "uv", len(me.loops) * 2, np.float64).reshape(-1, 2)
                   if layer else None)
        self.materials = [m.name if m else "" for m in me.materials]
        p = self.co[self.verts]
        self.p = p
        cross = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        self.area = 0.5 * np.linalg.norm(cross, axis=1)
        self.normal = cross / np.maximum(2 * self.area, 1e-30)[:, None]

    @staticmethod
    def _get(collection, attr, size, dtype):
        out = np.empty(size, dtype)
        collection.foreach_get(attr, out)
        return out

    def material_index(self, name):
        return self.materials.index(name) if name in self.materials else -1
