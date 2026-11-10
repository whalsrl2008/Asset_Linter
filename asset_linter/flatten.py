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

_MAX_DEPTH = 32


class Issue(NamedTuple):
    severity: str
    message: str
    node_name: str  # node to show in the Shader Editor, "" if none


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
            # Keep walking so one message names every dropped node in the chain.
            stack.extend((source, depth + 1) for source in _upstream(node))
    return bad


def _input_issue(name, nodes):
    first = nodes[0]
    if len(nodes) == 1 and first.type == 'BUMP':
        return Issue(cv.ERROR, f"{name}: Bump height is exported as a normal map", first.name)
    labels = []
    for node in nodes:
        label = _label(node)
        if label not in labels:
            labels.append(label)
    return Issue(cv.ERROR, f"{name}: {', '.join(labels)} not exported", first.name)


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
        return None, issues + [Issue(cv.ERROR, "No Principled BSDF to export", surface.name)]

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
            issues.append(_input_issue(socket.name, bad))

    displacement = output.inputs.get("Displacement")
    if displacement is not None and displacement.is_linked:
        issues.append(Issue(cv.WARNING, "Displacement is not exported", output.name))
    return issues
