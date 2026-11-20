"""Texture files named like their images.

Renaming a texture renames the image in Blender only; its file on disk keeps the old name. match() copies the
file next to the original under the image's name (same extension) and points the image at the copy. The
original stays where it was, so other .blend files using it keep their textures; the old file is left for
the person to delete. Nothing is overwritten: when a file of that name already exists, the image is pointed
at it only if it holds the same bytes.
"""

import filecmp
import os
import shutil

import bpy

from . import conventions as cv


def wanted_name(image):
    """The file name the image's name asks for: its name without numbering, with the file's extension."""
    core = cv.EXTENSION_RE.sub("", cv.NUMBERED_RE.sub("", image.name))
    ext = os.path.splitext(image.filepath)[1]
    return core + ext


def _path(image):
    return bpy.path.abspath(image.filepath, library=image.library)


def mismatch(image):
    """(current file name, wanted file name) when the image's file can be copied under its name, else None."""
    if image.library is not None or image.packed_file is not None or image.source != 'FILE' or not image.filepath:
        return None
    path = _path(image)
    if not os.path.isfile(path):
        return None
    current, wanted = os.path.basename(path), wanted_name(image)
    if not os.path.splitext(wanted)[0] or current == wanted:
        return None
    target = os.path.join(os.path.dirname(path), wanted)
    if os.path.exists(target) and not (os.path.isfile(target) and filecmp.cmp(path, target, shallow=False)):
        return None  # another file already has that name: never overwrite it
    return current, wanted


def match(image):
    """Copy the image's file under the image's name and use the copy. The new path, or None when not possible."""
    if mismatch(image) is None:
        return None
    path = _path(image)
    target = os.path.join(os.path.dirname(path), wanted_name(image))
    if not os.path.exists(target):
        shutil.copy2(path, target)
    # Only the file name changes: the path stays relative or absolute, written as it was.
    stored = image.filepath
    cut = max(stored.rfind("/"), stored.rfind("\\")) + 1
    image.filepath = stored[:cut] + wanted_name(image)
    return target
