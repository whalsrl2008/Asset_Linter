"""Run with:  Blender -b --factory-startup --python tests/run_tests.py"""

import os
import sys
import traceback

import bpy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asset_linter  # noqa: E402
from asset_linter import conventions as cv  # noqa: E402
from asset_linter import rules  # noqa: E402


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
    assert cv.suggest("wood_floor_nor_gl_4k.png", tex, drop_words=rules.TEXTURE_WORDS) == "T_WoodFloor_N"
    assert cv.suggest("Wood", cv.Rule("t_", "", 'SNAKE')) == "t_wood"
    orm = cv.Rule("T_", "_ORM", 'PASCAL')
    assert cv.suggest("ORM_metal", orm, drop_words=rules.TEXTURE_WORDS) == "T_Metal_ORM"


def _image(name):
    image = bpy.data.images.new(name, 8, 8)
    return image


def build_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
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
    return materials


def test_flatten():
    from asset_linter import flatten

    materials = _flatten_scene()

    def messages(name):
        return [(i.severity, i.message) for i in flatten.check(materials[name])]

    assert messages("Direct") == [], messages("Direct")
    assert messages("Packed") == [], messages("Packed")
    assert messages("HueSat") == [(cv.ERROR, "Base Color: Hue/Saturation/Value not exported")], messages("HueSat")
    assert messages("TwoAdjust") == [
        (cv.ERROR, "Base Color: Brightness/Contrast, Hue/Saturation/Value not exported")], messages("TwoAdjust")
    assert messages("Bump") == [(cv.ERROR, "Normal: Bump height is exported as a normal map")]
    assert messages("Noise") == [(cv.ERROR, "Base Color: Noise Texture not exported")], messages("Noise")
    assert messages("Subsurface") == [(cv.WARNING, "Subsurface Radius: input is not exported")]
    assert [s for s, _ in messages("Diffuse")] == [cv.WARNING], messages("Diffuse")
    assert flatten.check(materials["HueSat"])[0].node_name == "HSV"

    scene = bpy.context.scene
    state, s = scene.asset_linter, scene.asset_linter_conv
    assert bpy.ops.asset_linter.scan() == {'FINISHED'}
    flat = {i.target.name: rules.evaluate(i, s).status for i in state.items if i.kind == 'FLATTEN'}
    assert flat["M_Direct"] == cv.OK and flat["M_HueSat"] == cv.ERROR, flat
    assert state.stage == 'EXPORT'  # names are all fine, so the sheet opens on step 3
    assert {state.items[i].kind for i in rules.visible_indices(state, s)} == {'FLATTEN'}

    path = os.path.join(bpy.app.tempdir, "flatten.usdz")
    try:
        bpy.ops.asset_linter.export_usdz('EXEC_DEFAULT', filepath=path)
        raise AssertionError("export should be refused while materials are not flat")
    except RuntimeError as error:  # an ERROR report raises in scripts
        assert "Fix the errors first (Export)" in str(error), error
    assert not os.path.exists(path)
    assert bpy.ops.asset_linter.export_usdz('EXEC_DEFAULT', filepath=path, export_anyway=True) == {'FINISHED'}
    assert os.path.getsize(path) > 0


asset_linter.register()
failed = False
for test in (test_conventions, test_blender, test_export_objects, test_flatten):
    try:
        test()
        print(f"PASS {test.__name__}")
    except Exception:
        failed = True
        print(f"FAIL {test.__name__}")
        traceback.print_exc()
asset_linter.unregister()
sys.exit(1 if failed else 0)
