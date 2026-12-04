"""Run with:  Blender -b --factory-startup --python tests/run_tests.py"""

import os
import sys
import traceback

import bpy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asset_linter  # noqa: E402
from asset_linter import conventions as cv  # noqa: E402
from asset_linter import naming, rules, steps  # noqa: E402


def test_conventions():
    general = cv.General()
    rule = cv.Rule("SM_", "", 'PASCAL')
    assert cv.check("SM_WoodenChair_01", rule, general) == []
    assert any("prefix" in m for _, m in cv.check("WoodenChair", rule, general))
    assert any("Non-ASCII" in m for _, m in cv.check("SM_의자", rule, general))
    assert any("'.001'" in m for _, m in cv.check("SM_Chair.001", rule, general))
    assert cv.suggest("sm_wooden chair.001", rule, strip_prefixes=["SM_"]) == "SM_WoodenChair"
    assert cv.suggest("Chair", rule, is_taken=lambda n: n == "SM_Chair") == "SM_Chair_01"

    tex = cv.Rule("T_", "_N", 'PASCAL', suffix_label="Normal")
    assert cv.suggest("wood_floor_nor_gl_4k.png", tex, drop_words=naming.TEXTURE_WORDS) == "T_WoodFloor_N"
    assert cv.suggest("Wood", cv.Rule("t_", "", 'SNAKE')) == "t_wood"
    orm = cv.Rule("T_", "_ORM", 'PASCAL')
    assert cv.suggest("ORM_metal", orm, drop_words=naming.TEXTURE_WORDS) == "T_Metal_ORM"


def _image(name):
    image = bpy.data.images.new(name, 8, 8)
    return image


def _legacy_names():
    """The tests written for one prefix per IFC class (FUR_, LT_ ...) and the SLB_ / WAL_ patterns."""
    s = bpy.context.scene.asset_linter_conv
    s.object_categories = False
    s.material_structure = False
    s.floor_pattern, s.wall_pattern = "SLB_*", "WAL_*"


def build_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _legacy_names()
    scene = bpy.context.scene

    def mesh_object(name):
        obj = bpy.data.objects.new(name, bpy.data.meshes.new(name + "_mesh"))
        scene.collection.objects.link(obj)
        return obj

    good = mesh_object("SM_Chair")
    mesh_object("의자")
    mesh_object("sm_table.001")
    arm = bpy.data.objects.new("Rig", bpy.data.armatures.new("Rig"))
    scene.collection.objects.link(arm)
    body = mesh_object("Body")
    body.modifiers.new("Armature", 'ARMATURE').object = arm

    mat = bpy.data.materials.new("Material.001")
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]

    color = tree.nodes.new("ShaderNodeTexImage")
    color.image = _image("wood_diff_4k.png")
    tree.links.new(color.outputs["Color"], bsdf.inputs["Base Color"])
    tree.links.new(color.outputs["Alpha"], bsdf.inputs["Alpha"])

    normal = tree.nodes.new("ShaderNodeTexImage")
    normal.image = _image("wood nor")
    normal_map = tree.nodes.new("ShaderNodeNormalMap")
    tree.links.new(normal.outputs["Color"], normal_map.inputs["Color"])
    tree.links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])

    packed = tree.nodes.new("ShaderNodeTexImage")
    packed.image = _image("WoodMask")
    separate = tree.nodes.new("ShaderNodeSeparateColor")
    tree.links.new(packed.outputs["Color"], separate.inputs["Color"])
    tree.links.new(separate.outputs[1], bsdf.inputs["Roughness"])
    tree.links.new(separate.outputs[2], bsdf.inputs["Metallic"])

    good.data.materials.append(mat)
    good_mat = bpy.data.materials.new("M_Clean")
    body.data.materials.append(good_mat)


def dump(state, s, title):
    print(f"\n--- {title} ---")
    for item in state.items:
        ev = rules.evaluate(item, s)
        issues = "; ".join(m for _, m in ev.issues) or "-"
        role = f" [{item.role}]" if item.kind == 'TEXTURE' else ""
        print(f"{item.kind:<9} {item.target.name:<22}{role:<14} {ev.status:<8} {issues:<60} -> {ev.suggestion}")


def test_blender():
    build_scene()
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv

    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    dump(state, s, "before")
    kinds = [i.kind for i in state.items]
    assert kinds.count('OBJECT') == 5 and kinds.count('MATERIAL') == 2 and kinds.count('TEXTURE') == 3
    assert kinds.count('FLATTEN') == 2
    roles = {i.image.name: i.role for i in state.items if i.kind == 'TEXTURE'}
    assert roles == {"wood_diff_4k.png": 'BASE_COLOR', "wood nor": 'NORMAL', "WoodMask": 'PACKED'}, roles

    # Scan opens the first step with errors; the sheet only shows that step's items.
    assert state.stage == 'OBJECTS'
    assert {state.items[i].kind for i in rules.visible_indices(state, s)} == {'OBJECT'}
    state.issues_only = True
    assert bpy.ops.asset_linter.step(direction='NEXT') == {'FINISHED'}
    assert state.items[state.active_index].kind == 'OBJECT'
    assert rules.evaluate(state.items[state.active_index], s).status != cv.OK

    for stage in ('OBJECTS', 'MATERIALS'):
        state.stage = stage
        assert state.items[state.active_index].kind in {'OBJECT'} if stage == 'OBJECTS' else {'MATERIAL', 'TEXTURE'}
        assert bpy.ops.asset_linter.apply_suggestion('EXEC_DEFAULT', mode='VISIBLE') == {'FINISHED'}
        assert rules.stage_counts(state, s)[stage][0] == 0, stage
    # Both materials are flat (direct image, Normal Map, Separate Color), so step 3 passes too.
    assert rules.stage_counts(state, s)['EXPORT'] == (0, 0)
    state.issues_only = False
    dump(state, s, "after apply all")
    remaining = [i.target.name for i in state.items if rules.evaluate(i, s).status != cv.OK]
    assert not remaining, remaining
    names = {i.target.name for i in state.items}
    for expected in ("SM_Chair", "SM_Table", "SK_Body", "SKEL_Rig", "M_Material", "M_Clean",
                     "T_Wood_D", "T_Wood_N", "T_Wood_ORM"):
        assert expected in names, (expected, sorted(names))

    path = os.path.join(bpy.app.tempdir, "sheet.csv")
    assert bpy.ops.asset_linter.export_csv(filepath=path) == {'FINISHED'}
    preset = os.path.join(bpy.app.tempdir, "conv.json")
    assert bpy.ops.asset_linter.preset_save(filepath=preset) == {'FINISHED'}
    s.prefix_mesh = "X_"
    assert bpy.ops.asset_linter.preset_load(filepath=preset) == {'FINISHED'}
    assert s.prefix_mesh == "SM_"


def test_export_objects():
    import csv

    bpy.ops.wm.read_factory_settings(use_empty=True)
    _legacy_names()
    scene = bpy.context.scene

    def add(name, ifc_class, parent=None, data=None, location=(0, 0, 0)):
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj["ifc_class"] = ifc_class
        obj.parent = parent
        obj.location = location
        return obj

    prj = add("PRJ_SmartApt", "IfcProject")
    bldg = add("BLDG_101", "IfcBuilding", add("SITE_OOApt", "IfcSite", prj))
    storey = add("LV_12F", "IfcBuildingStorey", bldg, location=(0, 0, 33))
    living = add("SPC_1203_Living", "IfcSpace", add("SPC_1203", "IfcSpace", storey))
    sensor = add("SNS_Living_TH", "IfcSensor", living, location=(1, 2, 1.5))
    sensor["device_id"] = "zigbee:0x01"
    sensor["vendor"] = "Aqara"
    sensor["config"] = [1, 2]  # non-scalar, must not become a column

    # Objects with an ifc_class are checked against that class's prefix.
    bpy.ops.asset_linter.scan()
    state, s = scene.asset_linter, scene.asset_linter_conv
    by_name = {i.target.name: i for i in state.items if i.kind == 'OBJECT'}
    assert rules.evaluate(by_name["SNS_Living_TH"], s).status == cv.OK
    assert rules.evaluate(by_name["LV_12F"], s).status == cv.OK
    sensor.name = "TempSensor"
    assert rules.evaluate(by_name["SNS_Living_TH"], s).suggestion == "SNS_TempSensor"
    sensor.name = "SNS_Living_TH"

    path = os.path.join(bpy.app.tempdir, "objects.csv")
    assert bpy.ops.asset_linter.export_objects(filepath=path) == {'FINISHED'}
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    assert [r["Name"] for r in rows] == [
        "PRJ_SmartApt", "SITE_OOApt", "BLDG_101", "LV_12F", "SPC_1203", "SPC_1203_Living", "SNS_Living_TH"]
    row = rows[-1]
    assert row["IFC Class"] == "IfcSensor" and row["Device ID"] == "zigbee:0x01"
    assert (row["Building"], row["Storey"], row["Space"]) == ("BLDG_101", "LV_12F", "SPC_1203_Living")
    assert row["Path"] == "PRJ_SmartApt/SITE_OOApt/BLDG_101/LV_12F/SPC_1203/SPC_1203_Living/SNS_Living_TH"
    assert float(row["Location Z (m)"]) == 34.5
    assert row["vendor"] == "Aqara" and "config" not in row


def _flatten_scene():
    """One cube per shader setup; returns {name: material}."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _legacy_names()
    image = bpy.data.images.new("T_Flat_D", 8, 8)
    image.filepath_raw = os.path.join(bpy.app.tempdir, "T_Flat_D.png")
    image.file_format = 'PNG'
    image.save()
    materials = {}

    def material(name):
        mat = bpy.data.materials.new("M_" + name)
        if bpy.app.version < (5, 0, 0):
            mat.use_nodes = True
        obj = bpy.data.objects.new("SM_" + name, bpy.data.meshes.new("SM_" + name))
        bpy.context.scene.collection.objects.link(obj)
        obj.data.materials.append(mat)
        materials[name] = mat
        tree = mat.node_tree
        tex = tree.nodes.new("ShaderNodeTexImage")
        tex.image = image
        return tree, tex, tree.nodes["Principled BSDF"]

    def between(name, node_type, output=0, setup=None):
        tree, tex, bsdf = material(name)
        node = tree.nodes.new(node_type)
        if setup:
            setup(node)
        tree.links.new(tex.outputs["Color"], node.inputs[0])
        tree.links.new(node.outputs[output], bsdf.inputs["Base Color"])
        return node

    tree, tex, bsdf = material("Direct")
    tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    mapping = tree.nodes.new("ShaderNodeMapping")
    tree.links.new(tree.nodes.new("ShaderNodeUVMap").outputs[0], mapping.inputs["Vector"])
    tree.links.new(mapping.outputs[0], tex.inputs["Vector"])

    between("HueSat", "ShaderNodeHueSaturation", setup=lambda n: setattr(n, "name", "HSV"))
    tree, tex, bsdf = material("TwoAdjust")
    hsv = tree.nodes.new("ShaderNodeHueSaturation")
    bright = tree.nodes.new("ShaderNodeBrightContrast")
    tree.links.new(tex.outputs["Color"], hsv.inputs["Color"])
    tree.links.new(hsv.outputs[0], bright.inputs["Color"])
    tree.links.new(bright.outputs[0], bsdf.inputs["Base Color"])

    tree, tex, bsdf = material("Bump")
    bump = tree.nodes.new("ShaderNodeBump")
    tree.links.new(tex.outputs["Color"], bump.inputs["Height"])
    tree.links.new(bump.outputs[0], bsdf.inputs["Normal"])

    tree, tex, bsdf = material("Packed")
    separate = tree.nodes.new("ShaderNodeSeparateColor")
    tree.links.new(tex.outputs["Color"], separate.inputs[0])
    tree.links.new(separate.outputs[1], bsdf.inputs["Roughness"])

    tree, tex, bsdf = material("Noise")
    tree.links.new(tree.nodes.new("ShaderNodeTexNoise").outputs["Color"], bsdf.inputs["Base Color"])

    tree, tex, bsdf = material("Subsurface")
    tree.links.new(tex.outputs["Color"], bsdf.inputs["Subsurface Radius"])

    tree, tex, bsdf = material("Diffuse")
    diffuse = tree.nodes.new("ShaderNodeBsdfDiffuse")
    tree.links.new(tex.outputs["Color"], diffuse.inputs["Color"])
    tree.links.new(diffuse.outputs[0], tree.nodes["Material Output"].inputs["Surface"])

    tree, tex, bsdf = material("NoiseUV")  # procedural on UVs, multiplied with the image
    coords = tree.nodes.new("ShaderNodeTexCoord")
    noise = tree.nodes.new("ShaderNodeTexNoise")
    tree.links.new(coords.outputs["UV"], noise.inputs["Vector"])
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = 'RGBA'
    tree.links.new(tex.outputs["Color"], mix.inputs[6])
    tree.links.new(noise.outputs["Color"], mix.inputs[7])
    tree.links.new(mix.outputs[2], bsdf.inputs["Base Color"])

    tree, tex, bsdf = material("MixGeometry")
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = 'RGBA'
    tree.links.new(tex.outputs["Color"], mix.inputs[6])
    tree.links.new(tree.nodes.new("ShaderNodeNewGeometry").outputs["Normal"], mix.inputs[7])
    tree.links.new(mix.outputs[2], bsdf.inputs["Base Color"])

    tree, tex, bsdf = material("PackedAdjust")
    hsv = tree.nodes.new("ShaderNodeHueSaturation")
    separate = tree.nodes.new("ShaderNodeSeparateColor")
    separate.name = "Separate"
    tree.links.new(tex.outputs["Color"], hsv.inputs["Color"])
    tree.links.new(hsv.outputs[0], separate.inputs[0])
    tree.links.new(separate.outputs[1], bsdf.inputs["Roughness"])

    tree, tex, bsdf = material("MappedAdjust")
    mapping = tree.nodes.new("ShaderNodeMapping")
    mapping.name = "Mapping"
    tree.links.new(tree.nodes.new("ShaderNodeTexCoord").outputs["UV"], mapping.inputs["Vector"])
    tree.links.new(mapping.outputs[0], tex.inputs["Vector"])
    invert = tree.nodes.new("ShaderNodeInvert")
    tree.links.new(tex.outputs["Color"], invert.inputs["Color"])
    tree.links.new(invert.outputs[0], bsdf.inputs["Base Color"])

    tree, tex, bsdf = material("TwoMappings")  # second image read through a different Mapping
    other = tree.nodes.new("ShaderNodeTexImage")
    other.image = image
    mapping = tree.nodes.new("ShaderNodeMapping")
    tree.links.new(tree.nodes.new("ShaderNodeTexCoord").outputs["UV"], mapping.inputs["Vector"])
    tree.links.new(mapping.outputs[0], other.inputs["Vector"])
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = 'RGBA'
    tree.links.new(tex.outputs["Color"], mix.inputs[6])
    tree.links.new(other.outputs["Color"], mix.inputs[7])
    tree.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    return materials


def test_flatten():
    from asset_linter import flatten

    materials = _flatten_scene()

    def messages(name):
        return [(i.severity, i.message) for i in flatten.check(materials[name])]

    def plan(name):
        return flatten.check(materials[name])[0].bake

    assert messages("Direct") == [], messages("Direct")
    assert messages("Packed") == [], messages("Packed")
    # Color adjustments over UV textures: baked on export, so only a warning.
    assert messages("HueSat") == [(cv.WARNING, "Base Color: Hue/Saturation/Value baked into a texture on export")]
    assert messages("TwoAdjust") == [
        (cv.WARNING, "Base Color: Brightness/Contrast, Hue/Saturation/Value baked into a texture on export")]
    hue = plan("HueSat")
    assert (hue.width, hue.height, hue.colorspace, hue.role, hue.vector) == (8, 8, 'sRGB', 'BASE_COLOR', ())
    # Step 3 never errors: everything still exports, some of it inaccurately.
    assert messages("Bump") == [(cv.WARNING, "Normal: Bump height is exported as a normal map (inaccurate)")]
    assert messages("Noise") == [(cv.WARNING, "Base Color: Noise Texture dropped on export (Noise Texture uses "
                                              "Generated coordinates)")]
    assert plan("Noise") is None
    assert messages("NoiseUV")[0][0] == cv.WARNING and plan("NoiseUV").width == 2048, messages("NoiseUV")
    assert "Geometry depends on" in messages("MixGeometry")[0][1] and plan("MixGeometry") is None
    packed = plan("PackedAdjust")  # Image -> Hue/Sat -> Separate Color -> Roughness: bake before the split
    assert packed.socket[0] == "Separate" and (packed.colorspace, packed.role) == ('Non-Color', 'PACKED'), packed
    mapped = plan("MappedAdjust")  # the baked image keeps the Mapping, which exports as UsdTransform2d
    assert mapped.vector == ("Mapping", "Vector"), mapped
    assert "different UVs" in messages("TwoMappings")[0][1] and plan("TwoMappings") is None
    assert messages("Subsurface") == [(cv.WARNING, "Subsurface Radius: input is not exported")]
    assert [s for s, _ in messages("Diffuse")] == [cv.WARNING], messages("Diffuse")
    assert flatten.check(materials["HueSat"])[0].node_name == "HSV"

    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    flat = {i.target.name: rules.evaluate(i, s).status for i in state.items if i.kind == 'FLATTEN'}
    assert flat["M_Direct"] == cv.OK and flat["M_HueSat"] == cv.WARNING and flat["M_Noise"] == cv.WARNING, flat
    assert rules.stage_counts(state, s)['EXPORT'][0] == 0
    assert state.stage == 'EXPORT'  # names are all fine, so the sheet opens on step 3
    assert {state.items[i].kind for i in rules.visible_indices(state, s)} == {'FLATTEN'}

    # Step 3 warnings do not block the export...
    path = os.path.join(bpy.app.tempdir, "flatten.usdz")
    assert bpy.ops.asset_linter.export_usdz('EXEC_DEFAULT', filepath=path) == {'FINISHED'}
    assert os.path.getsize(path) > 0
    os.remove(path)

    # ...but naming errors from steps 1 and 2 still do, unless 'Export Anyway'.
    bpy.data.objects["SM_Direct"].name = "direct cube"
    try:
        bpy.ops.asset_linter.export_usdz('EXEC_DEFAULT', filepath=path)
        raise AssertionError("export should be refused while names have errors")
    except RuntimeError as error:  # an ERROR report raises in scripts
        assert "Fix the errors first (Objects)" in str(error), error
    assert not os.path.exists(path) and state.stage == 'OBJECTS'
    assert bpy.ops.asset_linter.export_usdz('EXEC_DEFAULT', filepath=path, export_anyway=True) == {'FINISHED'}
    assert os.path.getsize(path) > 0
    _test_export_limits(path)


def _test_export_limits(path):
    """Limit to Selected / Visible: only those objects end up in the file, the selection is put back."""
    from pxr import Usd

    def exported(**limits):
        if os.path.exists(path):
            os.remove(path)
        assert bpy.ops.asset_linter.export_usdz('EXEC_DEFAULT', filepath=path, export_anyway=True,
                                                **limits) == {'FINISHED'}
        stage = Usd.Stage.Open(path)  # kept alive while traversing
        names = {prim.GetName() for prim in stage.Traverse() if prim.GetTypeName() == "Mesh"}
        del stage
        return {name for name in names if name in bpy.data.meshes}  # meshes are named after their data

    objects = [obj for obj in bpy.context.view_layer.objects if obj.type == 'MESH']
    assert len(objects) >= 3, objects
    first, second, hidden = objects[:3]
    # A hidden object cannot be selected in Blender, so the hidden one is left unselected.
    for obj in bpy.context.view_layer.objects:
        obj.select_set(obj in (first, second))
    bpy.context.view_layer.objects.active = first
    hidden.hide_set(True)
    every = exported()
    assert {first.data.name, second.data.name, hidden.data.name} <= every, every
    assert exported(selected_only=True) == {first.data.name, second.data.name}
    visible = exported(visible_only=True)
    assert hidden.data.name not in visible and visible == every - {hidden.data.name}, visible
    assert exported(selected_only=True, visible_only=True) == {first.data.name, second.data.name}
    # The selection, the active object and the hidden state are as before.
    assert {obj for obj in bpy.context.view_layer.objects if obj.select_get()} == {first, second}
    assert bpy.context.view_layer.objects.active == first and hidden.hide_get()
    hidden.hide_set(False)

    # IFC properties go in by default and stay out when unchecked; the addon's own marks never go in.
    first["ifc_class"], first["ifc_guid"], first["device_id"], first["mount"] = "IfcFurniture", "x" * 22, "z:1", "wall"
    first.data["front_axis"], first.data["origin_manual"] = "-Y", True

    def user_properties(**options):
        if os.path.exists(path):
            os.remove(path)
        assert bpy.ops.asset_linter.export_usdz('EXEC_DEFAULT', filepath=path, export_anyway=True,
                                                **options) == {'FINISHED'}
        stage = Usd.Stage.Open(path)
        names = {a.GetName().split(":")[-1] for p in stage.Traverse() for a in p.GetAttributes()
                 if a.GetName().startswith("userProperties:")}
        del stage
        return names

    names = user_properties()
    assert {"ifc_class", "ifc_guid", "device_id"} <= names, names
    assert not names & {"mount", "front_axis", "origin_manual"}, names
    names = user_properties(ifc_properties=False)
    assert "device_id" in names and not names & {"ifc_class", "ifc_guid", "mount", "front_axis"}, names
    # Everything is back in the file afterwards.
    assert first["ifc_class"] == "IfcFurniture" and first["mount"] == "wall" and first.data["origin_manual"]


def test_bake_export():
    """Export bakes color adjustments into textures that exist only inside the USDZ."""
    import zipfile

    import numpy as np
    from pxr import Usd, UsdShade

    bpy.ops.wm.read_factory_settings(use_empty=True)
    _legacy_names()
    scene = bpy.context.scene
    size = 32
    rng = np.random.default_rng(7)
    pixels = np.ones((size, size, 4), np.float32)
    pixels[..., :3] = rng.random((size, size, 3))
    color = bpy.data.images.new("T_Wood_D", size, size)
    color.pixels = pixels.ravel()
    data = bpy.data.images.new("T_Wood_ORM", size, size)
    data.colorspace_settings.name = 'Non-Color'
    data.pixels = pixels.ravel()
    srgb = np.array(color.pixels[:], np.float32).reshape(size, size, 4)[..., :3]
    raw = np.array(data.pixels[:], np.float32).reshape(size, size, 4)[..., :3]

    mat = bpy.data.materials.new("M_Wood")
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = color
    mapping = tree.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (2, 2, 1)
    tree.links.new(tree.nodes.new("ShaderNodeTexCoord").outputs["UV"], mapping.inputs["Vector"])
    tree.links.new(mapping.outputs[0], tex.inputs["Vector"])
    invert = tree.nodes.new("ShaderNodeInvert")
    tree.links.new(tex.outputs["Color"], invert.inputs["Color"])
    tree.links.new(invert.outputs[0], bsdf.inputs["Base Color"])
    orm = tree.nodes.new("ShaderNodeTexImage")
    orm.image = data
    separate = tree.nodes.new("ShaderNodeSeparateColor")
    math = tree.nodes.new("ShaderNodeMath")
    math.operation = 'MULTIPLY'
    math.inputs[1].default_value = 0.5
    tree.links.new(orm.outputs["Color"], separate.inputs[0])
    tree.links.new(separate.outputs[0], math.inputs[0])
    tree.links.new(math.outputs[0], bsdf.inputs["Roughness"])

    obj = bpy.data.objects.new("SM_Floor", bpy.data.meshes.new("SM_Floor"))
    scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    before = (len(bpy.data.materials), len(bpy.data.images), len(bpy.data.objects), len(bpy.data.meshes))
    path = os.path.join(bpy.app.tempdir, "baked.usdz")
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    assert scene.asset_linter.stage == 'EXPORT'  # only warnings left: baking fixes them
    assert bpy.ops.asset_linter.export_usdz('EXEC_DEFAULT', filepath=path) == {'FINISHED'}

    # The file is untouched: same data-blocks, original material back on the object, selection kept.
    after = (len(bpy.data.materials), len(bpy.data.images), len(bpy.data.objects), len(bpy.data.meshes))
    assert after == before, (before, after)
    assert obj.material_slots[0].material == mat and obj.select_get()
    assert invert.outputs[0].links[0].to_socket == bsdf.inputs["Base Color"]

    stage = Usd.Stage.Open(path)
    surface = next(UsdShade.Shader(p) for p in stage.Traverse()
                   if UsdShade.Shader(p) and UsdShade.Shader(p).GetIdAttr().Get() == "UsdPreviewSurface")

    def source(name):
        connected = surface.GetInput(name).GetConnectedSources()[0][0]
        shader = UsdShade.Shader(connected.source.GetPrim())
        st = shader.GetInput("st").GetConnectedSources()[0][0]
        return connected.sourceName, shader.GetInput("file").Get().path, UsdShade.Shader(st.source.GetPrim())

    channel, diffuse_file, coords = source("diffuseColor")
    assert channel == "rgb" and diffuse_file.endswith("T_Wood_01_D.png"), diffuse_file  # T_Wood_D is taken
    assert coords.GetIdAttr().Get() == "UsdTransform2d" and tuple(coords.GetInput("scale").Get()) == (2, 2)
    channel, rough_file, _ = source("roughness")
    assert channel == "r" and rough_file.endswith("T_Wood_R.png"), rough_file

    def baked(name):
        extract = os.path.join(bpy.app.tempdir, name)
        with zipfile.ZipFile(path) as archive, open(extract, "wb") as f:
            f.write(archive.read("textures/" + name))
        image = bpy.data.images.load(extract)
        result = np.array(image.pixels[:], np.float32).reshape(size, size, 4)[..., :3]
        bpy.data.images.remove(image)
        return result

    def to_linear(c):
        return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

    def to_srgb(c):
        return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.clip(c, 0, None) ** (1 / 2.4) - 0.055)

    expected = to_srgb(1 - to_linear(srgb))  # Invert works on scene-linear values
    assert np.abs(baked("T_Wood_01_D.png") - expected).max() * 255 <= 1.01
    assert np.abs(baked("T_Wood_R.png")[..., 0] - raw[..., 0] * 0.5).max() * 255 <= 1.01


def test_isolate():
    from asset_linter import isolate
    from asset_linter.operators import set_active_index

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state = scene.asset_linter

    def material(name):
        mat = bpy.data.materials.new(name)
        if bpy.app.version < (5, 0, 0):
            mat.use_nodes = True
        return mat

    ma, mb = material("M_A"), material("M_B")

    def cube(name, materials):
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.active_object
        obj.name = name
        for mat in materials:
            obj.data.materials.append(mat)
        return obj

    a, b, c = cube("SM_A", [ma]), cube("SM_B", [mb, ma]), cube("SM_C", [])
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}

    def index_of(kind, target):
        return next(i for i, item in enumerate(state.items) if item.kind == kind and item.target == target)

    def slots(obj):
        return [(slot.link, slot.material.name if slot.material else None) for slot in obj.material_slots]

    original = {obj.name: slots(obj) for obj in (a, b, c)}
    ghost = isolate.GHOST_NAME

    set_active_index(state, index_of('OBJECT', a))
    state.isolate = True
    assert slots(a) == original["SM_A"]
    assert slots(b) == [('OBJECT', ghost), ('OBJECT', ghost)], slots(b)
    assert slots(c) == [('OBJECT', ghost)], slots(c)
    assert [m.name for m in b.data.materials] == ["M_B", "M_A"]  # mesh data untouched

    # A material item keeps that material wherever it is used and ghosts the rest.
    set_active_index(state, index_of('MATERIAL', ma))
    assert slots(a) == original["SM_A"]
    assert slots(b) == [('OBJECT', ghost), ('DATA', "M_A")], slots(b)
    assert slots(c) == [('OBJECT', ghost)]

    state.ghost_alpha = 0.4
    bsdf = next(n for n in bpy.data.materials[ghost].node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    assert abs(bsdf.inputs["Alpha"].default_value - 0.4) < 1e-6

    # Scans and exports see the real materials, then isolate again.
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    assert {item.mat.name for item in state.items if item.kind == 'MATERIAL'} == {"M_A", "M_B"}
    assert isolate.is_active()

    # Saving writes the file without ghosts and keeps isolating in the session.
    path = os.path.join(bpy.app.tempdir, "isolate.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    assert isolate.is_active()

    state.isolate = False
    assert {obj.name: slots(obj) for obj in (a, b, c)} == original
    assert len(c.data.materials) == 0
    assert ghost not in bpy.data.materials and not isolate.is_active()

    bpy.ops.wm.open_mainfile(filepath=path)
    assert ghost not in bpy.data.materials
    assert not any(isolate._KEY in obj for obj in bpy.data.objects)
    assert {obj.name: slots(obj) for obj in bpy.data.objects} == original
    assert not bpy.context.scene.asset_linter.isolate

    # Removing a temporary slot is forbidden in edit mode; it must not stop
    # the remaining objects from getting their materials back.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    empty = cube("A_NoMaterial", [])
    other_mat = material("M_Original")
    other = cube("Z_WithMaterial", [other_mat])
    ghost_mat = isolate._ghost_material(0.2)
    isolate._ghost(empty, ghost_mat, None)
    isolate._ghost(other, ghost_mat, None)
    bpy.context.view_layer.objects.active = empty
    empty.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    isolate.restore()
    assert slots(other) == [('DATA', "M_Original")]
    assert slots(empty) == [('DATA', None)]
    assert ghost not in bpy.data.materials
    assert empty[isolate._KEY]["added"] == 1

    # Reapplying isolate before leaving edit mode must retain the cleanup marker.
    ghost_mat = isolate._ghost_material(0.2)
    isolate._ghost(empty, ghost_mat, None)
    isolate.restore()
    bpy.ops.object.mode_set(mode='OBJECT')
    isolate.restore()
    assert len(empty.material_slots) == 0
    assert not isolate.is_active()



def test_hierarchy():
    from mathutils import Vector
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _legacy_names()
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv
    from mathutils import Vector

    def plane(name, location, size=2.0):
        mesh = bpy.data.meshes.new(name)
        h = size / 2
        mesh.from_pydata([(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [], [(0, 1, 2, 3)])
        obj = bpy.data.objects.new(name, mesh)
        obj.location = location
        scene.collection.objects.link(obj)
        return obj

    def box(name, location, mesh=None, offset=(0, 0, 0)):
        if mesh is None:
            mesh = bpy.data.meshes.new(name)
            ox, oy, oz = offset
            verts = [(x * 0.2 + ox, y * 0.2 + oy, z * 0.4 + oz) for x in (-1, 1) for y in (-1, 1) for z in (0, 1)]
            mesh.from_pydata(verts, [], [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6)])
        obj = bpy.data.objects.new(name, mesh)
        obj.location = location
        scene.collection.objects.link(obj)
        return obj

    living = plane("SLB_Living", (0, 0, 0))
    upper = plane("SLB_Upper", (0, 0, 3))
    kitchen = plane("SLB_Kitchen.001", (5, 0, 0))
    chair = box("SM_Chair", (0.5, 0.5, 0))
    lamp = box("SM_Lamp", (-0.5, 0.2, 2.7))  # ceiling of the living room, below the upper floor
    table = box("SM_Table", (0.2, -0.3, 3))
    chair2 = box("SM_Chair_02", (5.3, 0.1, 0), mesh=chair.data)
    chair3 = box("SM_Chair_03", (-0.4, -0.4, 0), mesh=chair.data)
    stray = box("SM_Stray", (0.1, 0.1, 0), offset=(3, 0, 0))  # origin 3 m away from its geometry
    outside = box("SM_Outside", (20, 0, 0))
    leg = box("SM_Leg", (0, 0, 0))
    leg.parent = chair  # moves with its root, not on its own
    bpy.context.view_layer.update()

    from asset_linter import hierarchy
    assert hierarchy.origin_outside(stray) and not hierarchy.origin_outside(chair)

    s.floor_pattern = "SLB_*"
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    place = {i.obj.name: i for i in state.items if i.kind == 'PLACE'}
    assert set(place) == {"SLB_Living", "SLB_Upper", "SLB_Kitchen.001", "SM_Chair", "SM_Lamp", "SM_Table",
                          "SM_Chair_02", "SM_Chair_03", "SM_Stray", "SM_Outside"}, sorted(place)
    on = {name: item.used_in for name, item in place.items() if not item.is_plane}
    assert on == {"SM_Chair": "SLB_Living", "SM_Lamp": "SLB_Living", "SM_Table": "SLB_Upper",
                  "SM_Chair_02": "SLB_Kitchen.001", "SM_Chair_03": "SLB_Living",
                  "SM_Stray": "", "SM_Outside": ""}, on
    assert place["SLB_Living"].members == 3
    assert rules.evaluate(place["SM_Stray"], s).status == cv.WARNING
    assert rules.evaluate(place["SM_Outside"], s).status == cv.OK
    assert rules.evaluate(place["SM_Chair"], s).suggestion == "SPC_Living"
    assert rules.evaluate(place["SLB_Kitchen.001"], s).suggestion == "SPC_Kitchen"

    # Instances: the three chairs share one mesh.
    counts = {i.obj.name: i.instances for i in state.items if i.kind == 'OBJECT'}
    assert counts["SM_Chair"] == counts["SM_Chair_02"] == counts["SM_Chair_03"] == 3 and counts["SM_Table"] == 1

    # Grouping leaves the stray alone: its origin is fixed in the Origin step first.
    assert "Origin step" in rules.evaluate(place["SM_Stray"], s).issues[0][1]
    assert not rules.evaluate(place["SM_Stray"], s).suggestion

    before = {obj.name: obj.matrix_world.copy() for obj in scene.objects if obj != stray}
    stray_points = [stray.matrix_world @ v.co for v in stray.data.vertices]
    state.stage = 'ORIGIN'
    origins = {i.obj.name: rules.evaluate(i, s).status for i in state.items if i.kind == 'ORIGIN'}
    assert "SLB_Living" not in origins and origins["SM_Stray"] == cv.WARNING, origins
    assert [name for name, status in origins.items() if status != cv.OK] == ["SM_Stray"], origins
    assert bpy.ops.asset_linter.apply_suggestion('EXEC_DEFAULT', mode='VISIBLE') == {'FINISHED'}
    assert state.stage == 'ORIGIN'
    state.stage = 'HIERARCHY'
    assert bpy.ops.asset_linter.apply_suggestion('EXEC_DEFAULT', mode='VISIBLE') == {'FINISHED'}
    assert state.stage == 'HIERARCHY'
    space = bpy.data.objects["SPC_Living"]
    assert space.type == 'EMPTY' and space["ifc_class"] == "IfcSpace"
    assert living.parent == space and chair.parent == space and lamp.parent == space and chair3.parent == space
    assert leg.parent == chair
    assert table.parent == bpy.data.objects["SPC_Upper"] and chair2.parent == bpy.data.objects["SPC_Kitchen"]
    assert stray.parent is None and outside.parent is None
    for name, matrix in before.items():
        moved = (bpy.data.objects[name].matrix_world.translation - matrix.translation).length
        assert moved < 1e-5, (name, moved)
    # The stray origin moved to the bottom center of its geometry, which stayed where it was.
    assert (stray.matrix_world.translation - Vector((3.1, 0.1, 0))).length < 1e-5
    assert all((stray.matrix_world @ v.co - p).length < 1e-5 for v, p in zip(stray.data.vertices, stray_points))
    remaining = [(i.obj.name, rules.evaluate(i, s).issues) for i in state.items
                 if i.kind == 'PLACE' and rules.evaluate(i, s).status != cv.OK]
    assert remaining == [], remaining
    # Grouping twice changes nothing.
    count = len(bpy.data.objects)
    bpy.ops.asset_linter.apply_suggestion('EXEC_DEFAULT', mode='VISIBLE')
    assert len(bpy.data.objects) == count
    # The space empties pass the object naming step (IfcSpace -> SPC_).
    spaces = [i for i in state.items if i.kind == 'OBJECT' and i.obj.name.startswith("SPC_")]
    assert len(spaces) == 3 and all(rules.evaluate(i, s).status == cv.OK for i in spaces)
    # Grouping made the planes IfcSlab, so their SLB_ names pass the object naming step too.
    assert living["ifc_class"] == "IfcSlab"
    slabs = [i for i in state.items if i.kind == 'OBJECT' and i.obj.name in {"SLB_Living", "SLB_Upper"}]
    assert len(slabs) == 2 and all(rules.evaluate(i, s).status == cv.OK for i in slabs)

    # An Empty holding spaces (an apartment unit) groups them: it is no object standing on a floor.
    unit = bpy.data.objects.new("Unit01", None)
    scene.collection.objects.link(unit)
    space.parent = unit
    shelf = box("SM_Shelf", (0.6, -0.6, 0))
    shelf.parent = unit  # sits in the unit, not in its room yet
    bpy.context.view_layer.update()
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    place = {i.obj.name: i for i in state.items if i.kind == 'PLACE'}
    assert "Unit01" not in place, sorted(place)
    shelf_row = place["SM_Shelf"]
    assert rules.evaluate(shelf_row, s).issues == [(cv.WARNING, "Stands on SLB_Living, not grouped under SPC_Living")]
    assert not rules.can_keep(place["SLB_Living"], s)  # a floor plane is grouped, not kept
    # Keep As Is: the shelf stays where it is, and passes until it moves to another space.
    assert rules.can_keep(shelf_row, s) and rules.keep_as_is(shelf_row, s)
    assert shelf.parent == unit
    assert rules.evaluate(shelf_row, s).status == cv.OK
    assert steps.of('PLACE').ok_text(shelf_row, s) == "Kept in Unit01"
    shelf.parent = bpy.data.objects["SPC_Kitchen"]
    assert rules.evaluate(shelf_row, s).status == cv.WARNING


def test_origin():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _legacy_names()
    scene = bpy.context.scene
    s = scene.asset_linter_conv
    from mathutils import Vector
    from asset_linter import origin

    def box(name, center, size=(0.4, 0.2, 0.6), data=None):
        if data is None:
            data = bpy.data.meshes.new(name)
            sx, sy, sz = (v / 2 for v in size)
            cx, cy, cz = center
            verts = [(cx + x * sx, cy + y * sy, cz + z * sz) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
            data.from_pydata(verts, [], [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6),
                                         (0, 2, 6, 4), (1, 3, 7, 5)])
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        return obj

    def world_points(obj):
        return [obj.matrix_world @ v.co for v in obj.data.vertices]

    # A wall along x = 0 (a thin box), and objects placed relative to it.
    wall = box("WAL_North", (0, 0, 1.5), size=(0.2, 6, 3))
    switch = box("SW_Light", (0.1 + 0.05, 0, 0.1), size=(0.1, 0.08, 0.12))  # touches the wall with its -X side
    switch.location = (0, 0, 1.2)
    switch["mount"] = "wall"
    chair = box("FUR_Chair", (0, 0, 0.5))  # origin inside the box, on no face
    chair.location = (2, 2, 0)
    lamp = box("LT_Ceiling", (0, 0, -0.1), size=(0.3, 0.3, 0.2))  # origin on the top face: guessed ceiling
    lamp.location = (2, -2, 2.7)
    twin = box("FUR_Chair_02", None, data=chair.data)
    twin.location = (3, 2, 0)
    child = box("FUR_Cushion", (0, 0, 0), size=(0.1, 0.1, 0.1))
    child.parent = twin
    child.location = (0, 0, 0.5)
    bpy.context.view_layer.update()

    assert origin.check(wall, s) is not None
    result = origin.check(switch, s)
    assert result.mount == "wall" and not result.guessed and not result.ok
    assert (result.target - Vector((0.1, 0, 0.1))).length < 1e-6, result.target  # center of the -X face
    result = origin.check(chair, s)
    assert result.mount == "floor" and result.guessed and not result.ok
    result = origin.check(lamp, s)
    assert result.mount == "ceiling" and result.guessed and result.ok

    # Fixing keeps every mesh and child where it was; the shared mesh moves for both instances.
    points = {o.name: world_points(o) for o in (switch, chair, twin, child)}
    origin.fix(switch, origin.check(switch, s))
    origin.fix(chair, origin.check(chair, s))
    bpy.context.view_layer.update()
    for obj in (switch, chair, twin, child):
        assert all((a - b).length < 1e-5 for a, b in zip(world_points(obj), points[obj.name])), obj.name
    assert (switch.matrix_world.translation - Vector((0.1, 0, 1.3))).length < 1e-5
    assert (chair.matrix_world.translation - Vector((2, 2, 0.2))).length < 1e-5
    assert (twin.matrix_world.translation - Vector((3, 2, 0.2))).length < 1e-5
    assert all(origin.check(o, s).ok for o in (switch, chair, twin, lamp))

    # An origin on no face, next to a wall: guessed as a wall object, the side against the wall is the fix.
    socket = box("SK_Socket", (0, 0, 0), size=(0.08, 0.06, 0.1))  # origin in the middle of the box
    socket.location = (0.14, 1, 0.3)
    bpy.context.view_layer.update()
    result = origin.check(socket, s)
    assert result.mount == "wall" and result.guessed and not result.ok
    assert (result.target - Vector((-0.04, 0, 0))).length < 1e-6, result.target
    far = box("FUR_Box", (0, 0, 0), size=(0.2, 0.2, 0.2))  # the same in the middle of the room: floor
    far.location = (2, -1, 0.5)
    bpy.context.view_layer.update()
    assert origin.check(far, s).mount == "floor"

    # The wall gets a row of its own in the Hierarchy step for its ifc_class.
    from asset_linter import rules, scanner
    scanner.scan(bpy.context, scene.asset_linter)
    row = next(i for i in scene.asset_linter.items if i.kind == 'PLACE' and i.is_wall)
    assert row.obj == wall and rules.evaluate(row, s).suggestion == "ifc_class = IfcWall"
    assert rules.apply_fix(row, s) and wall["ifc_class"] == "IfcWall" and rules.evaluate(row, s).status == "OK"

    # Without walls nearby, any side face center passes.
    s.wall_pattern = ""
    assert origin.check(switch, s).ok

    # By hand: the origin goes to a snap point, the geometry and the other instance stay put, and the rule
    # passes it whatever the mount says.
    assert origin.point_name((1, 1, 0)) == "bottom center" and origin.point_name((1, 1, 1)) == "box center"
    assert origin.point_name((0, 2, 2)) == "top -X +Y corner" and origin.point_name((2, 1, 1)) == "middle +X edge"
    points = {o.name: world_points(o) for o in (chair, twin, child)}
    origin.set_point(chair, (0, 0, 2))  # top -X -Y corner
    bpy.context.view_layer.update()
    for obj in (chair, twin, child):
        assert all((a - b).length < 1e-5 for a, b in zip(world_points(obj), points[obj.name])), obj.name
    assert (chair.matrix_world.translation - Vector((1.8, 1.9, 0.8))).length < 1e-5, chair.matrix_world.translation
    assert origin.current_point(chair) == (0, 0, 2) and origin.current_point(twin) == (0, 0, 2)
    result = origin.check(twin, s)
    assert result.ok and result.manual and origin.is_manual(twin)
    scanner.scan(bpy.context, scene.asset_linter)
    row = next(i for i in scene.asset_linter.items if i.kind == 'ORIGIN' and i.obj == chair)
    assert rules.evaluate(row, s).status == "OK" and not rules.apply_fix(row, s)
    assert rules.info_text(row).startswith("Set by hand · top -X -Y corner"), rules.info_text(row)
    # Back to automatic: the rule checks it again and its fix moves it back to the bottom center.
    origin.set_auto(chair)
    assert not origin.check(chair, s).ok and rules.apply_fix(row, s)
    bpy.context.view_layer.update()
    assert origin.current_point(chair) == (1, 1, 0) and origin.check(twin, s).ok

    # Keep as is: an origin the rule flags but the person placed on purpose stays put, even off every snap
    # point, and passes as set by hand until Back to Auto.
    from mathutils import Matrix
    chair.data.transform(Matrix.Translation((0.03, -0.07, -0.11)))
    chair.data.update()
    bpy.context.view_layer.update()
    origin.clear_cache()
    assert not origin.check(chair, s).ok and origin.current_point(chair) is None and rules.can_keep(row, s)
    points = {o.name: world_points(o) for o in (chair, twin, child)}
    location = chair.matrix_world.translation.copy()
    assert rules.keep_as_is(row, s) and not rules.keep_as_is(row, s)
    bpy.context.view_layer.update()
    for obj in (chair, twin, child):
        assert all((a - b).length < 1e-5 for a, b in zip(world_points(obj), points[obj.name])), obj.name
    assert (chair.matrix_world.translation - location).length < 1e-6
    assert origin.check(twin, s).manual and rules.evaluate(row, s).status == "OK"
    assert rules.info_text(row).startswith("Set by hand · custom point"), rules.info_text(row)
    origin.set_auto(chair)
    assert rules.apply_fix(row, s)


def test_front():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _legacy_names()
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv
    from mathutils import Vector
    from asset_linter import front, origin, rules, scanner

    def box(name, center, size, data=None):
        if data is None:
            data = bpy.data.meshes.new(name)
            sx, sy, sz = (v / 2 for v in size)
            cx, cy, cz = center
            verts = [(cx + x * sx, cy + y * sy, cz + z * sz) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
            data.from_pydata(verts, [], [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6),
                                         (0, 2, 6, 4), (1, 3, 7, 5)])
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        return obj

    def world_points(obj):
        return [obj.matrix_world @ v.co for v in obj.data.vertices]

    def unchanged(objects, before):
        bpy.context.view_layer.update()
        for obj in objects:
            assert all((a - b).length < 1e-5 for a, b in zip(world_points(obj), before[obj.name])), obj.name

    wall = box("WAL_North", (0, 0, 1.5), (0.2, 6, 3))
    switch = box("SW_Light", (0.05, 0, 0), (0.1, 0.08, 0.12))  # origin on its -X side, against the wall
    switch.location = (0.1, 0, 1.2)
    switch["mount"] = "wall"
    chair = box("SM_Chair", (0, 0, 0.3), (0.4, 0.2, 0.6))
    chair.location = (2, 2, 0)
    chair.scale = (2, 1, 1)
    twin = box("SM_Chair_02", None, None, data=chair.data)
    twin.location = (3, 2, 0)
    cushion = box("SM_Cushion", (0, 0, 0), (0.1, 0.1, 0.1))
    cushion.parent = twin
    cushion.location = (0.1, 0, 0.5)
    bpy.context.view_layer.update()

    scanner.scan(bpy.context, state)
    rows = {i.obj.name: i for i in state.items if i.kind == 'FRONT'}
    assert set(rows) == {"SW_Light", "SM_Chair", "SM_Chair_02", "SM_Cushion"}, rows  # walls have no front
    assert rows["SM_Chair"].instances == 2
    assert front.check(chair, s).state == front.UNSET
    evaluation = rules.evaluate(rows["SM_Chair"], s)
    assert evaluation.status == "WARNING" and not evaluation.suggestion  # a person has to pick
    assert not rules.apply_fix(rows["SM_Chair"], s)
    assert rules.can_keep(rows["SM_Chair"], s)  # or Keep As Is when the front does not matter

    # Only meshes have a front; a curve still has its origin checked.
    curve_data = bpy.data.curves.new("CV_Rail", 'CURVE')
    spline = curve_data.splines.new('POLY')
    spline.points.add(1)
    spline.points[0].co, spline.points[1].co = (0, 0, 0, 1), (1, 0.2, 0.3, 1)
    rail = bpy.data.objects.new("CV_Rail", curve_data)
    scene.collection.objects.link(rail)
    lamp = bpy.data.objects.new("LT_Lamp", bpy.data.lights.new("LT_Lamp", 'POINT'))
    scene.collection.objects.link(lamp)
    marker_empty = bpy.data.objects.new("EM_Marker", None)
    scene.collection.objects.link(marker_empty)
    bpy.context.view_layer.update()
    scanner.scan(bpy.context, state)
    names = {i.obj.name for i in state.items if i.kind == 'FRONT'}
    assert names == {"SW_Light", "SM_Chair", "SM_Chair_02", "SM_Cushion"}, names
    assert "CV_Rail" in {i.obj.name for i in state.items if i.kind == 'ORIGIN'}
    for obj in (rail, lamp, marker_empty):
        bpy.data.objects.remove(obj)
    scanner.scan(bpy.context, state)
    rows = {i.obj.name: i for i in state.items if i.kind == 'FRONT'}

    # Picking +X: the mesh turns so that side faces -Y, both instances and the child stay put on screen.
    before = {o.name: world_points(o) for o in (chair, twin, cushion)}
    marker = max(range(8), key=lambda i: chair.data.vertices[i].co.x)  # a vertex on the +X side
    front.set_front(chair, "+X", s)
    unchanged((chair, twin, cushion), before)
    assert abs(chair.data.vertices[marker].co.y - (-0.2)) < 1e-6  # the +X side now lies at -Y
    assert front.check(twin, s).state == front.OK and rules.evaluate(rows["SM_Chair_02"], s).status == "OK"
    assert origin.check(chair, s).ok  # turned about the origin: still at the bottom center

    # A new front axis makes every set front stale, and the fix turns it without asking.
    s.front_axis = '+X'
    assert front.check(chair, s).state == front.STALE
    assert rules.evaluate(rows["SM_Chair"], s).suggestion == "Turn the front to +X"
    assert rules.apply_fix(rows["SM_Chair"], s)
    unchanged((chair, twin, cushion), before)
    assert abs(chair.data.vertices[marker].co.x - 0.2) < 1e-6 and front.check(chair, s).state == front.OK
    s.front_axis = '-Y'
    front.set_front(chair, "+X", s)  # turn back to keep the scene as built

    # A wall object faces away from its wall: suggested and fixable in bulk.
    assert origin.check(switch, s).ok and front.wall_face(switch, s) == "+X"
    assert rules.evaluate(rows["SW_Light"], s).suggestion == "Front +X, away from the wall"
    before = {"SW_Light": world_points(switch)}
    assert rules.apply_fix(rows["SW_Light"], s)
    unchanged((switch,), before)
    assert front.check(switch, s).state == front.OK and origin.check(switch, s).ok

    # Picking +Z (a model built lying down): the mesh tips over, nothing moves on screen and the
    # origin stays at the bottom center of the new box.
    before = {o.name: world_points(o) for o in (chair, twin, cushion)}
    marker = max(range(8), key=lambda i: chair.data.vertices[i].co.z)  # a vertex on the top
    front.set_front(chair, "+Z", s)
    unchanged((chair, twin, cushion), before)
    low, high = origin.box(chair)
    assert abs(chair.data.vertices[marker].co.y - low.y) < 1e-6  # the top now lies at -Y
    assert abs(low.z) < 1e-6 and abs(low.y + high.y) < 1e-6 and abs(low.x + high.x) < 1e-6, (low, high)
    assert front.check(chair, s).state == front.OK and front.check(twin, s).state == front.OK
    assert origin.check(chair, s).ok and origin.check(chair, s).mount == "floor"
    assert all(abs(abs(v) - round(abs(v))) < 1e-6 for row in chair.matrix_basis.to_3x3() for v in row)  # 90° steps

    # Keep As Is: the cushion's front doesn't matter. Nothing turns, and it passes under any front axis.
    cushion_row = rows["SM_Cushion"]
    assert front.check(cushion, s).state == front.UNSET and rules.can_keep(cushion_row, s)
    before = {"SM_Cushion": world_points(cushion)}
    assert rules.keep_as_is(cushion_row, s)
    unchanged((cushion,), before)
    assert front.check(cushion, s).state == front.KEPT and rules.evaluate(cushion_row, s).status == "OK"
    assert front.current_face(cushion, s) is None and front.auto_face(cushion, s) is None
    assert not rules.can_keep(cushion_row, s)
    s.front_axis = '+X'
    assert rules.evaluate(cushion_row, s).status == "OK"  # never stale
    s.front_axis = '-Y'
    front.set_front(cushion, "-Y", s)  # picking a side sets it after all
    assert front.check(cushion, s).state == front.OK and front.current_face(cushion, s) == "-Y"
    # A stale front can also be kept as is instead of turned.
    s.front_axis = '+X'
    assert front.check(cushion, s).state == front.STALE and rules.keep_as_is(cushion_row, s)
    assert front.check(cushion, s).state == front.KEPT
    s.front_axis = '-Y'


def place_item(state, name):
    return next(i for i in state.items if i.kind == 'PLACE' and i.obj.name == name)


def test_scale():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv
    from mathutils import Vector
    from asset_linter import operators, rules, scale

    def cube(name, data=None):
        if data is None:
            data = bpy.data.meshes.new(name)
            data.from_pydata([(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)], [],
                             [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        return obj

    def world(obj):
        return [obj.matrix_world @ v.co for v in obj.data.vertices]

    plain = cube("SM_Plain")
    big = cube("SM_Big")
    big.location, big.rotation_euler, big.scale = (1, 2, 0), (0, 0, 0.5), (2, 3, 0.5)
    twin = cube("SM_Big_02", big.data)
    twin.location, twin.scale = (5, 0, 0), (2, 3, 0.5)
    child = cube("SM_Child")
    child.parent = big
    child.location = (0.5, 0, 1)
    mirror = cube("SM_Mirror")
    mirror.scale = (-1, 1, 1)
    odd = cube("SM_Odd")
    odd.scale = (2, 2, 2)
    odd_twin = cube("SM_Odd_02", odd.data)  # same data, scale 1: cannot be applied to one mesh
    empty = bpy.data.objects.new("GRP_Empty", None)
    scene.collection.objects.link(empty)
    empty.scale = (3, 3, 3)
    empty.empty_display_size = 1
    bpy.context.view_layer.update()

    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    assert state.stage == 'SCALE'  # scale errors come first
    rows = {i.obj.name: i for i in state.items if i.kind == 'SCALE'}
    status = {name: rules.evaluate(item, s).status for name, item in rows.items()}
    assert status["SM_Plain"] == cv.OK and status["SM_Odd_02"] == cv.OK
    assert all(status[n] == cv.ERROR for n in ("SM_Big", "SM_Big_02", "SM_Mirror", "SM_Odd", "GRP_Empty")), status
    assert "mirrored" in rules.evaluate(rows["SM_Mirror"], s).issues[0][1]
    assert rules.evaluate(rows["SM_Odd"], s).suggestion == ""  # instances at different scales

    # The export refuses while a scale error is left.
    path = os.path.join(bpy.app.tempdir, "scaled.usdz")
    try:
        bpy.ops.asset_linter.export_usdz('EXEC_DEFAULT', filepath=path)
        raise AssertionError("export should be refused while scales have errors")
    except RuntimeError as error:
        assert "(Geometry" in str(error), error

    points = {o.name: world(o) for o in (big, twin, child, mirror)}
    normal = mirror.matrix_world.to_3x3() @ mirror.data.polygons[0].normal
    empty_matrix = empty.matrix_world.copy()
    state.stage = 'SCALE'
    assert bpy.ops.asset_linter.apply_suggestion('EXEC_DEFAULT', mode='VISIBLE') == {'FINISHED'}
    bpy.context.view_layer.update()
    for obj in (big, twin, child, mirror):
        assert all((a - b).length < 1e-5 for a, b in zip(world(obj), points[obj.name])), obj.name
    assert all(scale.is_unit(scale.scale_of(o)) for o in (big, twin, mirror, empty))
    assert (big.matrix_world.translation - Vector((1, 2, 0))).length < 1e-6 and abs(big.rotation_euler.z - 0.5) < 1e-6
    # A mirror turns the faces inside out; the normals were flipped back.
    assert (mirror.data.polygons[0].normal - normal).length < 1e-5
    assert empty.empty_display_size == 3 and (empty.matrix_world.translation - empty_matrix.translation).length < 1e-6
    rows = {i.obj.name: i for i in state.items if i.kind == 'SCALE'}
    left = [n for n, item in rows.items() if rules.evaluate(item, s).status != cv.OK]
    assert left == ["SM_Odd"], left

    # Make Single User & Apply: the instances are grouped by scale, each group gets data of its own.
    odd_three = cube("SM_Odd_03", odd.data)
    odd_three.scale = (2, 2, 2)
    bpy.context.view_layer.update()
    points = {o.name: world(o) for o in (odd, odd_twin, odd_three)}
    assert scale.can_split(odd) and scale.split_apply(odd)
    bpy.context.view_layer.update()
    assert odd.data == odd_three.data != odd_twin.data  # the two at 2x still share one mesh
    assert all(scale.is_unit(scale.scale_of(o)) for o in (odd, odd_twin, odd_three))
    for o in (odd, odd_twin, odd_three):
        assert all((a - b).length < 1e-5 for a, b in zip(world(o), points[o.name])), o.name

    # Reset to 1, 1, 1: the value only, so the object changes size on screen.
    grown = cube("SM_Grown")
    grown.scale = (3, 3, 3)
    bpy.context.view_layer.update()
    assert scale.reset(grown) and tuple(grown.scale) == (1, 1, 1)
    bpy.context.view_layer.update()
    assert abs(grown.dimensions.x - 1) < 1e-6, grown.dimensions


def test_guid():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state = scene.asset_linter
    import uuid
    from asset_linter import guid

    # The IFC compressed form round-trips and matches a known value.
    value = uuid.UUID("00000000-0000-0000-0000-000000000000")
    assert guid.compress(value) == "0" * 22
    value = uuid.uuid4()
    text = guid.compress(value)
    assert guid.is_valid(text) and guid.expand(text) == value
    assert guid.compress(uuid.UUID(int=(1 << 128) - 1)) == "3" + "$" * 21

    def cube(name):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        return obj

    keep = cube("SM_ETC_Keep01")
    keep[guid.KEY] = "1AbCdEfGhIjKlMnOpQrStU"
    copy = cube("SM_ETC_KeepCopy01")
    copy[guid.KEY] = "1AbCdEfGhIjKlMnOpQrStU"  # Shift+D copied the custom property
    bad = cube("bad name")
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    assert guid.KEY not in bad  # an error is left (the name): no GUIDs yet

    bad.name = "SM_ETC_Good01"
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    values = [o[guid.KEY] for o in (keep, copy, bad)]
    assert values[0] == "1AbCdEfGhIjKlMnOpQrStU", values  # kept: the first by name
    assert len(set(values)) == 3 and all(guid.is_valid(v) for v in values[1:]), values
    # Scanning again changes nothing.
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    assert [o[guid.KEY] for o in (keep, copy, bad)] == values


def test_categories():
    """The default convention: <type>_<CATEGORY>_<Name><NN>[_<Part>]."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv
    from asset_linter import hierarchy, origin

    def obj(name, ifc=None, data=None, kind='MESH'):
        if kind == 'MESH' and data is None:
            data = bpy.data.meshes.new(name)
            data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        elif kind == 'LIGHT':
            data = bpy.data.lights.new(name, 'POINT')
        o = bpy.data.objects.new(name, data)
        scene.collection.objects.link(o)
        if ifc:
            o["ifc_class"] = ifc
        return o

    chair = obj("SM_FUR_Chair01", "IfcFurniture")
    twin = obj("SM_FUR_Chair01.001", "IfcFurniture", chair.data)  # an Alt+D instance
    copy = obj("chair copy", None, chair.data)
    obj("SM_STR_Room01_Wall")
    obj("SM_APP_AirPurifier01", "IfcElectricAppliance")
    obj("LGT_Sun_Main01", kind='LIGHT').data.type = 'SUN'
    space = obj("SPC_Living01", "IfcSpace", kind='EMPTY')
    no_number = obj("SM_FUR_Sofa", "IfcFurniture")
    wrong = obj("SM_APP_Desk01", "IfcFurniture")
    missing = obj("SM_Bed01")
    unknown = obj("SM_XYZ_Lamp01")
    table = obj("SM_FUR_Table01.001", "IfcFurniture")  # numbered but no instance
    legacy = obj("LT_Living_Main", "IfcLightFixture")
    plain = obj("SM_Table_02")
    part = obj("SM_STR_hall01_ceiling")
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    rows = {i.obj.name: i for i in state.items if i.kind == 'OBJECT'}

    def ev(o):
        return rules.evaluate(rows[o.name] if not isinstance(o, str) else rows[o], s)

    for name in ("SM_FUR_Chair01", "SM_FUR_Chair01.001", "SM_STR_Room01_Wall", "SM_APP_AirPurifier01",
                 "LGT_Sun_Main01", "SPC_Living01"):
        assert ev(name).status == cv.OK, (name, ev(name).issues)
    assert "2-digit number" in ev(no_number).issues[0][1], ev(no_number).issues
    assert ev(wrong).issues[0][1] == "Category APP does not match ifc_class IfcFurniture (FUR)", ev(wrong).issues
    assert "Missing category code" in ev(missing).issues[0][1], ev(missing).issues
    assert "Missing category code" in ev(unknown).issues[0][1], ev(unknown).issues
    assert ev(table).status == cv.WARNING  # '.001' without an instance is still flagged

    # Suggestions: the instance takes the instance name, the rest are rebuilt with a number.
    assert ev(copy).suggestion == "SM_FUR_Chair01.002", ev(copy).suggestion
    assert ev(no_number).suggestion == "SM_FUR_Sofa01"
    assert ev(wrong).suggestion == "SM_FUR_Desk01", ev(wrong).suggestion
    assert ev(missing).suggestion == "SM_FUR_Bed01", ev(missing).suggestion  # the word tells the category
    assert ev(legacy).suggestion == "SM_LIT_LivingMain01", ev(legacy).suggestion
    assert ev(plain).suggestion == "SM_FUR_Table02", ev(plain).suggestion
    assert ev(part).suggestion == "SM_STR_Hall01_Ceiling", ev(part).suggestion
    assert rules.expected(rows["SM_FUR_Chair01"], s) == "SM_FUR_<Name><NN>[_<Part>]"

    # The number has exactly the set number of digits (2 by default, more for larger projects).
    long_number = obj("SM_FUR_Stool100", "IfcFurniture")
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    rows = {i.obj.name: i for i in state.items if i.kind == 'OBJECT'}
    assert "2-digit number" in ev(long_number).issues[0][1], ev(long_number).issues
    s.number_digits = 3
    assert ev(long_number).status == cv.OK and ev(chair).status == cv.ERROR
    assert ev(no_number).suggestion == "SM_FUR_Sofa001", ev(no_number).suggestion
    assert rules.expected(rows["SM_FUR_Stool100"], s) == "SM_FUR_<Name><NNN>[_<Part>]"
    s.number_digits = 2
    # The spatial levels' numbers carry meaning (building 101, floor 12, unit 1203): any digits pass.
    for name, ifc in (("BLDG_Dong101", "IfcBuilding"), ("LV_Floor12", "IfcBuildingStorey"),
                      ("SPC_Unit1203", "IfcSpace"), ("SPC_Living1", "IfcSpace")):
        spatial = obj(name, ifc, kind='EMPTY')
        assert bpy.ops.asset_linter.scan() == {'FINISHED'}
        rows = {i.obj.name: i for i in state.items if i.kind == 'OBJECT'}
        assert ev(spatial).status == cv.OK, (name, ev(spatial).issues)
    assert rules.expected(rows["SPC_Unit1203"], s) == "SPC_<Name>[<number>][_<Part>]"
    unnumbered = obj("SPC_Lobby", "IfcSpace", kind='EMPTY')  # a space needs no number
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    rows = {i.obj.name: i for i in state.items if i.kind == 'OBJECT'}
    assert ev(unnumbered).status == cv.OK, ev(unnumbered).issues

    # Instances none of which follows the convention yet: one name for all of them after Apply.
    bench = obj("SM_Bench")
    obj("SM_Bench_02", data=bench.data)
    obj("bench copy", data=bench.data)
    lamp = obj("LT_Ceiling")  # an old per-class prefix tells the category
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    rows = {i.obj.name: i for i in state.items if i.kind == 'OBJECT'}
    assert ev(lamp).suggestion == "SM_LIT_Ceiling01", ev(lamp).suggestion
    state.stage = 'OBJECTS'
    for name in ("SM_Bench", "SM_Bench_02", "bench copy"):
        assert rules.apply_fix(rows[name], s)
    names = sorted(o.name for o in bpy.data.objects if o.data == bench.data)
    assert names == ["SM_FUR_Bench01", "SM_FUR_Bench01.001", "SM_FUR_Bench01.002"], names
    assert all(rules.evaluate(i, s).status == cv.OK for i in state.items
               if i.kind == 'OBJECT' and i.obj.data == bench.data)

    # Without an ifc_class, the words of the name tell the category; the last word wins.
    for name, expected in (("Ceiling", "SM_STR_Ceiling01"), ("living_wall", "SM_STR_LivingWall01"),
                           ("Door.001", "SM_OPN_Door01"), ("WallLamp", "SM_LIT_WallLamp01"),
                           ("misc thing", "SM_ETC_MiscThing01")):
        guessed = obj(name)
        assert bpy.ops.asset_linter.scan() == {'FINISHED'}
        rows = {i.obj.name: i for i in state.items if i.kind == 'OBJECT'}
        assert ev(guessed).suggestion == expected, (name, ev(guessed).suggestion)

    # The default floor and wall patterns follow the convention; the space takes the plane's name.
    floor = obj("SM_STR_Living01_Floor")
    wall = obj("SM_STR_Living01_Wall01")
    assert hierarchy.is_plane(floor, s) and hierarchy.is_wall(wall, s) and not hierarchy.is_plane(wall, s)
    assert origin.walls(s) == [wall] or wall in origin.walls(s)
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    plane_row = next(i for i in state.items if i.kind == 'PLACE' and i.is_plane)
    assert steps.space_name(plane_row, s) == "SPC_Living01", steps.space_name(plane_row, s)


def test_materials():
    """The default material and texture convention: Shared / Unique names, Prm / Tex, map types, files."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv

    def material(name, color=(0.8, 0.8, 0.8, 1), textures=()):
        mat = bpy.data.materials.new(name)
        if bpy.app.version < (5, 0, 0):
            mat.use_nodes = True
        tree = mat.node_tree
        bsdf = next(n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED')
        bsdf.inputs["Base Color"].default_value = color
        for image, target in textures:
            node = tree.nodes.new("ShaderNodeTexImage")
            node.image = image
            if target == 'NORMAL':
                normal = tree.nodes.new("ShaderNodeNormalMap")
                tree.links.new(node.outputs["Color"], normal.inputs["Color"])
                tree.links.new(normal.outputs["Normal"], bsdf.inputs["Normal"])
            elif target == 'MRA':  # metallic in red, roughness in green
                split = tree.nodes.new("ShaderNodeSeparateColor")
                tree.links.new(node.outputs["Color"], split.inputs["Color"])
                tree.links.new(split.outputs["Red"], bsdf.inputs["Metallic"])
                tree.links.new(split.outputs["Green"], bsdf.inputs["Roughness"])
            else:
                tree.links.new(node.outputs["Color"], bsdf.inputs[target])
        return mat

    def mesh_object(name, *materials):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        for mat in materials:
            mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        return obj

    image = bpy.data.images.new
    seat_bc = image("T_FUR_Chair01_Seat_01_BC", 4, 4)
    seat_n = image("chair_nrm", 4, 4)
    packed = image("T_FUR_Chair01_Seat_01_ORM", 4, 4)
    seat = material("M_FUR_Chair01_Seat_01_Tex", textures=[(seat_bc, "Base Color"), (seat_n, 'NORMAL'),
                                                        (packed, 'MRA')])
    good = material("M_Met_Painted_Yel_01_Prm")
    material("M_Met_Painted_Yel_01_Tex.001")  # numbered: kept apart from the checks below
    wrong_prop = material("M_Met_Painted_Red_01_Tex")
    instance = material("MI_Met_Painted_Yel_01_Prm")
    no_color = material("M_Met_Brushed_01_Prm", (0.62, 0.62, 0.65, 1))
    unknown_name = material("M_Met_Shiny_Yel_01_Prm")
    unknown_color = material("M_Met_Painted_Xyz_01_Prm")
    short_number = material("M_Met_Painted_Yel_1_Prm")
    wrong_case = material("M_met_Painted_Yel_01_Prm")
    old_etc = material("M_Etc_Raw_Gry_01_Prm")
    legacy = material("wood_oak", (0.25, 0.1, 0.03, 1))
    unnamed = material("Material.002")
    sofa_tex = image("sofa_diffuse", 4, 4)
    sofa_mat = material("Material.003", textures=[(sofa_tex, "Base Color")])
    fan_mat = material("M_FUR_Fan_All_01_Prm")
    arm_tex = image("arm_color", 4, 4)
    no_number = material("M_FUR_Chair_Arm_01_Tex", textures=[(arm_tex, "Base Color")])  # the old form
    mesh_object("SM_FUR_Chair01", seat, good, wrong_prop, instance, no_color, unknown_name, unknown_color,
                short_number, wrong_case, old_etc, legacy, unnamed, no_number)
    mesh_object("SM_FUR_Sofa01", sofa_mat)
    mesh_object("SM_APP_Fan01", fan_mat)
    # Several objects (an object and its instance, or copies) share the model's name, without a number.
    door_tex, frame_tex = image("door_color", 4, 4), image("frame_color", 4, 4)
    door_mat = material("M_OPN_Door01_All_01_Tex", textures=[(door_tex, "Base Color")])
    frame_mat = material("M_OPN_Frame_All_01_Tex", textures=[(frame_tex, "Base Color")])
    door = mesh_object("SM_OPN_Door01", door_mat, frame_mat)
    scene.collection.objects.link(bpy.data.objects.new("SM_OPN_Door01.001", door.data))
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    mats = {i.mat.name: i for i in state.items if i.kind == 'MATERIAL'}
    texs = {i.image.name: i for i in state.items if i.kind == 'TEXTURE'}

    def ev(name, rows=None):
        return rules.evaluate((rows or mats)[name], s)

    assert ev("M_FUR_Chair01_Seat_01_Tex").status == cv.OK, ev("M_FUR_Chair01_Seat_01_Tex").issues
    assert ev("M_Met_Painted_Yel_01_Prm").status == cv.OK, ev("M_Met_Painted_Yel_01_Prm").issues
    assert "should end in _Prm" in ev(wrong_prop.name).issues[0][1]
    assert ev(wrong_prop.name).suggestion == "M_Met_Painted_Red_01_Prm"
    assert ev(instance.name).issues[-1][1].startswith("MI_ (Material Instance)")
    assert ev(no_color.name).issues[0][1] == "Missing color: M_Met_Brushed_<Color>_01_Prm", ev(no_color.name).issues
    assert ev(no_color.name).suggestion == "M_Met_Brushed_Slv_01_Prm", ev(no_color.name).suggestion
    assert ev(unknown_name.name).status == cv.WARNING and "Unknown material name 'Shiny'" in ev(unknown_name.name).issues[0][1]
    assert "Unknown color 'Xyz'" in ev(unknown_color.name).issues[0][1]
    assert "Variant number should have 2 digits" in ev(short_number.name).issues[0][1]
    assert ev(wrong_case.name).issues[0][1] == "'met' should be Met"
    assert "Met  ·  Metal" in naming.issue_help(ev(wrong_case.name).issues[0][1], s)
    assert "Slv  ·  Silver" in naming.issue_help("Unknown color 'Xyz'", s)
    assert ev(wrong_case.name).suggestion == "M_Met_Painted_Yel_02_Prm", ev(wrong_case.name).suggestion  # 01 taken
    assert ev(old_etc.name).issues[0][1] == "Unknown Type 'Etc' (ETC is an object category, for unique materials)"
    assert ev(legacy.name).suggestion == "M_Wod_Raw_Brn_01_Prm", ev(legacy.name).suggestion
    assert ev(unnamed.name).suggestion == ""  # nothing tells shared or unique
    assert ev(sofa_mat.name).suggestion == "M_FUR_Sofa01_All_01_Tex", ev(sofa_mat.name).suggestion
    fan = [m for _, m in ev(fan_mat.name).issues]
    assert fan == ["Used by APP objects, not FUR", "AssetName takes the object's number: Fan01"], fan
    # A unique material names its object with the number: Chair -> Chair01.
    old_form = ev(no_number.name)
    assert [m for _, m in old_form.issues] == ["AssetName takes the object's number: Chair01"], old_form.issues
    assert old_form.suggestion == "M_FUR_Chair01_Arm_01_Tex", old_form.suggestion
    shared = ev(door_mat.name)
    assert [m for _, m in shared.issues] == ["Used by 2 objects: AssetName without the number: Door"], shared.issues
    assert shared.suggestion == "M_OPN_Door_All_01_Tex", shared.suggestion
    assert [m for _, m in ev(frame_mat.name).issues] == ["No object named Frame uses it (used by SM_OPN_Door01, "
                                                        "SM_OPN_Door01.001)"], ev(frame_mat.name).issues

    # Textures follow their material, with the map type the shader use asks for.
    assert ev("T_FUR_Chair01_Seat_01_BC", texs).status == cv.OK, ev("T_FUR_Chair01_Seat_01_BC", texs).issues
    assert ev("chair_nrm", texs).suggestion == "T_FUR_Chair01_Seat_01_N", ev("chair_nrm", texs).suggestion
    mra = ev("T_FUR_Chair01_Seat_01_ORM", texs)  # metallic in the red channel: MRA, not ORM
    assert "should end in _MRA" in mra.issues[0][1] and mra.suggestion == "T_FUR_Chair01_Seat_01_MRA", mra
    assert rules.expected(texs["chair_nrm"], s) == "T_<its material's parts>_<MapType>"

    # Words the project adds: a Type, a surface word and a color, kept in the convention.
    from asset_linter import matconv
    assert matconv.add_type(s, "brk", "Brick", naming.CATEGORIES).startswith("A Type code")
    assert matconv.add_type(s, "Met", "Metal", naming.CATEGORIES) == "Met is a Type already"
    assert "object category FUR" in matconv.add_type(s, "Fur", "Fur", naming.CATEGORIES)
    assert matconv.add_type(s, "Brk", "Brick", naming.CATEGORIES) == ""
    assert matconv.add_material_name(s, "sand blasted").startswith("A material name")
    assert matconv.add_material_name(s, "Sandblasted") == ""
    assert matconv.add_color(s, "Tel", "Teal", "#zz").startswith("The color")
    assert matconv.add_color(s, "Tel", "Teal", "#008080") == ""
    assert s.custom_types == "Brk:Brick" and s.custom_colors == "Tel:Teal:#008080", (s.custom_types, s.custom_colors)
    custom = material("M_Brk_Sandblasted_Tel_01_Prm", (0.0, 0.2, 0.2, 1))
    mesh_object("SM_ETC_Custom01", custom)
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    mats = {i.mat.name: i for i in state.items if i.kind == 'MATERIAL'}
    texs = {i.image.name: i for i in state.items if i.kind == 'TEXTURE'}
    assert ev(custom.name).status == cv.OK, ev(custom.name).issues
    assert matconv.nearest_color((0.0, 0.22, 0.22), palette=matconv.colors(s)) == "Tel"

    # Renaming the material first keeps its textures' suggestions (they follow the new name).
    rules.apply_fix(mats[legacy.name], s)
    assert legacy.name == "M_Wod_Raw_Brn_01_Prm"
    seat.name = "M_FUR_Chair01_Back_01_Tex"
    assert ev("chair_nrm", texs).suggestion == "T_FUR_Chair01_Back_01_N", ev("chair_nrm", texs).suggestion
    seat.name = "M_FUR_Chair01_Seat_01_Tex"

    # Files: name, packing and folder.
    seat_bc.source = 'FILE'
    seat_bc.filepath = "C:/project/elsewhere/seat_color.png"
    issues = [m for _, m in ev("T_FUR_Chair01_Seat_01_BC", texs).issues]
    assert "File name 'seat_color.png' differs from the image name" in issues, issues
    assert "Not in a texture folder (03_Textures, textures)" in issues, issues
    seat_bc.filepath = "C:/project/03_Textures/T_FUR_Chair01_Seat_01_BC.png"
    assert ev("T_FUR_Chair01_Seat_01_BC", texs).status == cv.OK, ev("T_FUR_Chair01_Seat_01_BC", texs).issues
    sofa_tex.filepath_raw = os.path.join(bpy.app.tempdir, "sofa_diffuse.png")
    sofa_tex.file_format = 'PNG'
    sofa_tex.save()
    sofa_tex.source = 'FILE'
    sofa_tex.pack()
    assert sofa_tex.packed_file is not None
    assert any("Packed into the .blend" in m for _, m in ev("sofa_diffuse", texs).issues)


def test_lights():
    """Light objects: LGT_<Type>_<fixture name>[_<NN>] under their SM_LIT_ fixture; only a Sun stands alone."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv

    def mesh_object(name, ifc=None):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        if ifc:
            obj["ifc_class"] = ifc
        return obj

    def light(name, kind, parent=None):
        obj = bpy.data.objects.new(name, bpy.data.lights.new(name, kind))
        scene.collection.objects.link(obj)
        obj.parent = parent
        return obj

    bulb = mesh_object("SM_LIT_LightBulb01", "IfcLightFixture")
    good = light("LGT_Point_LightBulb01", 'POINT', bulb)
    track = mesh_object("SM_LIT_TrackLight01")
    spot1 = light("LGT_Spot_TrackLight01_01", 'SPOT', track)
    spot2 = light("spot b", 'SPOT', track)
    lamp = mesh_object("SM_LIT_DeskLamp01")
    wrong_type = light("LGT_Spot_DeskLamp01", 'POINT', lamp)
    wrong_name = light("LGT_Area_Panel01", 'AREA', mesh_object("SM_LIT_CeilingPanel01"))
    sun = light("LGT_Sun_Main01", 'SUN')
    loose = light("LGT_Point_Fill01", 'POINT')
    chair = mesh_object("SM_FUR_Chair01")
    on_chair = light("LGT_Point_Glow01", 'POINT', chair)
    old_fixture = mesh_object("LT_Hall_Main", "IfcLightFixture")
    under_old = light("Light", 'POINT', old_fixture)
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    rows = {i.obj.name: i for i in state.items if i.kind == 'OBJECT'}

    def ev(obj):
        return rules.evaluate(rows[obj.name], s)

    for obj in (good, spot1, sun):
        assert ev(obj).status == cv.OK, (obj.name, ev(obj).issues)
    assert ev(spot2).suggestion == "LGT_Spot_TrackLight01_02", ev(spot2).suggestion
    assert ev(wrong_type).issues[0][1] == "Point light named Spot", ev(wrong_type).issues
    assert ev(wrong_type).suggestion == "LGT_Point_DeskLamp01", ev(wrong_type).suggestion
    assert "Should be named after its fixture: LGT_Area_CeilingPanel01" in ev(wrong_name).issues[0][1]
    assert ev(loose).status == cv.WARNING and "outside a light fixture" in ev(loose).issues[0][1]
    assert "is not a light fixture" in ev(on_chair).issues[0][1]
    # The fixture is not named yet: the light follows the name it will get.
    assert ev(under_old).suggestion == "LGT_Point_HallMain01", ev(under_old).suggestion


def test_i18n():
    """Korean UI: messages translated where they are shown; names, codes and forms stay English."""
    from asset_linter import i18n
    saved = i18n.language
    try:
        assert i18n.tr_any("Unknown color 'Xyz'") == "Unknown color 'Xyz'"  # English by default
        i18n.language = lambda: 'KO'
        cases = {
            "Unknown color 'Xyz'": "알 수 없는 색 'Xyz'",
            "'met' should be Met": "'met'은(는) Met여야 함",
            "Missing color: M_Met_Brushed_<Color>_01_Prm": "색 없음: M_Met_Brushed_<Color>_01_Prm",
            "Missing prefix 'SM_FUR_'": "접두사 'SM_FUR_'가 없음",
            "Scale is -1, 1, 1 (mirrored), not 1, 1, 1": "스케일이 -1, 1, 1 (미러), 1, 1, 1이 아님",
            "Origin should be at the center of the bottom face (floor, guessed object)":
                "원점은 아랫면 중심에 있어야 함 (바닥, 추정 오브젝트)",
            "Floor (guessed) · bottom face": "바닥 (추정) · 아랫면",
            "Duplicate numbering ('.001')": "Blender 자동 번호('.001')가 붙음",
            "  Met  ·  Metal": "  Met  ·  금속",
            "Apply to Selected": "선택 항목 적용",
            "AssetName takes the object's number: Chair01": "AssetName에 오브젝트 번호를 넣어야 함: Chair01",
            "Used by 2 objects: AssetName without the number: Door":
                "오브젝트 2개가 사용함: AssetName에서 번호를 빼야 함: Door",
        }
        for english, korean in cases.items():
            assert i18n.tr_any(english) == korean, (english, i18n.tr_any(english))
        # Names never change, even when they look like UI words.
        assert i18n.tr_any("SM_FUR_Chair01") == "SM_FUR_Chair01"
    finally:
        i18n.language = saved


def test_normals():
    """Faces point the way the mesh is seen from: outward, or inward for an interior (a room)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv
    import bmesh
    from asset_linter import normals

    def mesh_object(name, make, location=(0, 0, 0), flip=(), data=None):
        if data is None:
            data = bpy.data.meshes.new(name)
            bm = bmesh.new()
            make(bm)
            bm.faces.ensure_lookup_table()
            for index in flip:
                bm.faces[index].normal_flip()
            bm.to_mesh(data)
            bm.free()
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj.location = location
        return obj

    def cube(size=1.0):
        return lambda bm: bmesh.ops.create_cube(bm, size=size)

    def grid(bm):
        bmesh.ops.create_grid(bm, x_segments=2, y_segments=2, size=1)

    good = mesh_object("SM_ETC_Good01", cube(), (0, 0, 0))
    inside_out = mesh_object("SM_ETC_InsideOut01", cube(), (3, 0, 0), flip=range(6))
    one_face = mesh_object("SM_ETC_OneFace01", cube(), (6, 0, 0), flip=(2,))
    twin = mesh_object("SM_ETC_OneFace01.001", None, (8, 0, 0), data=one_face.data)
    plane = mesh_object("SM_ETC_Plane01", grid, (0, 6, 0), flip=(0,))
    room = mesh_object("SM_STR_Room01", cube(10), (30, 0, 0), flip=range(6))  # seen from inside
    mesh_object("SM_FUR_InRoom01", cube(0.5), (30, 0, 0))                    # something in the room
    outward_room = mesh_object("SM_STR_Hall01", cube(10), (60, 0, 0))
    mesh_object("SM_FUR_InHall01", cube(0.5), (60, 0, 0))
    bpy.context.view_layer.update()

    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    rows = {i.obj.name: i for i in state.items if i.kind == 'NORMALS'}

    def ev(obj):
        return rules.evaluate(rows[obj.name], s)

    assert ev(good).status == cv.OK
    assert ev(inside_out).issues[0][1] == "All faces point inward" and ev(inside_out).suggestion == "Flip 6 faces"
    assert ev(one_face).issues[0][1] == "1 of 6 faces face the wrong way", ev(one_face).issues
    assert ev(plane).issues[0][1] == "1 of 4 faces face the wrong way", ev(plane).issues  # the open grid's minority
    result = normals.check(room)
    assert result.expected == normals.INWARD and result.guessed and ev(room).status == cv.OK  # an interior
    assert ev(outward_room).issues[0][1] == "All faces point outward: an interior is seen from inside"
    # Set by hand: the hall is an object seen from outside after all.
    outward_room[normals.KEY] = normals.OUTWARD
    assert ev(outward_room).status == cv.OK and not normals.check(outward_room).guessed

    # Keep As Is: the normals pass as they are, until the mesh changes or Check Again.
    assert rules.can_keep(rows[one_face.name], s) and not rules.can_keep(rows[good.name], s)
    wrong_before = normals.check(one_face).wrong
    assert rules.keep_as_is(rows[one_face.name], s)
    assert ev(one_face).status == cv.OK and normals.check(one_face).kept and not rules.can_keep(rows[one_face.name], s)
    assert steps.of('NORMALS').info(rows[one_face.name], s).endswith("kept as is")
    assert not normals.fix(one_face)  # a kept mesh is not flipped in bulk
    normals.check_again(one_face)
    assert normals.check(one_face).wrong == wrong_before
    assert rules.keep_as_is(rows[one_face.name], s)
    one_face.data.polygons[0].flip()  # the mesh changed: checked again
    one_face.data.update()
    assert not normals.check(one_face).kept and ev(one_face).status == cv.ERROR
    one_face.data.polygons[0].flip()  # back as kept: the fingerprint matches again
    one_face.data.update()
    assert normals.check(one_face).kept
    normals.check_again(one_face)

    # Fix: the wrong faces turn; the instance shares the mesh and is fixed with it.
    state.stage = 'SCALE'
    assert bpy.ops.asset_linter.apply_suggestion('EXEC_DEFAULT', mode='VISIBLE') == {'FINISHED'}
    rows = {i.obj.name: i for i in state.items if i.kind == 'NORMALS'}
    left = [(n, rules.evaluate(i, s).issues) for n, i in rows.items() if rules.evaluate(i, s).status != cv.OK]
    assert left == [], left
    assert normals.check(twin).wrong == () and normals.check(room).wrong == ()
    # The interior stayed inward: Recalculate Outside alone would have turned it inside out.
    bm = bmesh.new()
    bm.from_mesh(room.data)
    center = sum((v.co for v in bm.verts), room.data.vertices[0].co * 0) / len(bm.verts)
    assert all(f.normal.dot(f.calc_center_median() - center) < 0 for f in bm.faces)
    bm.free()


def test_alike_materials():
    """A material alike enough to an existing one can be swapped for it instead of named."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv
    from asset_linter import similar

    def material(name, color, roughness=0.5, image=None):
        mat = bpy.data.materials.new(name)
        if bpy.app.version < (5, 0, 0):
            mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = roughness
        if image is not None:
            node = mat.node_tree.nodes.new("ShaderNodeTexImage")
            node.image = image
            mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
        return mat

    def mesh_object(name, mat):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        return obj

    keep = material("M_Met_Painted_Yel_01_Prm", (0.9, 0.75, 0.05, 1))
    near = material("yellow paint", (0.9, 0.76, 0.05, 1), roughness=0.52)  # a near copy
    rough = material("yellow rough", (0.9, 0.75, 0.05, 1), roughness=0.9)  # visibly rougher
    red = material("red paint", (0.8, 0.05, 0.05, 1))
    image = bpy.data.images.new("T_Wood", 4, 4)
    textured = material("wood", (1, 1, 1, 1), image=image)
    textured_copy = material("wood copy", (1, 1, 1, 1), image=image)
    other_image = material("wood other", (1, 1, 1, 1), image=bpy.data.images.new("T_Oak", 4, 4))
    chair = mesh_object("SM_FUR_Chair01", near)
    twin = bpy.data.objects.new("SM_FUR_Chair01.001", chair.data)  # an instance shares the slots
    scene.collection.objects.link(twin)
    for name, mat in (("SM_FUR_A01", keep), ("SM_FUR_B01", rough), ("SM_FUR_C01", red),
                      ("SM_FUR_D01", textured), ("SM_FUR_E01", textured_copy), ("SM_FUR_F01", other_image)):
        mesh_object(name, mat)

    prefer = lambda m: naming.material_follows(m, s)  # noqa: E731
    assert [m for m, _ in similar.alike(near, prefer=prefer)] == [keep]
    assert similar.alike(rough) == [] and similar.alike(red) == []
    assert [m for m, _ in similar.alike(textured)] == [textured_copy]  # same image, same values
    assert similar.alike(other_image) == []  # another texture
    assert naming.material_follows(keep, s) and not naming.material_follows(near, s)

    # Packed images (as glTF imports bring them) are told by their contents, not their names.
    def packed(name, value):
        image = bpy.data.images.new(name, 4, 4)
        image.pixels[:] = [value] * 64
        image.pack()
        return image

    glb = material("glb wood", (1, 1, 1, 1), image=packed("Image_0", 0.5))
    glb_again = material("glb wood again", (1, 1, 1, 1), image=packed("Image_0.001", 0.5))
    glb_other = material("glb oak", (1, 1, 1, 1), image=packed("Image_1", 0.2))
    # A node feeding nothing (left over, or an output that isn't active) doesn't make it another material.
    glb_again.node_tree.nodes.new("ShaderNodeTexImage").image = packed("Image_2", 0.9)
    for name, mat in (("SM_FUR_G01", glb), ("SM_FUR_H01", glb_again), ("SM_FUR_I01", glb_other)):
        mesh_object(name, mat)
    assert [m for m, _ in similar.alike(glb)] == [glb_again]
    assert similar.alike(glb_other) == []

    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    rows = {i.mat.name: i for i in state.items if i.kind == 'MATERIAL'}
    assert rows["yellow paint"].similar == keep.name and rows[keep.name].similar == "yellow paint"
    assert rows["red paint"].similar == "" and "alike " + keep.name in rules.info_text(rows["yellow paint"])

    # Use Instead: both instances get the kept material, and the near copy is gone.
    state.stage = 'MATERIALS'
    state.active_index = list(state.items).index(rows["yellow paint"])
    assert bpy.ops.asset_linter.use_material(target=keep.name) == {'FINISHED'}
    assert chair.material_slots[0].material == keep and twin.material_slots[0].material == keep
    assert bpy.data.materials.get("yellow paint") is None
    assert "yellow paint" not in {i.mat.name for i in state.items if i.kind == 'MATERIAL'}
    # Its row is gone: the next row of the step that still has issues is active.
    moved = state.items[state.active_index]
    assert moved.kind in {'MATERIAL', 'TEXTURE'} and rules.evaluate(moved, s, False).status != "OK"

    # Any material named by the convention can be picked by hand, alike or not; others aren't listed.
    assert similar.following(red, s) == [keep] and similar.following(keep, s) == []
    state.active_index = next(i for i, item in enumerate(state.items) if item.kind == 'MATERIAL' and item.mat == red)
    assert bpy.ops.asset_linter.pick_material(target=keep.name) == {'FINISHED'}
    assert bpy.data.objects["SM_FUR_C01"].material_slots[0].material == keep
    assert bpy.data.materials.get("red paint") is None


def test_move_on():
    """Once the active row passes after an action on it, the next row of the step with issues becomes active."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _legacy_names()
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv

    for name in ("SM_A", "SM_B", "SM_C"):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(x, y, z) for x in (-0.2, 0.2) for y in (-0.1, 0.1) for z in (0, 0.5)], [],
                         [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)])
        scene.collection.objects.link(bpy.data.objects.new(name, mesh))
    bpy.context.view_layer.update()
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    state.stage = 'FRONT'

    def active():
        item = state.items[state.active_index]
        return item.kind, item.obj.name

    fronts = [i for i, item in enumerate(state.items) if item.kind == 'FRONT']
    order = [state.items[i].obj.name for i in fronts]
    state.active_index = fronts[0]
    # Nothing to apply (a person has to pick a side): the row stays active.
    assert bpy.ops.asset_linter.apply_suggestion(mode='ACTIVE') == {'FINISHED'} and active() == ('FRONT', order[0])
    assert bpy.ops.asset_linter.set_front(face='+X') == {'FINISHED'}
    assert active() == ('FRONT', order[1]), active()  # picked: on to the next model
    assert bpy.ops.asset_linter.keep_as_is() == {'FINISHED'}
    assert active() == ('FRONT', order[2]), active()  # kept: on to the next
    assert bpy.ops.asset_linter.keep_as_is() == {'FINISHED'}
    assert active() == ('FRONT', order[2]), active()  # the last one: nothing left, it stays


def test_hide_done():
    """Models that passed everything leave the view and come back; what a person hid stays hidden."""
    import tempfile

    from asset_linter import hide_done

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state = scene.asset_linter
    layer = bpy.context.view_layer
    bad_material = bpy.data.materials.new("Open_Material")

    def add(name, material=None):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        if material is not None:
            mesh.materials.append(material)
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        return obj

    done, other, unfinished, painted, mine = (add("Done"), add("Other"), add("Open_Model"),
                                              add("Painted", bad_material), add("Mine"))
    light = bpy.data.objects.new("Lamp", bpy.data.lights.new("Lamp", 'POINT'))
    scene.collection.objects.link(light)
    mine.hide_set(True)
    layer.update()

    real = rules.evaluate

    def stub(item, s, with_suggestion=True):
        name = item.target.name if item.target is not None else "Open"
        return cv.Evaluation(cv.ERROR if name.startswith("Open") else cv.OK, [], "")

    rules.evaluate = stub
    try:
        assert bpy.ops.asset_linter.scan() == {'FINISHED'}
        state.active_index = next(i for i, x in enumerate(state.items) if x.kind == 'OBJECT' and x.obj == unfinished)
        done.select_set(True)
        state.hide_done = True
        assert done.hide_get() and other.hide_get()
        assert not unfinished.hide_get() and not painted.hide_get()  # its material is not done
        assert not light.hide_get()

        # The row picked stays visible, even when its model is done.
        state.active_index = next(i for i, x in enumerate(state.items) if x.kind == 'OBJECT' and x.obj == done)
        assert not done.hide_get() and unfinished.hide_get() is False
        state.active_index = next(i for i, x in enumerate(state.items) if x.kind == 'OBJECT' and x.obj == unfinished)
        assert done.hide_get()

        # Fixed: the model joins the hidden ones. A scan sees all of them and hides them again.
        bad_material.name = "Fine_Material"
        hide_done.refresh(bpy.context, state)
        assert painted.hide_get()
        with hide_done.suspended(bpy.context):
            assert not done.hide_get() and not painted.hide_get() and mine.hide_get()
            assert done.select_get()  # the selection comes back with it
        assert done.hide_get() and painted.hide_get()
        assert bpy.ops.asset_linter.scan() == {'FINISHED'} and other.hide_get()  # the first row (Done) is active

        path = os.path.join(tempfile.mkdtemp(), "hide_done.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        assert other.hide_get()  # back after saving

        state.hide_done = False
        assert not done.hide_get() and not painted.hide_get() and not other.hide_get()
        assert mine.hide_get()  # a person hid this one
        assert "_asset_linter_done" not in done
    finally:
        rules.evaluate = real

    bpy.ops.wm.open_mainfile(filepath=path)
    saved = bpy.data.objects["Done"]
    assert not saved.hide_get() and "_asset_linter_done" not in saved and bpy.data.objects["Mine"].hide_get()
    assert not bpy.context.scene.asset_linter.hide_done


def test_spatial_empties():
    """Empties named by a spatial prefix are the spatial hierarchy, even before they have an ifc_class."""
    from asset_linter import hierarchy, inventory

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv
    tree = (("PRJ_LGHomeRobotPart2", None, "IfcProject"), ("SITE_01", "PRJ_LGHomeRobotPart2", "IfcSite"),
            ("BLDG_01", "SITE_01", "IfcBuilding"), ("LV_B1F", "BLDG_01", "IfcBuildingStorey"),
            ("SPC_Entrance", "LV_B1F", "IfcSpace"), ("SPC_Kitchen01", "LV_B1F", "IfcSpace"))
    for name, parent, _ifc in tree:
        empty = bpy.data.objects.new(name, None)
        scene.collection.objects.link(empty)
        empty.parent = bpy.data.objects.get(parent) if parent else None
    mesh = bpy.data.meshes.new("SM_FUR_Shelf01")
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    shelf = bpy.data.objects.new("SM_FUR_Shelf01", mesh)
    scene.collection.objects.link(shelf)
    shelf.parent = bpy.data.objects["SPC_Entrance"]
    state.scope = 'SCENE'
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    rows = {i.obj.name: i for i in state.items if i.kind == 'OBJECT'}

    # No errors, only the missing class; Apply sets it and leaves every name alone.
    for name, _parent, ifc in tree:
        evaluation = rules.evaluate(rows[name], s)
        assert evaluation.status == cv.WARNING, (name, evaluation.issues)
        assert evaluation.suggestion == f"ifc_class = {ifc}", evaluation.suggestion
    assert inventory.row(shelf, [])[9] == "SPC_Entrance"  # recognized before Apply too
    for name, _parent, ifc in tree:
        assert rules.apply_fix(rows[name], s)
        target = bpy.data.objects[name]
        assert target.name == name and target["ifc_class"] == ifc
        assert rules.evaluate(rows[name], s).status == cv.OK, rules.evaluate(rows[name], s).issues

    # Forms that stay wrong, a mesh with the prefix, and a class set on purpose.
    for name, ifc in (("SPC_entrance", "IfcSpace"), ("BLDG_Dong", "IfcBuilding"), ("LV_Base", "IfcBuildingStorey"),
                      ("SITE_A", "IfcSite")):
        empty = bpy.data.objects.new(name, None)
        scene.collection.objects.link(empty)
        empty["ifc_class"] = ifc
        assert bpy.ops.asset_linter.scan() == {'FINISHED'}
        row = next(i for i in state.items if i.kind == 'OBJECT' and i.obj == empty)
        assert rules.evaluate(row, s).status == cv.ERROR, name
    prefixed_mesh = bpy.data.objects.new("SPC_Mesh", mesh)
    other = bpy.data.objects.new("SPC_Marker", None)
    other["ifc_class"] = "IfcSensor"
    assert hierarchy.spatial_class(prefixed_mesh) is None and hierarchy.spatial_class(other) is None


def test_texture_files():
    """A texture's file can be copied under the image's name; the original is kept, nothing overwritten."""
    import os
    import tempfile
    from asset_linter import texfile

    bpy.ops.wm.read_factory_settings(use_empty=True)
    folder = tempfile.mkdtemp()
    os.makedirs(os.path.join(folder, "textures"))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(folder, "scene.blend"))

    def png(name, value):
        image = bpy.data.images.new(name, 4, 4)
        image.pixels[:] = [value] * 64
        image.filepath_raw = os.path.join(folder, "textures", name + ".png")
        image.file_format = 'PNG'
        image.save()
        bpy.data.images.remove(image)
        return os.path.join(folder, "textures", name + ".png")

    old = png("wood_diffuse", 0.5)
    image = bpy.data.images.load(old)
    image.filepath = bpy.path.relpath(old)
    image.name = "T_Wood_BC.png"
    assert texfile.mismatch(image) == ("wood_diffuse.png", "T_Wood_BC.png")
    new = texfile.match(image)
    assert new and os.path.isfile(new) and os.path.isfile(old)  # a copy: the original stays
    assert image.filepath.startswith("//") and image.filepath.replace("\\", "/") == "//textures/T_Wood_BC.png"
    assert texfile.mismatch(image) is None
    assert tuple(image.size) == (4, 4)

    # Never overwrite another file of that name; one with the same bytes is simply used.
    other = bpy.data.images.load(png("oak_diffuse", 0.2))
    other.name = "T_Wood_BC.001"  # numbering is not part of the file name
    assert texfile.mismatch(other) is None and texfile.match(other) is None
    assert other.filepath.endswith("oak_diffuse.png")
    same = bpy.data.images.load(old, check_existing=False)
    same.name = "T_Wood_BC.002"
    assert texfile.match(same) == new
    # Packed images have no file of their own.
    packed = bpy.data.images.new("T_Packed_BC", 4, 4)
    packed.pack()
    assert texfile.mismatch(packed) is None

    # In the sheet: the row warns about the file name, and Apply copies it.
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv
    tex = bpy.data.images.load(png("maple_col", 0.7))
    tex.name = "T_Wood_BC"
    mat = bpy.data.materials.new("M_Wod_Maple_Brn_01_Tex")
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = tex
    bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    mesh = bpy.data.meshes.new("SM_Board")
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    mesh.materials.append(mat)
    scene.collection.objects.link(bpy.data.objects.new("SM_Board", mesh))
    state.scope = 'SCENE'
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    row = next(i for i in state.items if i.kind == 'TEXTURE' and i.image == tex)
    messages = [m for _, m in rules.evaluate(row, s).issues]
    assert any(m.startswith("File name 'maple_col.png'") for m in messages), messages
    suggestion = rules.evaluate(row, s).suggestion  # the name is fixed first, then the file follows it
    assert rules.apply_fix(row, s)
    assert tex.name == (suggestion or "T_Wood_BC"), (tex.name, suggestion)
    assert tex.filepath.replace("\\", "/").endswith("/" + texfile.wanted_name(tex)), tex.filepath
    assert os.path.isfile(os.path.join(folder, "textures", texfile.wanted_name(tex)))
    assert not any(m.startswith("File name") for _, m in rules.evaluate(row, s).issues)
    assert os.path.isfile(os.path.join(folder, "textures", "maple_col.png"))


def test_qt_only():
    """With the Qt window closed nothing checks rows; while it is open, a real mesh change still reaches them."""
    import bmesh

    from asset_linter import normals, ui
    from asset_linter.properties import ASSETLINTER_Conventions

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv

    def cube(name, location, flip=()):
        mesh = bpy.data.meshes.new(name)
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1)
        bm.faces.ensure_lookup_table()
        for index in flip:
            bm.faces[index].normal_flip()
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        obj.location = location
        return obj

    good = cube("SM_ETC_Good01", (0, 0, 0))
    bad = cube("SM_ETC_Bad01", (3, 0, 0), flip=(1,))
    bpy.context.view_layer.update()
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}

    # The Blender panel only opens the window, whatever the sheet holds.
    class Recorder:
        def __init__(self):
            self.calls = []

        def operator(self, idname, **_kwargs):
            self.calls.append(idname)

        def label(self, **_kwargs):
            self.calls.append("label")

    panel = type("Panel", (), {"layout": Recorder()})()
    evaluate = rules.evaluate
    rules.evaluate = lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("the panel checked a row"))
    try:
        ui._LauncherPanel.draw(panel, bpy.context)
    finally:
        rules.evaluate = evaluate
    assert len(panel.layout.calls) == 1
    assert not any(getattr(h, "__module__", "").startswith("asset_linter")
                   for h in bpy.app.handlers.depsgraph_update_post)
    assert not hasattr(bpy.types, "ASSETLINTER_UL_sheet")

    # Every convention setting has a place in the Qt window.
    source = open(os.path.join(os.path.dirname(asset_linter.__file__), "qt_conventions.py"), encoding="utf-8").read()
    missing = [key for key in ASSETLINTER_Conventions.__annotations__ if f'"{key}"' not in source]
    assert missing == [], missing

    # Shown without reading a single mesh again.
    read = []
    real = normals._signature
    normals._signature = lambda mesh: (read.append(mesh.name), real(mesh))[1]
    try:
        with normals.cached():
            assert len(normals.check(bad).wrong) == 1 and normals.check(good).wrong == ()
        assert read == []
        # What fixes and the export read is never the remembered one.
        normals.check(bad)
        assert read == [bad.data.name]
    finally:
        normals._signature = real

    # A depsgraph update reporting new geometry is what ends the trust.
    good.data.polygons[0].flip()
    good.data.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()
    normals.forget(good.data)  # what the sheet's handler does for a mesh the depsgraph reports
    with normals.cached():
        assert len(normals.check(good).wrong) == 1


asset_linter.register()
failed = False
for test in (test_conventions, test_blender, test_export_objects, test_flatten, test_bake_export, test_isolate,
             test_hierarchy, test_origin, test_front, test_scale, test_guid, test_categories, test_materials, test_lights, test_i18n, test_normals,
             test_alike_materials, test_move_on, test_texture_files, test_spatial_empties, test_hide_done, test_qt_only):
    try:
        test()
        print(f"PASS {test.__name__}")
    except Exception:
        failed = True
        print(f"FAIL {test.__name__}")
        traceback.print_exc()
asset_linter.unregister()
sys.exit(1 if failed else 0)
