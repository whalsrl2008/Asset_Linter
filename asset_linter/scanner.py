"""Collects objects, materials and shader textures into the linter sheet."""

import bpy

from . import front, hierarchy, isolate, normals, origin

IMAGE_NODE_TYPES = {'TEX_IMAGE', 'TEX_ENVIRONMENT'}
IMAGE_TYPES = {'IMAGE', 'MULTILAYER', 'UV_TEST'}

PRINCIPLED_ROLES = {
    "Base Color": 'BASE_COLOR',
    "Normal": 'NORMAL',
    "Coat Normal": 'NORMAL',
    "Roughness": 'ROUGHNESS',
    "Metallic": 'METALLIC',
    "Specular IOR Level": 'SPECULAR',
    "Specular": 'SPECULAR',
    "Emission Color": 'EMISSION',
    "Emission": 'EMISSION',
    "Alpha": 'ALPHA',
    "Subsurface Weight": 'SUBSURFACE',
    "Subsurface Radius": 'SUBSURFACE',
    "Subsurface Scale": 'SUBSURFACE',
    "Coat Weight": 'COAT',
    "Coat Roughness": 'COAT',
    "Coat Tint": 'COAT',
    "Transmission Weight": 'TRANSMISSION',
}


def _role_at(node, socket):
    """Role for a texture reaching this input, "" for a dead end, None to keep walking."""
    kind = node.type
    if kind == 'BSDF_PRINCIPLED':
        return PRINCIPLED_ROLES.get(socket.name, "")
    if kind == 'NORMAL_MAP':
        return 'NORMAL'
    if kind == 'BUMP':
        return 'HEIGHT' if socket.name == "Height" else 'NORMAL'
    if kind == 'DISPLACEMENT':
        return 'HEIGHT'
    if kind == 'EMISSION':
        return 'EMISSION' if socket.name == "Color" else ""
    if kind == 'OUTPUT_MATERIAL':
        return 'HEIGHT' if socket.name == "Displacement" else ""
    if kind.startswith('BSDF_'):
        return 'BASE_COLOR' if socket.name == "Color" else ""
    return None


def _roles_downstream(socket, max_depth=12):
    roles = set()
    seen = set()
    stack = [(socket, 0)]
    while stack:
        current, depth = stack.pop()
        for link in current.links:
            if link.is_muted or not link.is_valid:
                continue
            key = (link.to_node.name, link.to_socket.identifier)
            if key in seen:
                continue
            seen.add(key)
            role = _role_at(link.to_node, link.to_socket)
            if role:
                roles.add(role)
            elif role is None and depth < max_depth:
                stack.extend((out, depth + 1) for out in link.to_node.outputs if out.is_linked)
    return roles


_CHANNELS = {"Red": 0, "R": 0, "Green": 1, "G": 1, "Blue": 2, "B": 2}


def packed_order(image_node):
    """'ORM' or 'MRA' from which channel of a packed image feeds Metallic, or None when it can't be told."""
    output = image_node.outputs.get("Color")
    if output is None:
        return None
    for link in output.links:
        split = link.to_node
        if split.type not in {'SEPARATE_COLOR', 'SEPRGB'}:
            continue
        for socket in split.outputs:
            if 'METALLIC' in _roles_downstream(socket):
                channel = _CHANNELS.get(socket.name)
                return {0: 'MRA', 2: 'ORM'}.get(channel)
    return None


def detect_role(image_node):
    # Prefer the Color output: an image feeding Base Color plus its alpha into Alpha is still a color map.
    for output_name in ("Color", "Alpha"):
        output = image_node.outputs.get(output_name)
        if output is None:
            continue
        roles = _roles_downstream(output)
        if roles:
            return 'PACKED' if len(roles) > 1 else roles.pop()
    return 'NONE'


def _group_image_nodes(tree, seen):
    if tree.name in seen:
        return
    seen.add(tree.name)
    for node in tree.nodes:
        if node.type in IMAGE_NODE_TYPES and node.image:
            yield node
        elif node.type == 'GROUP' and node.node_tree:
            yield from _group_image_nodes(node.node_tree, seen)


def iter_textures(material):
    """Yield (top_level_node, image_node, image) for every image in the material's shader."""
    tree = material.node_tree
    if tree is None:
        return
    for node in tree.nodes:
        if node.type in IMAGE_NODE_TYPES and node.image:
            yield node, node, node.image
        elif node.type == 'GROUP' and node.node_tree:
            for inner in _group_image_nodes(node.node_tree, set()):
                yield node, inner, inner.image


def _local(id_block):
    return id_block is not None and id_block.library is None


def scope_objects(context, scope):
    if scope == 'SELECTED':
        return list(context.selected_objects)
    if scope == 'SCENE':
        return list(context.scene.objects)
    return list(bpy.data.objects)


def collect(context, scope):
    objects = sorted((o for o in scope_objects(context, scope) if _local(o)), key=lambda o: o.name.lower())

    if scope == 'FILE':
        materials = list(bpy.data.materials)
    else:
        materials = []
        for obj in objects:
            for slot in obj.material_slots:
                if slot.material and slot.material not in materials:
                    materials.append(slot.material)
    materials = sorted((m for m in materials if _local(m) and not getattr(m, "is_grease_pencil", False)),
                       key=lambda m: m.name.lower())

    textures = {}
    for material in materials:
        for top_node, image_node, image in iter_textures(material):
            if not _local(image) or image.type not in IMAGE_TYPES:
                continue
            entry = textures.get(image.name)
            if entry is None:
                entry = textures[image.name] = {
                    "image": image, "mat": material, "node": top_node.name, "role": 'NONE', "used_in": [],
                }
            if material.name not in entry["used_in"]:
                entry["used_in"].append(material.name)
            if entry["role"] == 'NONE':
                entry["role"] = detect_role(image_node)

    return objects, materials, sorted(textures.values(), key=lambda t: t["image"].name.lower())


def scan(context, state):
    # Isolate's ghost slots would hide the real materials from the scan.
    from . import hide_done  # it reads the rows through rules, which needs this module
    with hide_done.suspended(context), isolate.suspended(context):
        return _scan(context, state)


def _instance_key(obj):
    return f"{type(obj.data).__name__}:{obj.data.name}" if obj.data is not None else ""


def _add_placement(context, state, objects):
    """Hierarchy rows: every wall, every floor plane, then every object that could stand on one."""
    s = context.scene.asset_linter_conv
    # Walls are listed for their ifc_class only; they stay out of the spaces.
    for wall in origin.walls(s, objects):
        item = state.items.add()
        item.kind = 'PLACE'
        item.obj = wall
        item.is_wall = True
    if not hierarchy.patterns(s):
        return
    floor_planes = hierarchy.planes(objects, s)
    if not floor_planes:
        return  # nothing to group on; listing every object would only be noise
    rows = []
    for obj in objects:
        if not hierarchy.is_candidate(obj, s):
            continue
        plane = None if hierarchy.origin_outside(obj) else hierarchy.plane_below(obj, floor_planes)
        rows.append((obj, plane))
    for plane in floor_planes:
        item = state.items.add()
        item.kind = 'PLACE'
        item.obj = plane
        item.is_plane = True
        item.used_in = plane.name
        item.members = sum(1 for _obj, on in rows if on == plane)
    for obj, plane in rows:
        item = state.items.add()
        item.kind = 'PLACE'
        item.obj = obj
        item.used_in = plane.name if plane else ""


def _scan(context, state):
    objects, materials, textures = collect(context, state.scope)
    state.items.clear()
    shared = {}
    for obj in objects:
        key = _instance_key(obj)
        if key:
            shared[key] = shared.get(key, 0) + 1
    s = context.scene.asset_linter_conv
    # Scale and origin rows come first and their number only changes with the objects, so fixing one and
    # scanning again keeps the active row in place.
    for obj in objects:
        item = state.items.add()
        item.kind = 'SCALE'
        item.obj = obj
        item.instance_key = _instance_key(obj)
        item.instances = shared.get(item.instance_key, 1)
    for obj in objects:
        if normals.applies(obj):
            item = state.items.add()
            item.kind = 'NORMALS'
            item.obj = obj
            item.instance_key = _instance_key(obj)
            item.instances = shared.get(item.instance_key, 1)
    for obj in objects:
        if hierarchy.is_model(obj, s):
            item = state.items.add()
            item.kind = 'ORIGIN'
            item.obj = obj
            item.instance_key = _instance_key(obj)
            item.instances = shared.get(item.instance_key, 1)
    _add_placement(context, state, objects)
    for obj in objects:
        if front.applies(obj, s):
            item = state.items.add()
            item.kind = 'FRONT'
            item.obj = obj
            item.instance_key = _instance_key(obj)
            item.instances = shared.get(item.instance_key, 1)
    for obj in objects:
        item = state.items.add()
        item.kind = 'OBJECT'
        item.obj = obj
        item.used_in = obj.type.title()
        item.instance_key = _instance_key(obj)
        item.instances = shared.get(item.instance_key, 1)
    users = {material.name: ", ".join(o.name for o in objects
                                      if any(slot.material == material for slot in o.material_slots))
             for material in materials}
    from . import naming, similar  # they read the shader through this module
    prints = {}
    s = context.scene.asset_linter_conv
    for material in materials:
        item = state.items.add()
        item.kind = 'MATERIAL'
        item.mat = material
        item.used_in = users[material.name]
        alike = similar.alike(material, prints, prefer=lambda m: naming.material_follows(m, s))
        item.similar = alike[0][0].name if alike else ""
    for texture in textures:
        item = state.items.add()
        item.kind = 'TEXTURE'
        item.image = texture["image"]
        item.mat = texture["mat"]
        item.node_name = texture["node"]
        item.role = texture["role"]
        item.used_in = ", ".join(texture["used_in"])
    # Step 3: the same materials again, checked for export readiness instead of naming.
    for material in materials:
        item = state.items.add()
        item.kind = 'FLATTEN'
        item.mat = material
        item.used_in = users[material.name]
    return len(objects), len(materials), len(textures)
