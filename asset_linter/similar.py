"""Materials so alike that one could stand in for the other.

Two materials count as alike when their shaders are built the same (the same nodes feeding the output,
wired the same way, with the same settings), they use the same images, and every value typed into an input
differs by no more than a glance would tell: colors within ~3% (compared as displayed), other numbers
within 0.05 or 5%. Nodes that feed nothing don't count, and a packed image (as glTF imports bring them) is
told by its contents, so two imports of the same texture match. Then, rather than adding one more material to the convention, the objects can use the existing one:
reuse() swaps it into every slot, and the near copy is left without users.
"""

import zlib
from typing import NamedTuple

import bpy

from . import scanner

COLOR_TOLERANCE = 0.03  # per channel, in display (sRGB-like) space
VALUE_TOLERANCE = 0.05  # absolute, or relative for values above 1 (IOR, emission strength)
_SKIPPED_NODES = {'FRAME', 'REROUTE'}
_NODE_SETTINGS = ("blend_type", "operation", "data_type", "interpolation", "projection", "extension",
                  "distribution", "subsurface_method", "space", "clamp", "use_clamp")


class Print(NamedTuple):
    shape: tuple  # what must match exactly
    values: tuple  # ((kind, value), ...) compared within tolerance, in the order the shape lists them


_packed_keys = {}  # image pointer -> (packed size, key): hashing a big texture once per change is enough


def _image_key(image):
    packed = image.packed_file
    if packed is not None:
        cached = _packed_keys.get(image.as_pointer())
        if cached is None or cached[0] != packed.size:
            cached = (packed.size, f"packed:{packed.size}:{zlib.crc32(packed.data):08x}")
            _packed_keys[image.as_pointer()] = cached
        return cached[1]
    if image.filepath:
        return bpy.path.abspath(image.filepath, library=image.library).replace("\\", "/").lower()
    return f"{image.name_full}:{tuple(image.size)}"


def _feeding_output(tree):
    """The nodes the active Material Output reads from, directly or through others."""
    outputs = [n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL']
    active = [n for n in outputs if n.is_active_output] or outputs
    if not active:
        return set(tree.nodes)  # nothing renders it: compare everything
    sources = {}
    for link in tree.links:
        if not link.is_muted and link.is_valid:
            sources.setdefault(link.to_node, []).append(link.from_node)
    reached, stack = set(active), list(active)
    while stack:
        for node in sources.get(stack.pop(), ()):
            if node not in reached:
                reached.add(node)
                stack.append(node)
    return reached


def _display(channel):
    return max(channel, 0.0) ** (1 / 2.2)


def _socket_values(socket):
    """[(kind, value)] for an input's typed value: 'c' for a color channel (as displayed), 'v' otherwise."""
    value = getattr(socket, "default_value", None)
    if value is None or isinstance(value, str):
        return []
    try:
        items = list(value)
    except TypeError:
        return [("v", float(value))]
    if socket.type == 'RGBA':
        return [("c", _display(v)) for v in items[:3]] + [("v", float(v)) for v in items[3:]]
    return [("v", float(v)) for v in items]


def fingerprint(material):
    """The material's Print, or None when it has nothing to compare (a grease pencil material)."""
    if getattr(material, "is_grease_pencil", False):
        return None
    settings = tuple(str(getattr(material, name, "")) for name in
                     ("surface_render_method", "blend_method", "use_backface_culling"))
    tree = material.node_tree if getattr(material, "use_nodes", True) else None  # always nodes from 5.0
    if tree is None:
        values = [("c", _display(v)) for v in material.diffuse_color[:3]]
        values += [("v", material.diffuse_color[3]), ("v", material.metallic), ("v", material.roughness)]
        return Print(("plain", settings), tuple(values))
    feeding = _feeding_output(tree)
    nodes = sorted((n for n in feeding if n.type not in _SKIPPED_NODES), key=lambda n: (n.bl_idname, n.name))
    index = {node.name: i for i, node in enumerate(nodes)}
    shape, values = [], []
    for node in nodes:
        node_settings = tuple(str(getattr(node, name)) for name in _NODE_SETTINGS if hasattr(node, name))
        image = getattr(node, "image", None) if node.type in scanner.IMAGE_NODE_TYPES else None
        group = node.node_tree.name_full if node.type == 'GROUP' and node.node_tree else ""
        typed = []
        for socket in node.inputs:
            if socket.is_linked or not socket.enabled:
                continue
            found = _socket_values(socket)
            if found:
                typed.append((socket.identifier, len(found)))
                values.extend(found)
        if node.type == 'VALTORGB':  # Color Ramp stops
            for element in node.color_ramp.elements:
                values.append(("v", element.position))
                values.extend(("c", _display(v)) for v in element.color[:3])
            typed.append(("ramp", len(node.color_ramp.elements)))
        if node.type == 'VALUE':
            values.append(("v", node.outputs[0].default_value))
        shape.append((node.bl_idname, node_settings, image and _image_key(image), group, tuple(typed)))
    links = sorted((index.get(link.from_node.name, -1), link.from_socket.identifier,
                    index.get(link.to_node.name, -1), link.to_socket.identifier)
                   for link in tree.links if not link.is_muted and link.is_valid and link.to_node in feeding)
    return Print(("nodes", settings, tuple(shape), tuple(links)), tuple(values))


def difference(a, b):
    """How far apart two prints are, as a share of the tolerance (≤ 1 is alike); None when built apart."""
    if a is None or b is None or a.shape != b.shape or len(a.values) != len(b.values):
        return None
    worst = 0.0
    for (kind, x), (_kind, y) in zip(a.values, b.values):
        if kind == "c":
            limit = COLOR_TOLERANCE
        else:
            limit = max(VALUE_TOLERANCE, VALUE_TOLERANCE * max(abs(x), abs(y)))
        worst = max(worst, abs(x - y) / limit)
    return worst


def users(material):
    """Objects with the material in a slot."""
    return [o for o in bpy.data.objects if any(slot.material == material for slot in o.material_slots)]


def _candidates(material):
    """Local materials on some object (or kept with a fake user), other than this one."""
    used = {slot.material for obj in bpy.data.objects for slot in obj.material_slots if slot.material}
    return [m for m in bpy.data.materials
            if m != material and m.library is None and (m in used or m.use_fake_user)
            and not getattr(m, "is_grease_pencil", False)]


def alike(material, prints=None, prefer=None):
    """[(other, difference)] of the materials that could stand in for this one: those `prefer` accepts
    (names that follow the convention) first, then the closest. `prints` caches fingerprints across calls."""
    prints = {} if prints is None else prints

    def print_of(m):
        key = m.as_pointer()
        if key not in prints:
            prints[key] = fingerprint(m)
        return prints[key]

    own = print_of(material)
    if own is None:
        return []
    found = []
    for other in _candidates(material):
        diff = difference(own, print_of(other))
        if diff is not None and diff <= 1.0:
            found.append((other, diff))
    found.sort(key=lambda pair: (prefer is not None and not prefer(pair[0]), round(pair[1], 3),
                                 pair[0].name.lower()))
    return found


def reuse(material, target):
    """Put `target` in every slot that holds `material`, then remove `material` when nothing else uses it.
    Returns how many objects changed."""
    if material == target or target is None:
        return 0
    holders = users(material)  # before the swap: instances share their mesh's slots
    for obj in holders:
        for slot in obj.material_slots:
            if slot.material == material:
                slot.material = target
    # The sheet's own rows point at it too, so ask the objects rather than material.users.
    if not material.use_fake_user and not users(material):
        bpy.data.materials.remove(material)
    return len(holders)


def following(material, s):
    """The file's materials, other than this one, whose names follow the convention: the ones it could use
    instead, chosen by hand. By name."""
    from . import naming  # naming reads the shader through scanner, which this module imports

    found = [m for m in bpy.data.materials
             if m != material and not getattr(m, "is_grease_pencil", False) and naming.material_follows(m, s)]
    return sorted(found, key=lambda m: m.name.lower())
