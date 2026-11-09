"""Builds examples/sample_assets.blend, a scene with good and bad names for trying the linter.

Run with:  Blender -b --factory-startup --python examples/make_sample.py
"""

import math
import os

import bpy

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample_assets.blend")

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.world = bpy.data.worlds.new("World")


def image(name, color):
    img = bpy.data.images.new(name, 64, 64)
    img.generated_color = color
    return img


def material(name, textures=()):
    """textures: (image, target) with target a Principled input name, 'NORMAL', 'HEIGHT' or 'PACKED'."""
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    output = tree.nodes["Material Output"]
    for row, (img, target) in enumerate(textures):
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = img
        node.location = (-700, 300 - row * 300)
        if target == 'NORMAL':
            helper = tree.nodes.new("ShaderNodeNormalMap")
            helper.location = (-350, 300 - row * 300)
            tree.links.new(node.outputs["Color"], helper.inputs["Color"])
            tree.links.new(helper.outputs["Normal"], bsdf.inputs["Normal"])
        elif target == 'HEIGHT':
            helper = tree.nodes.new("ShaderNodeDisplacement")
            helper.location = (-350, 300 - row * 300)
            tree.links.new(node.outputs["Color"], helper.inputs["Height"])
            tree.links.new(helper.outputs["Displacement"], output.inputs["Displacement"])
        elif target == 'PACKED':
            helper = tree.nodes.new("ShaderNodeSeparateColor")
            helper.location = (-350, 300 - row * 300)
            tree.links.new(node.outputs["Color"], helper.inputs["Color"])
            tree.links.new(helper.outputs[1], bsdf.inputs["Roughness"])
            tree.links.new(helper.outputs[2], bsdf.inputs["Metallic"])
        else:
            tree.links.new(node.outputs["Color"], bsdf.inputs[target])
            if target == "Base Color":
                mat.diffuse_color = img.generated_color
    return mat


def mesh(name, primitive, location, mat=None, **kwargs):
    primitive(location=location, **kwargs)
    obj = bpy.context.active_object
    obj.name = name
    if mat:
        obj.data.materials.append(mat)
    return obj


# Textures ---------------------------------------------------------------
t_wood_d = image("T_Wood_D", (0.45, 0.28, 0.12, 1))       # OK
wood_nor = image("wood_nor_4k.png", (0.5, 0.5, 1, 1))      # extension + no prefix -> T_Wood_N
fabric_diff = image("Fabric Diffuse.jpg", (0.7, 0.1, 0.1, 1))  # space + extension -> T_Fabric_D
fabric_rough = image("rough", (0.6, 0.6, 0.6, 1))          # role from Roughness input -> T_Rough_R
metal_orm = image("ORM_metal", (0.3, 0.8, 0.9, 1))         # packed into Roughness + Metallic -> _ORM
t_metal_n = image("T_Metal_N", (0.5, 0.5, 1, 1))           # OK
brick_disp = image("brick_disp.png", (0.5, 0.5, 0.5, 1))   # height via Displacement -> T_Brick_H
brick_col = image("T_Brick_Normal", (0.6, 0.25, 0.2, 1))   # wrong suffix: used as Base Color

# Materials --------------------------------------------------------------
m_wood = material("M_Wood", [(t_wood_d, "Base Color"), (wood_nor, 'NORMAL')])        # OK name
fabric = material("fabric red", [(fabric_diff, "Base Color"), (fabric_rough, "Roughness")])
metal = material("M_metal", [(metal_orm, 'PACKED'), (t_metal_n, 'NORMAL')])          # case
brick = material("Material.001", [(brick_col, "Base Color"), (brick_disp, 'HEIGHT')])
glass = material("유리")                                                             # Korean
glass.diffuse_color = (0.6, 0.9, 1.0, 0.4)

# Objects ----------------------------------------------------------------
ops = bpy.ops.mesh
mesh("SM_Chair", ops.primitive_cube_add, (0, 0, 0.5), m_wood, size=1)               # OK
mesh("sm_table.001", ops.primitive_cube_add, (3, 0, 0.4), m_wood, size=1.4)
mesh("의자", ops.primitive_cube_add, (-3, 0, 0.5), fabric, size=1)
mesh("Lamp Shade", ops.primitive_cone_add, (0, 3, 1), fabric)
mesh("SM_bookShelf", ops.primitive_cube_add, (3, 3, 1), brick, size=2)
mesh("Cube", ops.primitive_cube_add, (-3, 3, 0.5), metal, size=1)
mesh("SM_Window", ops.primitive_plane_add, (0, -3, 1), glass, rotation=(math.pi / 2, 0, 0))
mesh("SM_Pillar", ops.primitive_cylinder_add, (-3, -3, 1.5), brick, depth=3, radius=0.3)  # OK

bpy.ops.object.armature_add(location=(6, 0, 0))
rig = bpy.context.active_object
rig.name = "Rig"
body = mesh("Body", ops.primitive_uv_sphere_add, (6, 0, 1), metal, radius=0.6)
body.modifiers.new("Armature", 'ARMATURE').object = rig
mesh("SK_Robot", ops.primitive_cube_add, (6, 3, 0.5), metal, size=1)               # SK_ without armature

bpy.ops.object.light_add(type='SUN', location=(4, -4, 6))
bpy.context.active_object.name = "Light"
bpy.ops.object.light_add(type='POINT', location=(-2, 2, 3))
bpy.context.active_object.name = "LGT_Fill"                                          # OK
bpy.ops.object.camera_add(location=(10, -10, 7), rotation=(math.radians(63), 0, math.radians(45)))
scene.camera = bpy.context.active_object
bpy.context.active_object.name = "Camera"
bpy.ops.object.empty_add(location=(0, 0, 0))
bpy.context.active_object.name = "root"                                              # case

# Hidden object, to see how focusing reports it
hidden = mesh("SM_HiddenProp", ops.primitive_cube_add, (-6, 0, 0.5), m_wood, size=0.5)
hidden.hide_set(True)

bpy.ops.object.select_all(action='DESELECT')
scene.render.engine = 'BLENDER_EEVEE_NEXT' if bpy.app.version < (5, 0, 0) else 'BLENDER_EEVEE'
bpy.ops.wm.save_as_mainfile(filepath=OUT)
print("Saved", OUT)
