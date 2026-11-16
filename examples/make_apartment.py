"""Builds examples/apartment_1203.blend: one apartment unit laid out per the digital twin convention
(<type>_<CATEGORY>_<Name><NN>[_<Part>], see Convention.md), with a handful of deliberate mistakes to find
with the linter.

Run with:  Blender -b --factory-startup --python examples/make_apartment.py
"""

import os
import random

import bpy
from mathutils import Vector

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "apartment_1203.blend")
STOREY_Z = 33.0
ROOM_HEIGHT = 2.4

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.world = bpy.data.worlds.new("World")
random.seed(1203)

GUID_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
world_location = {}


def guid():
    return "".join(random.choice(GUID_CHARS) for _ in range(22))


def box_mesh(name, size):
    sx, sy, sz = (v / 2 for v in size)
    verts = [(x, y, z) for x in (-sx, sx) for y in (-sy, sy) for z in (-sz, sz)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    return mesh


def add(name, ifc_class, parent, location, size=None, mat=None, ifc_type=None):
    """Object at a world location; parented without rotation or scale, so local = world - parent."""
    data = box_mesh(ifc_class.removeprefix("Ifc") if ifc_class else "Mesh", size) if size else None
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    if ifc_class:
        obj["ifc_class"] = ifc_class
        obj["ifc_guid"] = guid()
    if ifc_type:
        obj["ifc_type"] = ifc_type
    location = Vector(location)
    world_location[obj] = location
    obj.parent = parent
    obj.location = location - world_location[parent] if parent else location
    if mat:
        data.materials.append(mat)
    if data is None:
        obj.empty_display_type = 'PLAIN_AXES'
        obj.empty_display_size = 0.5
    return obj


def room(name, parent, x0, y0, x1, y1, ifc_type="INTERNAL"):
    obj = add(name, "IfcSpace", parent, ((x0 + x1) / 2, (y0 + y1) / 2, STOREY_Z + ROOM_HEIGHT / 2),
              (x1 - x0, y1 - y0, ROOM_HEIGHT), m_room, ifc_type)
    obj.display_type = 'WIRE'
    obj.hide_render = True
    return obj


def device(name, ifc_class, parent, x, y, z, size=(0.3, 0.3, 0.3), mat=None, ifc_type=None, device_id=None):
    obj = add(name, ifc_class, parent, (x, y, STOREY_Z + z), size, mat or m_device, ifc_type)
    if device_id:
        obj["device_id"] = device_id
    return obj


def image(name, color):
    img = bpy.data.images.new(name, 64, 64)
    img.generated_color = color
    return img


def material(name, color, textures=()):
    """textures: (image, Principled input name or 'NORMAL')."""
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = color
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = color
    for row, (img, target) in enumerate(textures):
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = img
        node.location = (-700, 300 - row * 300)
        if target == 'NORMAL':
            normal_map = tree.nodes.new("ShaderNodeNormalMap")
            normal_map.location = (-350, 300 - row * 300)
            tree.links.new(node.outputs["Color"], normal_map.inputs["Color"])
            tree.links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])
        else:
            tree.links.new(node.outputs["Color"], bsdf.inputs[target])
    return mat


# Materials and textures -----------------------------------------------------------------------
m_room = material("M_Gls_Clear_Blu_01_Prm", (0.3, 0.6, 1.0, 0.15))
m_device = material("M_Pla_Matte_Wht_01_Prm", (0.9, 0.9, 0.9, 1))
m_floor = material("M_Wod_Polished_Brn_01_Tex", (0.55, 0.38, 0.22, 1), [
    (image("T_Wod_Polished_Brn_01_BC", (0.55, 0.38, 0.22, 1)), "Base Color"),
    (image("wood_floor_nor_4k.png", (0.5, 0.5, 1, 1)), 'NORMAL'),            # extension, no prefix
])
m_wall = material("Material.001", (0.92, 0.9, 0.85, 1), [                      # numbered material
    (image("wallpaper diffuse.jpg", (0.92, 0.9, 0.85, 1)), "Base Color"),       # space, extension
])
m_tile = material("M_Cer_Tile_Wht_01_Tex", (0.95, 0.95, 0.95, 1), [               # Tile: should be Tiled
    (image("T_Cer_Tile_Wht_01_BC", (0.95, 0.95, 0.95, 1)), "Base Color"),
    (image("tile_rough", (0.4, 0.4, 0.4, 1)), "Roughness"),                     # no prefix/suffix
])
m_fabric = material("M_Fab_Weaved_Gry_01_Prm", (0.4, 0.4, 0.42, 1))

# Spatial structure ----------------------------------------------------------------------------
prj = add("PRJ_SmartApt01", "IfcProject", None, (0, 0, 0))
site = add("SITE_Complex01", "IfcSite", prj, (0, 0, 0))
bldg = add("BLDG_Dong101", "IfcBuilding", site, (0, 0, 0))
storey = add("LV_Floor12", "IfcBuildingStorey", bldg, (0, 0, STOREY_Z))
unit = add("SPC_Unit1203", "IfcSpace", storey, (6.5, 3.25, STOREY_Z), ifc_type="USERDEFINED")

# Plan, in metres: x 0..13, y -1.5..8. Living and bedrooms face south (y < 4).
living = room("SPC_Living01", unit, 0, 0, 5, 4)
master = room("SPC_MasterBed01", unit, 5, 0, 9, 4)
dress = room("SPC_Dress01", master, 9, 0, 11, 2)
bath2 = room("SPC_Bath02", master, 9, 2, 11, 4)
bed2 = room("SPC_Bed02", unit, 11, 0, 13, 4)
kitchen = room("SPC_Kitchen01", unit, 0, 4, 4, 8)
hall = room("SPC_Hall01", unit, 4, 4, 6, 6.5)
entry = room("SPC_Entry01", unit, 4, 6.5, 6, 8)
bath1 = room("SPC_Bath01", unit, 6, 4, 8, 6)
utility = room("SPC_Utility01", unit, 6, 6, 8, 8)
bed1 = room("SPC_Bed01", unit, 8, 4, 13, 8)
balcony = room("SPC_Balcony01", unit, 0, -1.5, 9, 0, ifc_type="EXTERNAL")

# Structure: belongs to the storey ---------------------------------------------------------------
add("SM_STR_Floor12_Slab", "IfcSlab", storey, (6.5, 3.25, STOREY_Z - 0.1), (13, 9.5, 0.2), m_floor, "FLOOR")
add("SM_STR_Exterior01_Wall", "IfcWall", storey, (6.5, -1.6, STOREY_Z + 1.2), (13.2, 0.2, 2.4), m_wall, "STANDARD")
north = add("SM_STR_Exterior02_Wall", "IfcWall", storey, (6.5, 8.1, STOREY_Z + 1.2), (13.2, 0.2, 2.4), m_wall, "STANDARD")
add("SM_STR_Party01_Wall", "IfcWall", storey, (-0.1, 3.25, STOREY_Z + 1.2), (0.2, 9.5, 2.4), m_wall, "STANDARD")
add("SM_STR_Party02_Wall", "IfcWall", storey, (13.1, 3.25, STOREY_Z + 1.2), (0.2, 9.5, 2.4), m_wall, "STANDARD")
inner = add("SM_STR_Interior01_Wall", "IfcWall", storey, (5, 2, STOREY_Z + 1.2), (0.1, 4, 2.4), m_wall, "PARTITIONING")
add("SM_OPN_EntranceDoor01", "IfcDoor", north, (5, 8.1, STOREY_Z + 1.05), (1.0, 0.25, 2.1), m_device, "DOOR")
add("SM_OPN_Door01", "IfcDoor", inner, (5, 3.4, STOREY_Z + 1.05), (0.15, 0.9, 2.1), m_device, "DOOR")
add("SM_OPN_Window01", "IfcWindow", balcony, (2.5, 0, STOREY_Z + 1.2), (3.0, 0.1, 2.0), m_room, "WINDOW")

# Devices and furniture: belong to the room they are in ------------------------------------------
fixture = device("SM_LIT_CeilingLight01", "IfcLightFixture", living, 2.5, 2, 2.35, (0.6, 0.6, 0.05),
                 ifc_type="POINTSOURCE")
glow = bpy.data.objects.new("LGT_Area_CeilingLight01", bpy.data.lights.new("CeilingLight01", 'AREA'))  # OK
scene.collection.objects.link(glow)
glow.parent = fixture
glow.location = (0, 0, -0.03)
device("SM_ELE_Switch01", "IfcSwitchingDevice", living, 4.8, 3.6, 1.2, (0.08, 0.02, 0.12), ifc_type="TOGGLESWITCH")
device("SM_ELE_Outlet01", "IfcOutlet", living, 0.2, 2, 0.3, (0.02, 0.08, 0.08), ifc_type="POWEROUTLET")
device("SM_HVC_AirConditioner01", "IfcUnitaryEquipment", living, 0.4, 3.6, 1.0, (0.4, 0.3, 1.8), ifc_type="SPLITSYSTEM")
device("SM_SNS_TempHumidity01", "IfcSensor", living, 4.8, 2.0, 1.5, (0.06, 0.06, 0.06),
       ifc_type="TEMPERATURESENSOR", device_id="zigbee:0x00158d0001a2b301")
device("SM_APP_WallPad01", "IfcCommunicationsAppliance", living, 4.8, 3.2, 1.4, (0.03, 0.25, 0.18),
       ifc_type="USERDEFINED")
device("SM_FUR_Sofa01", "IfcFurniture", living, 2.5, 0.8, 0.4, (2.2, 0.9, 0.8), m_fabric, "SOFA")
device("거실조명", "IfcLightFixture", living, 1.0, 0.5, 2.35, (0.3, 0.3, 0.05))       # Korean name

device("SM_LIT_CeilingLight02", "IfcLightFixture", kitchen, 2, 6, 2.35, (0.6, 0.6, 0.05), ifc_type="POINTSOURCE")
device("SM_PLB_Sink01", "IfcSanitaryTerminal", kitchen, 0.4, 6, 0.85, (0.6, 0.8, 0.2), ifc_type="SINK")
device("SM_APP_Cooktop01", "IfcElectricAppliance", kitchen, 0.4, 5, 0.85, (0.6, 0.6, 0.05),
       ifc_type="ELECTRICCOOKER")
device("gas sensor", "IfcSensor", kitchen, 0.3, 4.5, 2.2, (0.08, 0.08, 0.04),          # space, no device_id
       ifc_type="GASSENSOR")

device("SM_ELE_DistributionBoard01", "IfcElectricDistributionBoard", entry, 4.1, 7.5, 1.6, (0.1, 0.4, 0.5),
       ifc_type="DISTRIBUTIONBOARD")
device("SM_HVC_Boiler01", "IfcBoiler", utility, 7, 7.7, 1.6, (0.45, 0.3, 0.7), ifc_type="WATER")
device("SM_PLB_Toilet01", "IfcSanitaryTerminal", bath1, 7, 4.4, 0.4, (0.4, 0.7, 0.8), ifc_type="TOILETPAN")
device("SM_SNS_Humidity01", "IfcSensor", bath1, 7.9, 5, 1.8, (0.06, 0.06, 0.06),             # missing device_id
       ifc_type="HUMIDITYSENSOR")

master_switch = device("SM_ELE_Switch02", "IfcSwitchingDevice", master, 5.2, 3.6, 1.2, (0.08, 0.02, 0.12),
                       ifc_type="TOGGLESWITCH")
master_switch["ifc_guid"] = bpy.data.objects["SM_ELE_Switch01"]["ifc_guid"]            # duplicated GUID (copy-paste)
device("SM_LIT_CeilingLight03", "IfcLightFixture", master, 7, 2, 2.35, (0.6, 0.6, 0.05), ifc_type="POINTSOURCE")
device("SM_FUR_Bed01", "IfcFurniture", master, 7, 1.5, 0.25, (1.6, 2.1, 0.5), m_fabric, "BED")
device("Switch.001", "IfcSwitchingDevice", bed1, 8.2, 4.4, 1.2, (0.08, 0.02, 0.12))     # numbered name
device("LT_Bed1_Main", "IfcLightFixture", bed1, 10.5, 6, 2.35, (0.6, 0.6, 0.05),           # old per-class name
       ifc_type="POINTSOURCE")
device("SM_APP_Desk01", "IfcFurniture", bed1, 12.4, 7, 0.37, (0.6, 1.2, 0.75), m_fabric,   # category should be FUR
       "TABLE")
device("SM_LIT_CeilingLight", "IfcLightFixture", bed2, 12, 2, 2.35, (0.4, 0.4, 0.05),       # no number
       ifc_type="POINTSOURCE")

chair = device("SM_FUR_DiningChair01", "IfcFurniture", kitchen, 2.5, 6.6, 0.45, (0.45, 0.45, 0.9), m_fabric, "CHAIR")
for name, x in (("SM_FUR_DiningChair01.001", 3.1), ("dining chair copy", 3.7)):  # OK instance / bad name
    twin = bpy.data.objects.new(name, chair.data)
    scene.collection.objects.link(twin)
    for key in ("ifc_class", "ifc_type"):
        twin[key] = chair[key]
    twin["ifc_guid"] = guid()
    world_location[twin] = Vector((x, 6.6, STOREY_Z + 0.45))
    twin.parent = kitchen
    twin.location = world_location[twin] - world_location[kitchen]

# Placed in master bath, but parented straight to the storey, without ifc_class, category or number.
add("SM_Toilet", None, storey, (10.5, 3.5, STOREY_Z + 0.4), (0.4, 0.7, 0.8), m_tile)
add("SM_STR_Bath02_Tile", "IfcCovering", bath2, (10, 3, STOREY_Z + 0.01), (2, 2, 0.02), m_tile,
    "FLOORING")

bpy.ops.wm.save_as_mainfile(filepath=OUT)
print("Saved", OUT)
