"""Bake shader chains the USD exporter would drop into images, only for the duration of an export.

For every BSDF input that flatten.check() marks as bakeable, the chain is evaluated with Cycles on a
flat plane whose UVs cover 0-1, at the source image's resolution (2K for procedural textures). An
image plugged into the same input with the same UVs / Mapping then looks the same as the chain.

Nothing is left behind: the export uses copies of the materials holding the baked images, the
objects get their original materials back afterwards, and the copies, images, plane and temporary
PNG files are removed. The baked textures only exist inside the exported USDZ.
"""

import os
import shutil
import tempfile

import bpy

from . import conventions as cv
from . import flatten, matconv, naming


def plans(materials):
    """{material: [BakePlan]} for the materials that have something to bake."""
    result = {}
    for material in materials:
        found = [issue.bake for issue in flatten.check(material) if issue.bake is not None]
        if found:
            result[material] = found
    return result


def _plane(scene):
    mesh = bpy.data.meshes.new("AssetLinter_BakePlane")
    mesh.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
    uv = mesh.uv_layers.new(name="UVMap")
    for loop, coord in zip(uv.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop.uv = coord
    obj = bpy.data.objects.new("AssetLinter_BakePlane", mesh)
    scene.collection.objects.link(obj)
    return obj


def _image_name(material, plan, s, taken):
    if s.material_structure:
        # The texture follows its material: M_Met_Painted_Yel_01_Tex -> T_Met_Painted_Yel_01_BC.
        stem = matconv.stem_of(material.name, naming.CATEGORIES, matconv.types(s))
        code = matconv.MAP_TYPES.get(plan.role, (None,))[0]
        name = f"{matconv.TEXTURE_PREFIX}{stem}_{code}" if stem and code else None
        if name and name not in taken and name not in bpy.data.images:
            return name
    rule = cv.Rule(s.prefix_texture, naming.texture_suffix(s, plan.role), s.texture_case)
    return cv.suggest(material.name, rule, strip_prefixes=[s.prefix_material], fallback="Baked",
                      is_taken=lambda name: name in taken or name in bpy.data.images)


def _bake_material(material, plan):
    """Copy of the material that emits the chain feeding plan.socket, read through plain plane UVs."""
    copy = material.copy()
    tree = copy.node_tree
    node_name, identifier = plan.socket
    target = next(s for s in tree.nodes[node_name].inputs if s.identifier == identifier)
    chain = next(link.from_socket for link in target.links if link.is_valid and not link.is_muted)

    uv = tree.nodes.new("ShaderNodeTexCoord")
    for name in plan.leaves:
        leaf = tree.nodes[name]
        tree.links.new(uv.outputs["UV"], leaf.inputs["Vector"])
        if leaf.type == 'TEX_IMAGE' and tuple(leaf.image.size) == (plan.width, plan.height):
            leaf.interpolation = 'Closest'  # one texel per baked pixel: an exact copy

    for node in tree.nodes:
        if node.type == 'OUTPUT_MATERIAL':
            node.is_active_output = False
    emission = tree.nodes.new("ShaderNodeEmission")
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    output.target = 'ALL'
    tree.links.new(chain, emission.inputs["Color"])
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    output.is_active_output = True
    return copy


def _export_material(material, baked):
    """Copy of the material with each baked chain replaced by its image (Mapping kept)."""
    copy = material.copy()
    tree = copy.node_tree
    for plan, image in baked:
        node_name, identifier = plan.socket
        target = next(s for s in tree.nodes[node_name].inputs if s.identifier == identifier)
        texture = tree.nodes.new("ShaderNodeTexImage")
        texture.image = image
        texture.label = "Baked " + plan.input_name
        if plan.vector:
            source_node, output = plan.vector
            socket = next(s for s in tree.nodes[source_node].outputs if s.identifier == output)
            tree.links.new(socket, texture.inputs["Vector"])
        tree.links.new(texture.outputs["Color"], target)
    return copy


class BakedExport:
    """Context manager: bakes on enter, swaps the export objects to baked copies, undoes it all on exit."""

    def __init__(self, context, objects):
        self.context = context
        self.objects = objects
        self.created_materials = []
        self.created_images = []
        self.swapped = []  # (object, slot index, original material)
        self.tempdir = None
        self.count = 0

    def __enter__(self):
        try:
            return self._prepare()
        except Exception:
            self.__exit__(None, None, None)  # __exit__ is not called when __enter__ raises
            raise

    def _prepare(self):
        context = self.context
        scene = context.scene
        materials = []
        for obj in self.objects:
            for slot in obj.material_slots:
                if slot.material and slot.material not in materials:
                    materials.append(slot.material)
        todo = plans(materials)
        if not todo:
            return self

        self.tempdir = tempfile.mkdtemp(prefix="asset_linter_bake_")
        view_layer = context.view_layer
        selected = list(context.selected_objects)
        active = view_layer.objects.active
        engine, samples = scene.render.engine, None
        if context.mode != 'OBJECT' and active is not None:
            bpy.ops.object.mode_set(mode='OBJECT')
        plane = _plane(scene)
        try:
            scene.render.engine = 'CYCLES'
            samples = scene.cycles.samples
            scene.cycles.samples = 1
            for obj in selected:
                obj.select_set(False)
            plane.select_set(True)
            view_layer.objects.active = plane

            taken = set()
            s = scene.asset_linter_conv
            replacements = {}
            for material, material_plans in todo.items():
                baked = []
                for plan in material_plans:
                    image = self._bake(plane, material, plan, s, taken)
                    baked.append((plan, image))
                replacements[material] = _export_material(material, baked)
                self.created_materials.append(replacements[material])
        finally:
            scene.render.engine = engine
            if samples is not None:
                scene.cycles.samples = samples
            # Restore the selection before removing the plane: right after a removal the view
            # layer can still list the removed object as None.
            plane.select_set(False)
            for obj in selected:
                obj.select_set(True)
            view_layer.objects.active = active
            mesh = plane.data
            bpy.data.objects.remove(plane)
            bpy.data.meshes.remove(mesh)

        for obj in self.objects:
            for index, slot in enumerate(obj.material_slots):
                replacement = replacements.get(slot.material)
                if replacement is not None:
                    self.swapped.append((obj, index, slot.material))
                    slot.material = replacement
        return self

    def _bake(self, plane, material, plan, s, taken):
        name = _image_name(material, plan, s, taken)
        taken.add(name)
        image = bpy.data.images.new(name, plan.width, plan.height, alpha=False)
        image.colorspace_settings.name = plan.colorspace
        self.created_images.append(image)

        bake_material = _bake_material(material, plan)
        try:
            plane.data.materials.clear()
            plane.data.materials.append(bake_material)
            target = bake_material.node_tree.nodes.new("ShaderNodeTexImage")
            target.image = image
            bake_material.node_tree.nodes.active = target
            bpy.ops.object.bake(type='EMIT', margin=0, use_clear=True, target='IMAGE_TEXTURES',
                                use_selected_to_active=False)
        finally:
            plane.data.materials.clear()
            bpy.data.materials.remove(bake_material)

        # The exporter packs images from their files, so save the bake next to nothing else.
        image.filepath_raw = os.path.join(self.tempdir, name + ".png")
        image.file_format = 'PNG'
        image.save()
        self.count += 1
        return image

    def __exit__(self, *exc):
        for obj, index, original in reversed(self.swapped):
            try:
                obj.material_slots[index].material = original
            except (ReferenceError, IndexError):
                pass
        for material in self.created_materials:
            bpy.data.materials.remove(material)
        for image in self.created_images:
            bpy.data.images.remove(image)
        if self.tempdir:
            shutil.rmtree(self.tempdir, ignore_errors=True)
        return False
