"""Pre-export check: does a material's shader survive USD / USDZ export unchanged?

Blender's USD exporter writes a UsdPreviewSurface from the Principled BSDF. For each input it only
follows Image Texture nodes, plus a few nodes it knows how to translate. Any other node between the
image and the BSDF is skipped without a warning: the raw image (or the input's default value) is
written instead, so color adjustments, math and procedural textures are silently lost.

Verified against Blender 5.1's exporter by exporting each setup and reading the USD back.
"""

from typing import NamedTuple

from . import conventions as cv

# Principled BSDF inputs that become UsdPreviewSurface inputs. Everything else is not exported.
EXPORTED_INPUTS = {
    "Base Color", "Roughness", "Metallic", "Normal", "Alpha", "IOR",
    "Coat Weight", "Coat Roughness", "Specular IOR Level", "Emission Color",
}

# Nodes the exporter translates (Mapping becomes UsdTransform2d) or simply passes through.
_PASSTHROUGH = {'REROUTE', 'NORMAL_MAP', 'SEPARATE_COLOR', 'SEPRGB'}
_VECTOR_OK = {'REROUTE', 'MAPPING', 'UVMAP', 'TEX_COORD'}
_IMAGE = 'TEX_IMAGE'

# Nodes whose output depends only on their inputs. A chain of these over textures read through the
# same UVs can be baked on a flat 0-1 plane and gives the same image the object would show
# (verified: identical to 0/255 for images, moving the plane changes nothing).
BAKEABLE = {
    'HUE_SAT', 'BRIGHTCONTRAST', 'GAMMA', 'INVERT', 'CURVE_RGB', 'VALTORGB', 'RGBTOBW', 'MAP_RANGE',
    'MATH', 'CLAMP', 'MIX', 'MIX_RGB', 'CURVE_FLOAT', 'SEPARATE_COLOR', 'SEPRGB', 'COMBINE_COLOR',
    'COMBRGB', 'RGB', 'VALUE', 'REROUTE',
}
# Procedural textures can be baked on the plane only when driven by UV coordinates; with an empty
# Vector input they use Generated coordinates, which only an object UV bake can reproduce.
PROCEDURAL = {
    'TEX_NOISE', 'TEX_VORONOI', 'TEX_WAVE', 'TEX_MAGIC', 'TEX_GRADIENT', 'TEX_CHECKER', 'TEX_BRICK',
    'TEX_WHITE_NOISE', 'TEX_GABOR',
}
PROCEDURAL_SIZE = 2048
_COLOR_INPUTS = {"Base Color", "Emission Color"}

_MAX_DEPTH = 32


class BakePlan(NamedTuple):
    """How to replace one BSDF input's chain with a single baked image (names, so it works on a copy)."""
    input_name: str
    socket: tuple       # (node name, input identifier) the baked image plugs into
    leaves: tuple       # names of the texture nodes the chain starts from
    vector: tuple       # (node name, output identifier) that fed the textures' Vector, or () for plain UV
    width: int
    height: int
    colorspace: str     # 'sRGB' for color inputs, 'Non-Color' for data
    role: str           # texture usage, for naming the baked image


class Issue(NamedTuple):
    severity: str
    message: str
    node_name: str  # node to show in the Shader Editor, "" if none
    bake: BakePlan = None  # set when baking on export fixes this issue


def _label(node):
    return node.label or node.bl_label


def _source(socket):
    """The node feeding this input, skipping muted links."""
    for link in socket.links:
        if link.is_valid and not link.is_muted:
            return link.from_node
    return None


def _upstream(node, sockets=None):
    for socket in sockets if sockets is not None else node.inputs:
        if socket.is_linked:
            source = _source(socket)
            if source is not None:
                yield source


def _vector_issues(image_node):
    """Nodes driving the image's texture coordinates that the exporter cannot translate."""
    bad = []
    stack = [(source, 0) for source in _upstream(image_node, [image_node.inputs["Vector"]])]
    seen = set()
    while stack:
        node, depth = stack.pop()
        if node.name in seen or depth > _MAX_DEPTH:
            continue
        seen.add(node.name)
        if node.type in _VECTOR_OK:
            stack.extend((source, depth + 1) for source in _upstream(node))
        else:
            bad.append(node)
    return bad


def _trace(socket):
    """Nodes between this BSDF input and its textures that the exporter drops."""
    bad = []
    stack = [(node, 0) for node in _upstream(None, [socket])]
    seen = set()
    while stack:
        node, depth = stack.pop()
        if node.name in seen or depth > _MAX_DEPTH:
            continue
        seen.add(node.name)
        if node.type == _IMAGE:
            bad.extend(_vector_issues(node))
        elif node.type in _PASSTHROUGH and getattr(node, "mode", 'RGB') == 'RGB':  # HSV/HSL separate is not
            stack.extend((source, depth + 1) for source in _upstream(node))
        else:
            bad.append(node)
            # Keep walking so one message names every dropped node in the chain. A procedural
            # texture's coordinates are judged by _plan, not listed as dropped nodes.
            inputs = [s for s in node.inputs if not (node.type in PROCEDURAL and s.identifier == "Vector")]
            stack.extend((source, depth + 1) for source in _upstream(node, inputs))
    return bad


def _link_from(socket):
    for link in socket.links:
        if link.is_valid and not link.is_muted:
            return link
    return None


def _bake_point(socket):
    """Walk past nodes the exporter keeps (reroute, Normal Map, RGB Separate Color) to the input
    where the dropped part of the chain starts. The baked image plugs in there, so a Normal Map or
    channel split after it still exports."""
    via_passthrough = False
    while True:
        link = _link_from(socket)
        if link is None:
            return socket, via_passthrough
        node = link.from_node
        if node.type == 'REROUTE':
            socket = node.inputs[0]
        elif node.type == 'NORMAL_MAP':
            socket, via_passthrough = node.inputs["Color"], True
        elif node.type in {'SEPARATE_COLOR', 'SEPRGB'} and getattr(node, "mode", 'RGB') == 'RGB':
            socket, via_passthrough = node.inputs[0], True
        else:
            return socket, via_passthrough


def _texture_coordinates(node):
    """(signature, vector source) for a texture's Vector input, or (None, reason) if not UV based."""
    socket = node.inputs.get("Vector")
    link = _link_from(socket) if socket is not None else None
    if link is None:
        if node.type == _IMAGE:
            return ("UV",), ()
        return None, "uses Generated coordinates, needs an object UV bake (not supported yet)"
    source = (link.from_node.name, link.from_socket.identifier)
    path = []
    while True:
        current = link.from_node
        if current.type == 'TEX_COORD':
            if link.from_socket.identifier != "UV":
                return None, (f"uses {link.from_socket.name} coordinates, "
                              "needs an object UV bake (not supported yet)")
            return tuple(path) + ("UV",), source
        if current.type == 'UVMAP':
            return tuple(path) + ("UVMAP", current.uv_map), source
        if current.type == 'REROUTE':
            link = _link_from(current.inputs[0])
        elif current.type == 'MAPPING':
            if any(s.is_linked for s in current.inputs if s.identifier != "Vector"):
                return None, f"{_label(current)} has linked inputs"
            path.append(current.name)
            link = _link_from(current.inputs["Vector"])
        else:
            return None, f"coordinates come from {_label(current)}"
        if link is None:
            return None, "texture coordinates are not connected to a UV"


def _plan(input_name, socket):
    """BakePlan for this BSDF input, or (None, reason) when a plane bake cannot reproduce it."""
    point, via_passthrough = _bake_point(socket)
    leaves, signature, vector = [], None, ()
    width = height = 0
    stack, seen = [point], set()
    while stack:
        current = stack.pop()
        for source in _upstream(None, [current]):
            if source.name in seen:
                continue
            seen.add(source.name)
            if source.type == _IMAGE:
                image = source.image
                if image is None or image.source == 'TILED' or image.source in {'SEQUENCE', 'MOVIE'}:
                    return None, f"{_label(source)} has no single image to bake"
                if source.projection != 'FLAT':
                    return None, f"{_label(source)} uses {source.projection.title()} projection"
                width, height = max(width, image.size[0]), max(height, image.size[1])
            elif source.type in PROCEDURAL:
                width, height = max(width, PROCEDURAL_SIZE), max(height, PROCEDURAL_SIZE)
            elif source.type in BAKEABLE:
                stack.extend(s for s in source.inputs if s.is_linked)
                continue
            else:
                return None, f"{_label(source)} depends on the object, view or lighting"
            coords, extra = _texture_coordinates(source)
            if coords is None:
                return None, f"{_label(source)} {extra}"
            if signature is not None and coords != signature:
                return None, "textures use different UVs or Mapping"
            signature, vector = coords, extra
            leaves.append(source.name)
            # A procedural texture's other inputs (Scale, Detail ...) must be bakeable too.
            stack.extend(s for s in source.inputs if s.is_linked and s.identifier != "Vector")
    if not leaves:
        width = height = 16  # constants only
    colorspace = 'sRGB' if input_name in _COLOR_INPUTS and not via_passthrough else 'Non-Color'
    role = _ROLES.get(input_name, 'NONE')
    if via_passthrough and input_name != "Normal":
        role = 'PACKED'
    return BakePlan(input_name, (point.node.name, point.identifier), tuple(leaves), vector,
                    max(width, 1), max(height, 1), colorspace, role), ""


_ROLES = {
    "Base Color": 'BASE_COLOR', "Normal": 'NORMAL', "Roughness": 'ROUGHNESS', "Metallic": 'METALLIC',
    "Specular IOR Level": 'SPECULAR', "Emission Color": 'EMISSION', "Alpha": 'ALPHA',
}


def _labels(nodes):
    labels = []
    for node in nodes:
        label = _label(node)
        if label not in labels:
            labels.append(label)
    return ", ".join(labels)


def _input_issue(name, socket, nodes):
    first = nodes[0]
    if len(nodes) == 1 and first.type == 'BUMP':
        return Issue(cv.WARNING, f"{name}: Bump height is exported as a normal map (inaccurate)", first.name)
    plan, reason = _plan(name, socket)
    if plan is not None:
        return Issue(cv.WARNING, f"{name}: {_labels(nodes)} baked into a texture on export", first.name, plan)
    return Issue(cv.WARNING, f"{name}: {_labels(nodes)} dropped on export ({reason})", first.name)


def _find_bsdf(output):
    """(BSDF node, issues) for the shader plugged into the output's Surface."""
    surface = _source(output.inputs["Surface"]) if output.inputs["Surface"].is_linked else None
    while surface is not None and surface.type == 'REROUTE':
        surface = _source(surface.inputs[0])
    if surface is None:
        return None, []
    if surface.type == 'BSDF_PRINCIPLED':
        return surface, []

    issues = []
    if surface.type in {'MIX_SHADER', 'ADD_SHADER'}:
        issues.append(Issue(cv.WARNING, f"{_label(surface)}: only the Principled BSDF is exported", surface.name))
        stack, seen = [surface], set()
        while stack:
            node = stack.pop()
            if node.name in seen:
                continue
            seen.add(node.name)
            if node.type == 'BSDF_PRINCIPLED':
                return node, issues
            stack.extend(_upstream(node))
        return None, issues + [Issue(cv.WARNING, "No Principled BSDF: exported as an approximation", surface.name)]

    issues.append(Issue(cv.WARNING, f"{_label(surface)} is exported as an approximation, use Principled BSDF",
                        surface.name))
    return surface, issues


def check(material):
    """List of Issue for everything the USD exporter would lose or change in this material."""
    tree = material.node_tree
    if tree is None:
        return []
    output = tree.get_output_node('ALL')
    if output is None:
        return []

    bsdf, issues = _find_bsdf(output)
    if bsdf is None:
        return issues

    for socket in bsdf.inputs:
        if not socket.is_linked or socket.type == 'SHADER':
            continue
        if bsdf.type == 'BSDF_PRINCIPLED' and socket.name not in EXPORTED_INPUTS:
            issues.append(Issue(cv.WARNING, f"{socket.name}: input is not exported", bsdf.name))
            continue
        bad = _trace(socket)
        if bad:
            issues.append(_input_issue(socket.name, socket, bad))

    displacement = output.inputs.get("Displacement")
    if displacement is not None and displacement.is_linked:
        issues.append(Issue(cv.WARNING, "Displacement is not exported", output.name))
    return issues
