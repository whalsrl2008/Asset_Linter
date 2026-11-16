"""Builds examples/checklist.blend: every step of the linter and every case it knows, one collection per step.

Each object is named for the case it shows; the text block "Checklist" (Text Editor) lists what the linter
should report for it and what Fix / Apply should do. Image files are written to examples/checklist_files/
so the file name, folder and packing checks have real files to look at.

Run with:  Blender -b --factory-startup --python examples/make_checklist.py
"""

import os
import shutil

import bpy
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "checklist.blend")
FILES = os.path.join(HERE, "checklist_files")
TEXTURES = os.path.join(FILES, "03_Textures")
ELSEWHERE = os.path.join(FILES, "downloads")

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.world = bpy.data.worlds.new("World")
shutil.rmtree(FILES, ignore_errors=True)
os.makedirs(TEXTURES)
os.makedirs(ELSEWHERE)

NOTES = []  # (section, object, what the linter should say)
SECTIONS = {}


def section(title, intro):
    collection = bpy.data.collections.new(title)
    scene.collection.children.link(collection)
    SECTIONS[title] = intro
    return collection


def note(collection, name, expected):
    NOTES.append((collection.name, name, expected))


def box_mesh(name, size=(0.4, 0.4, 0.4), origin="bottom"):
    """A box whose origin sits at the bottom center (default), the center, the top center or a corner."""
    sx, sy, sz = size
    z0 = {"bottom": 0.0, "center": -sz / 2, "top": -sz, "corner": 0.0}[origin]
    x0, y0 = (0.0, 0.0) if origin == "corner" else (-sx / 2, -sy / 2)
    verts = [(x0 + x * sx, y0 + y * sy, z0 + z * sz) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.uv_layers.new(name="UVMap")
    return mesh


def obj(name, collection, location, data=None, ifc=None, front=True, **box):
    """An object in the collection; meshes get their front set, so the Front step only shows its own cases."""
    if data is None and box is not None:
        data = box_mesh(name, **box)
    o = bpy.data.objects.new(name, data)
    collection.objects.link(o)
    o.location = location
    if ifc:
        o["ifc_class"] = ifc
    if front and isinstance(data, bpy.types.Mesh):
        data["front_axis"] = "-Y"
    return o


def empty(name, collection, location, ifc=None, size=0.5):
    o = bpy.data.objects.new(name, None)
    collection.objects.link(o)
    o.location = location
    o.empty_display_size = size
    if ifc:
        o["ifc_class"] = ifc
    return o


def light(name, collection, kind, parent=None, location=(0, 0, 0)):
    o = bpy.data.objects.new(name, bpy.data.lights.new(name, kind))
    collection.objects.link(o)
    o.parent = parent
    o.location = location
    return o


def material(name, color=(0.8, 0.8, 0.8, 1)):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    mat.diffuse_color = color
    bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    bsdf.inputs["Base Color"].default_value = color
    return mat


def bsdf_of(mat):
    return next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')


def image_file(name, folder, color, file_name=None, pack=False):
    """An image saved to disk as PNG (file name = image name unless given), then loaded from that file."""
    img = bpy.data.images.new(name, 32, 32)
    img.generated_color = color
    path = os.path.join(folder, (file_name or name) + ".png")
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    img.source = 'FILE'
    img.reload()
    if pack:
        img.pack()
    return img


def texture(mat, img, target, x=-600, y=300):
    tree, bsdf = mat.node_tree, bsdf_of(mat)
    node = tree.nodes.new("ShaderNodeTexImage")
    node.image = img
    node.location = (x, y)
    if target == 'NORMAL':
        normal = tree.nodes.new("ShaderNodeNormalMap")
        tree.links.new(node.outputs["Color"], normal.inputs["Color"])
        tree.links.new(normal.outputs["Normal"], bsdf.inputs["Normal"])
    elif target in {'ORM', 'MRA'}:
        img.colorspace_settings.name = 'Non-Color'
        split = tree.nodes.new("ShaderNodeSeparateColor")
        tree.links.new(node.outputs["Color"], split.inputs["Color"])
        tree.links.new(split.outputs["Green"], bsdf.inputs["Roughness"])
        metal = "Blue" if target == 'ORM' else "Red"
        tree.links.new(split.outputs[metal], bsdf.inputs["Metallic"])
    elif target is not None:
        tree.links.new(node.outputs["Color"], bsdf.inputs[target])
    return node


# MARK: 1 Scale ----------------------------------------------------------------------------------------------
c = section("1 Geometry", "Geometry 단계: 스케일이 1, 1, 1이 아닌 오브젝트와 잘못된 쪽을 향한 면(노멀). "
                          "Fix는 스케일을 데이터에 굽거나 면을 뒤집음(화면상 변화 없음).")
X = 20
obj("SM_ETC_ScaleOk01", c, (X, 0, 0))
note(c, "SM_ETC_ScaleOk01", "OK")
o = obj("SM_ETC_ScaleNonUniform01", c, (X + 1, 0, 0))
o.scale = (2, 1, 0.5)
note(c, "SM_ETC_ScaleNonUniform01", "오류 'Scale is 2, 1, 0.5' → Fix 후 OK, 크기 그대로 (Reset to 1, 1, 1을 누르면 0.4 m 상자로 줄어듦)")
o = obj("SM_ETC_ScaleMirror01", c, (X + 2, 0, 0))
o.scale = (-1, 1, 1)
note(c, "SM_ETC_ScaleMirror01", "오류 '(mirrored)' → Fix 후 노멀도 바로잡힘")
twin = obj("SM_ETC_ScaleTwin01", c, (X + 3, 0, 0))
twin.scale = (2, 2, 2)
o = obj("SM_ETC_ScaleTwin01.001", c, (X + 4, 0, 0), data=twin.data)
o.scale = (2, 2, 2)
note(c, "SM_ETC_ScaleTwin01 (+ .001)", "인스턴스 둘 다 2배: 한 줄(×2)로 묶임 → Fix 한 번에 둘 다 1")
mixed = obj("SM_ETC_ScaleMixed01", c, (X + 5, 0, 0))
mixed.scale = (2, 2, 2)
obj("SM_ETC_ScaleMixed01.001", c, (X + 6, 0, 0), data=mixed.data)
note(c, "SM_ETC_ScaleMixed01", "오류 'Instances at different scales' → 일괄 Fix 없음. 상세 패널의 "
                                "Make Single User & Apply(스케일별로 메시 분리 후 적용, 화면 그대로) 또는 "
                                "Reset to 1, 1, 1(값만 1로, 크기가 바뀜)")
rig = obj("SKEL_ScaleRig01", c, (X + 7, 0, 0), data=bpy.data.armatures.new("ScaleRig"))
rig.scale = (2, 2, 2)
note(c, "SKEL_ScaleRig01", "오류 'Armature: apply its scale by hand' → 자동 Fix 없음")
group = empty("ScaleGroup01", c, (X + 8, 0, 0))
group.scale = (3, 3, 3)
kid = obj("SM_ETC_ScaleChild01", c, (0, 0, 0))
kid.parent = group
note(c, "ScaleGroup01", "Empty 스케일 3 → Fix: 표시 크기 ×3, 자식(SM_ETC_ScaleChild01)은 제자리")


def flipped(name, size=(0.4, 0.4, 0.4), faces=None, plane=False):
    """A box (or a 2x2 plane) with some faces turned the wrong way."""
    import bmesh
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    if plane:
        bmesh.ops.create_grid(bm, x_segments=2, y_segments=2, size=0.5)
    else:
        bmesh.ops.create_cube(bm, size=1)
        bmesh.ops.scale(bm, vec=size, verts=bm.verts)
        bmesh.ops.translate(bm, vec=(0, 0, size[2] / 2), verts=bm.verts)
    bm.faces.ensure_lookup_table()
    for index in (range(len(bm.faces)) if faces is None else faces):
        bm.faces[index].normal_flip()
    bm.to_mesh(mesh)
    bm.free()
    mesh.uv_layers.new(name="UVMap")
    return mesh


Y = -4  # the normals cases, a row behind the scale ones
obj("SM_ETC_NormalsInsideOut01", c, (X, Y, 0), data=flipped("InsideOut"))
note(c, "SM_ETC_NormalsInsideOut01", "오류 'All faces point inward' → Fix로 6면 모두 뒤집음")
mixed_mesh = flipped("Mixed", faces=(2,))
obj("SM_ETC_NormalsMixed01", c, (X + 1, Y, 0), data=mixed_mesh)
obj("SM_ETC_NormalsMixed01.001", c, (X + 2, Y, 0), data=mixed_mesh)
note(c, "SM_ETC_NormalsMixed01 (+ .001)", "오류 '1 of 6 faces face the wrong way', 한 줄(×2) → Fix 한 번에 두 인스턴스")
obj("SM_ETC_NormalsPlane01", c, (X + 3, Y, 0), data=flipped("Plane", faces=(0,), plane=True))
note(c, "SM_ETC_NormalsPlane01", "열린 메시: 이웃과 반대인 면 1개만 오류 '1 of 4 faces …' (넓은 쪽 방향으로 맞춤)")
obj("SM_STR_NormalsRoom01", c, (X + 6, Y - 4, 0), data=flipped("Room", size=(4, 4, 3)))
obj("SM_FUR_NormalsInRoom01", c, (X + 6, Y - 4, 0))
note(c, "SM_STR_NormalsRoom01", "OK: 노멀이 안쪽인 방. 가구를 안에 품고 있어 실내로 추정 (상세 패널 Normals: Auto (inward))")
obj("SM_STR_NormalsHall01", c, (X + 12, Y - 4, 0), data=flipped("Hall", size=(4, 4, 3), faces=()))
obj("SM_FUR_NormalsInHall01", c, (X + 12, Y - 4, 0))
note(c, "SM_STR_NormalsHall01", "오류 'All faces point outward: an interior …' (가구를 품은 방인데 바깥쪽). "
                               "밖에서 보는 물체라면 상세 패널 Normals를 Outward로 → OK")

# MARK: 2 Origin ---------------------------------------------------------------------------------------------
c = section("2 Origin", "Origin 단계: mount(바닥/벽/천장) 규칙. 미리보기의 27개 점을 클릭하면 원점을 직접 지정.")
X = 30
obj("SM_STR_OriginTest01_Wall01", c, (X + 3, 2.1, 0), size=(8, 0.2, 3), ifc="IfcWall")
obj("SM_ETC_OriginCenter01", c, (X, 0, 0.2), origin="center")
note(c, "SM_ETC_OriginCenter01", "경고 '…bottom face (floor, guessed)' → Fix로 아랫면 중심")
obj("SM_LIT_OriginCeiling01", c, (X + 1, 0, 2.8), origin="top")
note(c, "SM_LIT_OriginCeiling01", "OK (윗면 중심 → 천장 물체로 추정)")
obj("SM_ELE_OriginSwitch01", c, (X + 2, 1.95, 1.2), size=(0.08, 0.1, 0.12), origin="center")
note(c, "SM_ELE_OriginSwitch01", "경고 (벽 옆, 원점이 가운데 → 벽 물체로 추정) → Fix로 벽에 닿는 옆면 중심")
o = obj("SM_ELE_OriginSocket01", c, (X + 3, 2.0, 0.3), size=(0.08, 0.1, 0.08), origin="center")
o["mount"] = "wall"
o.data.transform(Matrix.Translation((0, -0.05, 0)))
note(c, "SM_ELE_OriginSocket01", "OK (mount=wall, 원점이 벽 쪽 옆면)")
o = obj("SM_ETC_OriginMount01", c, (X + 4, 0, 0.4), origin="top")
o["mount"] = "floor"
note(c, "SM_ETC_OriginMount01", "경고 (mount=floor인데 원점이 윗면) → Mount 콤보에서 Auto로 바꾸면 OK(천장)")
o = obj("SM_ETC_OriginManual01", c, (X + 5, 0, 0), origin="corner")
o.data["origin_manual"] = True
note(c, "SM_ETC_OriginManual01", "OK 'Set by hand · bottom -X -Y corner' → Back to Auto 누르면 경고로 바뀜")
twin = obj("SM_ETC_OriginTwin01", c, (X + 6, 0, 0.2), origin="center")
obj("SM_ETC_OriginTwin01.001", c, (X + 7, 0, 0.2), data=twin.data)
note(c, "SM_ETC_OriginTwin01 (+ .001)", "경고, 한 줄(×2) → Fix 한 번에 두 인스턴스 모두 (화면상 변화 없음)")

# MARK: 3 Hierarchy ------------------------------------------------------------------------------------------
c = section("3 Hierarchy", "Hierarchy 단계: 바닥(SM_STR_*_Floor*) 위 오브젝트를 공간 Empty(SPC_)로 묶기.")
living = obj("SM_STR_Living01_Floor", c, (0, 0, 0), size=(6, 6, 0.0))
kitchen = obj("SM_STR_Kitchen01_Floor", c, (8, 0, 0), size=(4, 4, 0.0))
upper = obj("SM_STR_Upper01_Floor", c, (0, 0, 3), size=(6, 6, 0.0))
note(c, "SM_STR_*_Floor (3장)", "경고 'Floor plane not grouped yet' + 'No ifc_class yet' → Group으로 SPC_Living01 등 생성, IfcSlab")
obj("SM_STR_Living01_Wall01", c, (0, 3.1, 0), size=(6, 0.2, 3))
note(c, "SM_STR_Living01_Wall01", "경고 'Wall without an ifc_class' → Set으로 IfcWall")
chair = obj("SM_FUR_HierChair01", c, (1, 1, 0), ifc="IfcFurniture")
leg = obj("SM_FUR_HierLeg01", c, (0, 0, 0), size=(0.05, 0.05, 0.4))
leg.parent = chair
note(c, "SM_FUR_HierChair01", "'Stands on SM_STR_Living01_Floor' → Group (자식 다리는 따라감, 따로 줄 없음)")
obj("SM_FUR_HierTable01", c, (8, 0.5, 0), ifc="IfcFurniture")
note(c, "SM_FUR_HierTable01", "주방 바닥 → SPC_Kitchen01")
obj("SM_LIT_HierLamp01", c, (-1, -1, 2.9), origin="top", size=(0.4, 0.4, 0.1), ifc="IfcLightFixture")
note(c, "SM_LIT_HierLamp01", "위층 바닥 아래 천장 조명 → 아래층(SPC_Living01)에 속함")
obj("SM_FUR_HierDesk01", c, (1, -1, 3), ifc="IfcFurniture")
note(c, "SM_FUR_HierDesk01", "위층 → SPC_Upper01")
obj("SM_ETC_HierOutside01", c, (0, 7, 0))
note(c, "SM_ETC_HierOutside01", "바닥 밖 → OK 'Not on a floor plane'")
stray = obj("SM_ETC_HierStray01", c, (2, -2, 0))
stray.data.transform(Matrix.Translation((3, 0, 0)))
note(c, "SM_ETC_HierStray01", "원점이 지오메트리에서 3 m 떨어짐 → Origin 단계 경고, Hierarchy는 'fix it in the Origin step first'")
note(c, "(2 Origin의 오브젝트들)", "원점이 고쳐지기 전에는 여기서도 'Origin not fixed yet' 경고 → Origin 단계 Fix 후 사라짐")

# MARK: 4 Front ----------------------------------------------------------------------------------------------
c = section("4 Front", "Front 단계: 미리보기에서 옆면을 클릭해 전면 지정(전면 축 -Y). 메시만 돌고 화면은 그대로.")
X = 40
obj("SM_STR_FrontTest01_Wall01", c, (X + 2, 2.1, 0), size=(8, 0.2, 3), ifc="IfcWall")
sofa_mesh = box_mesh("FrontSofa", size=(0.9, 1.8, 0.5))
sofa = obj("SM_FUR_FrontSofa01", c, (X, 0, 0), data=sofa_mesh, front=False)
obj("SM_FUR_FrontSofa01.001", c, (X, -2.5, 0), data=sofa_mesh, front=False)
note(c, "SM_FUR_FrontSofa01 (+ .001)", "경고 'Front not set' → 미리보기에서 옆면 클릭(인스턴스도 같이), 다음 미지정 모델로 이동")
o = obj("SM_ELE_FrontSwitch01", c, (X + 1, 2.0, 1.2), size=(0.08, 0.1, 0.12), origin="center", front=False)
o["mount"] = "wall"
o.data.transform(Matrix.Translation((0, -0.05, 0)))  # origin on the side against the wall
note(c, "SM_ELE_FrontSwitch01", "경고 + 'Front -Y, away from the wall' → 일괄 Apply로 자동 지정 (파란 점선 Suggested)")
o = obj("SM_FUR_FrontStale01", c, (X + 3, 0, 0), front=False)
o.data["front_axis"] = "+Y"
note(c, "SM_FUR_FrontStale01", "경고 'Front was set facing +Y' → Fix로 새 축에 맞게 회전")
obj("SM_FUR_FrontDone01", c, (X + 4, 0, 0))
note(c, "SM_FUR_FrontDone01", "OK (전면 지정됨)")

# MARK: 5 Objects --------------------------------------------------------------------------------------------
c = section("5 Objects", "Objects 단계: <타입>_<분류>_<이름><번호>[_<부위>]. 번호 자릿수는 Number Digits(기본 2).")
X, i = 50, 0


def named(name, expected, **kw):
    global i
    o = obj(name, c, (X + (i % 6), (i // 6) * 1.5, 0), **kw)
    note(c, name, expected)
    i += 1
    return o


chair = named("SM_FUR_NameChair01", "OK", ifc="IfcFurniture")
o = obj("SM_FUR_NameChair01.001", c, (X, -1.5, 0), data=chair.data, ifc="IfcFurniture")
note(c, "SM_FUR_NameChair01.001", "OK (Alt+D 인스턴스의 .001은 허용)")
o = obj("chair copy", c, (X + 1, -1.5, 0), data=chair.data)
note(c, "chair copy", "오류 → 제안 SM_FUR_NameChair01.002 (인스턴스는 한 이름)")
named("SM_STR_Room01_Wall", "OK (부위 하나)", ifc="IfcWall")
named("SM_APP_AirPurifier01", "OK", ifc="IfcElectricAppliance")
named("SM_FUR_Sofa", "오류 'Should be <Name><2-digit number>' → SM_FUR_Sofa01", ifc="IfcFurniture")
named("SM_APP_Desk01", "오류 'Category APP does not match ifc_class IfcFurniture (FUR)' → SM_FUR_Desk01",
      ifc="IfcFurniture")
named("SM_Bed01", "오류 'Missing category code' → 단어(Bed)로 FUR 추정: SM_FUR_Bed01")
named("SM_XYZ_Lamp01", "오류 'Missing category code' → 단어(Lamp)로 SM_LIT_XYZLamp01")
named("SM_FUR_Stool100", "오류 (번호 3자리) → Number Digits를 3으로 바꾸면 OK", ifc="IfcFurniture")
named("LT_Lobby_Main", "오류 (예전 접두사) → SM_LIT_LobbyMain01", ifc="IfcLightFixture")
named("Ceiling", "오류 → 단어로 STR 추정: SM_STR_Ceiling01")
named("WallLamp", "오류 → 뒤쪽 단어 우선: SM_LIT_WallLamp01")
named("의자", "오류 'Non-ASCII' → 영문으로 바꿀 수 없어 SM_ETC_Asset01 (직접 이름 지어야 함)")
named("SM_FUR_Table01.001", "경고 'Duplicate numbering' (인스턴스가 아님)", ifc="IfcFurniture")
named("SM_STR_hall01_ceiling", "오류 → SM_STR_Hall01_Ceiling (부위 유지)")
named("SM_STR_Room01_Wall01_Top", "오류 (부위 2단계) → SM_STR_Room01_Wall01Top", ifc="IfcWall")
empty("BLDG_Dong101", c, (X, 6, 0), ifc="IfcBuilding")
note(c, "BLDG_Dong101", "OK (공간 계층 번호는 자릿수 검사 안 함)")
empty("LV_Floor12", c, (X + 1, 6, 0), ifc="IfcBuildingStorey")
note(c, "LV_Floor12", "OK")
empty("SPC_Unit1203", c, (X + 2, 6, 0), ifc="IfcSpace")
note(c, "SPC_Unit1203", "OK")
empty("SPC_Lobby", c, (X + 3, 6, 0), ifc="IfcSpace")
note(c, "SPC_Lobby", "오류 (번호 없음) → SPC_Lobby01")
cam = obj("CAM_Main01", c, (X + 4, 6, 1), data=bpy.data.cameras.new("Main"))
note(c, "CAM_Main01", "OK")
obj("Camera", c, (X + 5, 6, 1), data=bpy.data.cameras.new("Camera"))
note(c, "Camera", "오류 → CAM_Camera01")
rig = obj("SKEL_Rig01", c, (X, 8, 0), data=bpy.data.armatures.new("Rig"))
note(c, "SKEL_Rig01", "OK")
body = obj("SK_ETC_Body01", c, (X + 1, 8, 0))
body.modifiers.new("Armature", 'ARMATURE').object = rig
note(c, "SK_ETC_Body01", "OK (아마추어로 변형되는 메시)")
body = obj("Body", c, (X + 2, 8, 0))
body.modifiers.new("Armature", 'ARMATURE').object = rig
note(c, "Body", "오류 → SK_ETC_Body02 (SK_ 접두사)")

# MARK: 6 Lights ---------------------------------------------------------------------------------------------
c = section("6 Lights", "조명: 조명기구 메시 SM_LIT_… 아래 Light 오브젝트 LGT_<종류>_<조명기구 이름>[_NN]. "
                        "Sun만 단독 허용. (Objects 단계에서 검사)")
X = 60
bulb = obj("SM_LIT_LightBulb01", c, (X, 0, 2), ifc="IfcLightFixture", size=(0.2, 0.2, 0.3), origin="top")
light("LGT_Point_LightBulb01", c, 'POINT', bulb, (0, 0, -0.2))
note(c, "LGT_Point_LightBulb01", "OK (조명기구 하나에 Light 하나)")
track = obj("SM_LIT_TrackLight01", c, (X + 1, 0, 2), size=(0.6, 0.1, 0.1), origin="top")
light("LGT_Spot_TrackLight01_01", c, 'SPOT', track, (-0.2, 0, -0.1))
light("spot b", c, 'SPOT', track, (0.2, 0, -0.1))
note(c, "spot b", "오류 → LGT_Spot_TrackLight01_02 (Light 여럿이면 번호)")
lamp = obj("SM_LIT_DeskLamp01", c, (X + 2, 0, 0))
light("LGT_Spot_DeskLamp01", c, 'POINT', lamp, (0, 0, 0.3))
note(c, "LGT_Spot_DeskLamp01", "오류 'Point light named Spot' → LGT_Point_DeskLamp01")
panel = obj("SM_LIT_CeilingPanel01", c, (X + 3, 0, 2.9), origin="top", size=(0.6, 0.6, 0.05))
light("LGT_Area_Panel01", c, 'AREA', panel, (0, 0, -0.06))
note(c, "LGT_Area_Panel01", "오류 'Should be named after its fixture' → LGT_Area_CeilingPanel01")
light("LGT_Sun_Main01", c, 'SUN', None, (X, -3, 6))
note(c, "LGT_Sun_Main01", "OK (Sun은 단독)")
light("LGT_Point_Fill01", c, 'POINT', None, (X + 1, -3, 2))
note(c, "LGT_Point_Fill01", "경고 'Point light outside a light fixture'")
seat = obj("SM_FUR_LightChair01", c, (X + 4, 0, 0), ifc="IfcFurniture")
light("LGT_Point_Glow01", c, 'POINT', seat, (0, 0, 0.5))
note(c, "LGT_Point_Glow01", "경고 'Parent SM_FUR_LightChair01 is not a light fixture'")
old = obj("LT_Hall_Lamp", c, (X + 5, 0, 2.9), origin="top", ifc="IfcLightFixture")
light("Light", c, 'POINT', old, (0, 0, -0.1))
note(c, "Light (LT_Hall_Lamp 아래)", "오류 → 조명기구가 받을 이름을 따라 LGT_Point_HallLamp01")

# MARK: 7 Materials ------------------------------------------------------------------------------------------
c = section("7 Materials", "Materials 단계: 머티리얼 Shared M_<Type>_<MaterialName>_<Color>_<NN>_<Prm|Tex> / "
                           "Unique M_<분류>_<AssetName>_<Part>_<NN>_<Prm|Tex>, 텍스처 T_<머티리얼 부분>_<MapType>.")
X = 70
seat_mat = material("M_FUR_MatChair_Seat_01_Tex")
texture(seat_mat, image_file("T_FUR_MatChair_Seat_01_BC", TEXTURES, (0.6, 0.2, 0.1, 1)), "Base Color", y=400)
texture(seat_mat, image_file("chair_nrm", TEXTURES, (0.5, 0.5, 1, 1)), 'NORMAL', y=100)
texture(seat_mat, image_file("T_FUR_MatChair_Seat_01_ORM", TEXTURES, (1, 0.5, 0, 1), pack=True), 'MRA', y=-200)
mat_chair = obj("SM_FUR_MatChair01", c, (X, 0, 0), ifc="IfcFurniture")
mat_chair.data.materials.append(seat_mat)
note(c, "M_FUR_MatChair_Seat_01_Tex", "OK (Unique, 쓰는 오브젝트 SM_FUR_MatChair01과 일치)")
note(c, "T_FUR_MatChair_Seat_01_BC", "OK (03_Textures 안, 파일 이름 = 이미지 이름)")
note(c, "chair_nrm", "오류 → T_FUR_MatChair_Seat_01_N (Normal로 쓰임)")
note(c, "T_FUR_MatChair_Seat_01_ORM", "경고 'should end in _MRA'(Metallic이 R 채널) + 'Packed into the .blend'")
fan_mat = material("M_FUR_Fan_All_01_Prm")
fan = obj("SM_APP_MatFan01", c, (X + 1, 0, 0), ifc="IfcElectricAppliance")
fan.data.materials.append(fan_mat)
note(c, "M_FUR_Fan_All_01_Prm", "경고 'Used by APP objects, not FUR' + 'No object named Fan uses it'")
carrier = obj("SM_ETC_MatCarrier01", c, (X + 2, 0, 0))
cases = [
    ("M_Met_Painted_Yel_01_Prm", (0.9, 0.75, 0.05, 1), "OK (Shared)"),
    ("M_Met_Painted_Red_01_Tex", (0.8, 0.05, 0.05, 1), "오류 'Uses no image texture: should end in _Prm' → Apply"),
    ("MI_Met_Painted_Blu_01_Prm", (0.03, 0.12, 0.7, 1), "오류 'MI_ (Material Instance) is for engines'"),
    ("M_Met_Brushed_01_Prm", (0.62, 0.62, 0.65, 1), "오류 (Color 없음) → 색으로 추정 M_Met_Brushed_Slv_01_Prm"),
    ("M_Met_Shiny_Gry_01_Prm", (0.22, 0.22, 0.22, 1), "경고 'Unknown material name' (문구에 마우스를 올리면 목록)"),
    ("M_Met_Painted_Xyz_01_Prm", (0.5, 0.5, 0.5, 1), "오류 'Unknown color'"),
    ("M_Met_Painted_Wht_1_Prm", (0.9, 0.9, 0.9, 1), "오류 'Variant number should have 2 digits'"),
    ("M_met_Matte_Blk_01_Prm", (0.02, 0.02, 0.02, 1), "오류 \"'met' should be Met\" → M_Met_Matte_Blk_01_Prm"),
    ("M_Etc_Raw_Gry_01_Prm", (0.22, 0.22, 0.22, 1), "오류 ('기타' Type 없음)"),
    ("M_Cer_Tile_Wht_01_Prm", (0.9, 0.9, 0.9, 1), "경고 → 비슷한 단어로 M_Cer_Tiled_Wht_01_Prm"),
    ("wood_oak", (0.25, 0.1, 0.03, 1), "오류 → 단어·색으로 M_Wod_Raw_Brn_01_Prm"),
    ("Material.001", (0.5, 0.5, 0.5, 1), "오류, 제안 없음 (Shared/Unique 판단 불가)"),
    ("유리", (0.6, 0.9, 1.0, 1), "오류 'Non-ASCII', 제안 없음"),
]
for name, color, expected in cases:
    carrier.data.materials.append(material(name, color))
    note(c, name, expected)
wood_mat = material("M_Wod_Raw_Brn_01_Tex", (0.25, 0.1, 0.03, 1))
texture(wood_mat, image_file("T_Wod_Raw_Brn_01_BC", ELSEWHERE, (0.25, 0.1, 0.03, 1)), "Base Color")
metal_mat = material("M_Met_Brushed_Slv_01_Tex", (0.6, 0.6, 0.62, 1))
texture(metal_mat, image_file("T_Met_Brushed_Slv_01_N", TEXTURES, (0.5, 0.5, 1, 1), file_name="metal_normal"),
        'NORMAL')
texture(metal_mat, image_file("T_Met_Brushed_Slv_01_R", TEXTURES, (0.6, 0.6, 0.62, 1)), "Base Color", y=0)
texture(metal_mat, image_file("T_Met_Brushed_Slv_01_SSS", TEXTURES, (1, 1, 1, 1)), "Subsurface Weight", y=-300)
texture(metal_mat, image_file("T_Met_Brushed_Slv_01_E", TEXTURES, (1, 1, 1, 1)), None, y=-600)
plate = obj("SM_ETC_MatPlate01", c, (X + 3, 0, 0))
plate.data.materials.append(wood_mat)
plate.data.materials.append(metal_mat)
note(c, "T_Wod_Raw_Brn_01_BC", "경고 'Not in a texture folder' (downloads 폴더)")
note(c, "T_Met_Brushed_Slv_01_N", "경고 'File name metal_normal.png differs from the image name'")
note(c, "T_Met_Brushed_Slv_01_R", "경고 'Used as Base Color: should end in _BC' → T_Met_Brushed_Slv_01_BC")
note(c, "T_Met_Brushed_Slv_01_SSS", "OK (Subsurface 입력)")
note(c, "T_Met_Brushed_Slv_01_E", "OK (연결 안 됨: 목록 안 MapType이면 통과)")

# MARK: 8 Export (Flatten) -----------------------------------------------------------------------------------
c = section("8 Export", "Export 단계: USDZ로 정확히 나가는지(Flatten). 경고만 있고 내보내기는 막지 않음.")
X = 80
flat = material("M_Wod_Painted_Red_01_Tex", (0.6, 0.1, 0.05, 1))
node = texture(flat, image_file("T_Wod_Painted_Red_01_BC", TEXTURES, (0.6, 0.3, 0.2, 1)), None)
hsv = flat.node_tree.nodes.new("ShaderNodeHueSaturation")
flat.node_tree.links.new(node.outputs["Color"], hsv.inputs["Color"])
flat.node_tree.links.new(hsv.outputs["Color"], bsdf_of(flat).inputs["Base Color"])
o = obj("SM_ETC_FlatHsv01", c, (X, 0, 0))
o.data.materials.append(flat)
note(c, "M_Wod_Painted_Red_01_Tex", "경고 'Hue/Saturation/Value baked into a texture on export'")
noise = material("M_Con_Raw_Gry_01_Prm", (0.3, 0.3, 0.3, 1))
tex = noise.node_tree.nodes.new("ShaderNodeTexNoise")
noise.node_tree.links.new(tex.outputs["Color"], bsdf_of(noise).inputs["Base Color"])
o = obj("SM_ETC_FlatNoise01", c, (X + 1, 0, 0))
o.data.materials.append(noise)
note(c, "M_Con_Raw_Gry_01_Prm", "경고 'Noise Texture dropped on export' (Generated 좌표)")
bump = material("M_Stn_Raw_Gry_01_Tex", (0.4, 0.4, 0.4, 1))
node = bump.node_tree.nodes.new("ShaderNodeTexImage")
node.image = image_file("T_Stn_Raw_Gry_01_H", TEXTURES, (0.5, 0.5, 0.5, 1))
bump_node = bump.node_tree.nodes.new("ShaderNodeBump")
bump.node_tree.links.new(node.outputs["Color"], bump_node.inputs["Height"])
bump.node_tree.links.new(bump_node.outputs["Normal"], bsdf_of(bump).inputs["Normal"])
o = obj("SM_ETC_FlatBump01", c, (X + 2, 0, 0))
o.data.materials.append(bump)
note(c, "M_Stn_Raw_Gry_01_Tex", "경고 'Bump height is exported as a normal map'")
clean = material("M_Pla_Matte_Wht_01_Prm", (0.9, 0.9, 0.9, 1))
o = obj("SM_ETC_FlatClean01", c, (X + 3, 0, 0))
o.data.materials.append(clean)
note(c, "M_Pla_Matte_Wht_01_Prm", "OK 'Flat: exports as shown'")
note(c, "M_Met_Brushed_Slv_01_Tex (7 Materials)", "경고 'Subsurface Weight: input is not exported' (SSS 텍스처)")

# MARK: 9 GUID / Export options ------------------------------------------------------------------------------
c = section("9 GUID", "GUID·Export 옵션: 이 Collection의 오브젝트는 모든 규칙을 통과함.")
X = 90
grey = material("M_Fab_Weaved_Gry_01_Prm", (0.3, 0.3, 0.32, 1))
for n in (1, 2):
    o = obj(f"SM_FUR_GuidChair0{n}", c, (X + n, 0, 0), ifc="IfcFurniture")
    o["ifc_type"] = "CHAIR"
    o["ifc_guid"] = "1AbCdEfGhIjKlMnOpQrStU"  # the second is a Shift+D copy: same GUID
    o["device_id"] = "zigbee:0x0001"
    o.data.materials.append(grey)
note(c, "SM_FUR_GuidChair01 / 02", "같은 ifc_guid(복제). 둘만 선택 → Scope: Selected → Scan: 오류 0이면 "
                                    "02에 새 GUID(01은 유지)")
hidden = obj("SM_FUR_GuidHidden01", c, (X + 3, 0, 0), ifc="IfcFurniture")
hidden.data.materials.append(grey)
hidden.hide_set(True)
note(c, "SM_FUR_GuidHidden01", "숨김: Export USDZ → Limit to Visible Objects를 켜면 빠짐")
note(c, "Export USDZ 옵션", "Include IFC Properties를 끄면 ifc_* 빠지고 device_id는 남음. mount·front_axis·"
                           "origin_manual은 항상 빠짐. Export 중 시트 창은 숨었다가 다시 나타남")

# MARK: checklist text ---------------------------------------------------------------------------------------
lines = ["Asset Linter 체크리스트", "=" * 40,
         "Qt 시트(또는 패널)에서 Scope: Scene → Scan. 단계를 차례로 열어 아래와 같이 나오는지 확인합니다.",
         "각 단계의 오브젝트는 그 단계의 경우만 보이도록 나머지 규칙은 통과하게 만들어 두었습니다.", ""]
for title, intro in SECTIONS.items():
    lines += [f"[{title}] {intro}"]
    lines += [f"  - {name}: {expected}" for collection, name, expected in NOTES if collection == title]
    lines.append("")
lines += ["설정 확인: 컨벤션 패널의 Category Codes / Structured Names를 끄면 이전 방식으로 검사합니다.",
          "Number Digits를 3으로 바꾸면 SM_FUR_Stool100이 통과하고 01 번호들이 오류가 됩니다."]
text = bpy.data.texts.new("Checklist")
text.write("\n".join(lines))

bpy.ops.wm.save_as_mainfile(filepath=OUT, relative_remap=True)
print("Saved", OUT)
