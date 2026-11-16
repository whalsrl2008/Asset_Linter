"""GUIDs for the objects once the linter passes: IFC GlobalIds in the "ifc_guid" custom property.

A GUID is given once every step is free of errors, so it lands on objects whose names and structure are
final. A GUID already there is kept, since other systems may refer to it. Shift+D copies custom properties,
so the same GUID can end up on several objects: the first one by name keeps it, the others get new ones.
"""

import uuid

import bpy

KEY = "ifc_guid"
# IFC's own base 64 alphabet: 22 characters hold 128 bits (2 in the first, 6 in each of the other 21).
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def compress(value):
    """A UUID as a 22 character IFC GlobalId."""
    number = value.int
    chars = []
    for _ in range(22):
        number, digit = divmod(number, 64)
        chars.append(_CHARS[digit])
    return "".join(reversed(chars))


def expand(text):
    """The UUID behind an IFC GlobalId."""
    number = 0
    for char in text:
        number = number * 64 + _CHARS.index(char)
    return uuid.UUID(int=number)


def new():
    return compress(uuid.uuid4())


def is_valid(text):
    return isinstance(text, str) and len(text) == 22 and text[0] in "0123" and all(c in _CHARS for c in text)


def assign(objects):
    """Give every object without a GUID, or with one another object already holds, a new GUID.
    Returns how many objects got one."""
    targets = {obj.name for obj in objects}
    # GUIDs held by objects outside the scan stay theirs.
    taken = {str(obj.get(KEY)) for obj in bpy.data.objects if obj.name not in targets and obj.get(KEY)}
    count = 0
    for obj in sorted(objects, key=lambda o: o.name):
        current = obj.get(KEY)
        if current and str(current) not in taken:
            taken.add(str(current))
            continue
        value = new()
        while value in taken:
            value = new()
        obj[KEY] = value
        taken.add(value)
        count += 1
    return count


def auto_assign(state, counts):
    """Assign GUIDs to the scanned objects when no step has errors left. Returns how many were given."""
    if not state.items or any(errors for errors, _warnings in counts.values()):
        return 0
    objects = [item.obj for item in state.items if item.kind == 'OBJECT' and item.obj is not None]
    return assign(objects)
