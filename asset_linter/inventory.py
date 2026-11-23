"""Object inventory for CSV export: what each object is and where it sits in the spatial hierarchy."""

import csv

from . import hierarchy

CONVENTION_PROPS = ("ifc_class", "ifc_type", "ifc_guid", "device_id")

BASE_COLUMNS = [
    "Name", "Blender Type", "IFC Class", "IFC Type", "GUID", "Device ID",
    "Parent", "Building", "Storey", "Space", "Path",
    "Location X (m)", "Location Y (m)", "Location Z (m)",
    "Dimensions X (m)", "Dimensions Y (m)", "Dimensions Z (m)",
    "Materials", "Collections", "Hidden",
]


def _prop(obj, key):
    value = obj.get(key)
    return "" if value is None else str(value)


def _ancestors(obj):
    """Parents of obj, nearest first."""
    chain = []
    parent = obj.parent
    while parent is not None:
        chain.append(parent)
        parent = parent.parent
    return chain


def _nearest(chain, ifc_class):
    return next((o.name for o in chain if hierarchy.spatial_class(o) == ifc_class), "")


def _round(values):
    return [round(v, 4) for v in values]


def custom_keys(objects):
    """Scalar custom properties other than the convention ones, for extra columns."""
    keys = set()
    for obj in objects:
        for key in obj.keys():
            if key in CONVENTION_PROPS or key.startswith("_"):
                continue
            if isinstance(obj[key], (str, int, float, bool)):
                keys.add(key)
    return sorted(keys)


def ordered(objects):
    """Depth-first in hierarchy order, children sorted by name, so rows read like the Outliner."""
    members = set(objects)
    children = {}
    roots = []
    for obj in objects:
        if obj.parent in members:
            children.setdefault(obj.parent, []).append(obj)
        else:
            roots.append(obj)

    result = []
    stack = sorted(roots, key=lambda o: o.name.lower(), reverse=True)
    while stack:
        obj = stack.pop()
        result.append(obj)
        stack.extend(sorted(children.get(obj, ()), key=lambda o: o.name.lower(), reverse=True))
    return result


def row(obj, extra_keys):
    chain = _ancestors(obj)
    path = "/".join([o.name for o in reversed(chain)] + [obj.name])
    materials = ", ".join(slot.material.name for slot in obj.material_slots if slot.material)
    collections = ", ".join(c.name for c in obj.users_collection)
    return [
        obj.name, obj.type.title(),
        _prop(obj, "ifc_class"), _prop(obj, "ifc_type"), _prop(obj, "ifc_guid"), _prop(obj, "device_id"),
        obj.parent.name if obj.parent else "",
        _nearest(chain, "IfcBuilding"), _nearest(chain, "IfcBuildingStorey"), _nearest(chain, "IfcSpace"),
        path,
        *_round(obj.matrix_world.translation),
        *_round(obj.dimensions),
        materials, collections,
        "yes" if not obj.visible_get() else "",
        *(_prop(obj, key) for key in extra_keys),
    ]


def write_csv(path, objects, include_custom=True):
    objects = ordered(objects)
    extra_keys = custom_keys(objects) if include_custom else []
    # utf-8-sig so Excel shows Korean names correctly.
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(BASE_COLUMNS + extra_keys)
        for obj in objects:
            writer.writerow(row(obj, extra_keys))
    return len(objects)
