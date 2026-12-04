"""The sheet's geometry and export rows, one class per kind.

Each step says, in one place, how its rows are checked (evaluate), what Fix does (fix), what the Info
column and the details panels show, and whether a fix changes what a scan finds. The UIs ask the step
instead of testing the kind themselves, so a new check is a new class here plus its own widgets.
Name rows (Objects, Materials, Textures) are not steps: naming.py checks them.
"""

from typing import NamedTuple

import bpy

from . import conventions as cv
from . import flatten, front, hierarchy, naming, normals, origin, scale
from .conventions import Evaluation
from .properties import STAGE_KINDS


class Step:
    kind = ""
    # Fixing changes what the scan finds (the floor plane below an origin, the instances of a mesh, ...).
    rescan_after_fix = False
    # The details panel's Fix button: tooltip, undo step and status line.
    fix_tip = ""
    fix_undo = ""
    fix_note = ""
    # "Expected: ..." in the Blender panel.
    expected_text = ""
    # Keep As Is: accept the row as it is.
    keeps = False

    def evaluate(self, item, s):
        raise NotImplementedError

    def fix(self, item, s, evaluation):
        """Apply the suggestion; True when something changed."""
        return False

    def info(self, item, s):
        return item.used_in

    def ok_text(self, item, s):
        """Shown instead of the issues when the row passes."""
        return "Follows the convention"

    def expected(self, item, s):
        return self.expected_text

    def fix_label(self, item):
        """The Fix button's text and the label of its row in the details panel."""
        return "Fix", "Fix"

    def fix_tooltip(self, item):
        return self.fix_tip

    def suggestion_text(self, item, suggestion):
        return suggestion

    def can_keep(self, item, s):
        return False

    def keep(self, item, s):
        pass


class Scale(Step):
    kind = 'SCALE'
    rescan_after_fix = True
    fix_tip = "Scale the data and set the object back to 1, 1, 1; nothing moves on screen (instances follow)"
    fix_undo = "Apply Scale"
    fix_note = "Scale applied"
    expected_text = "scale 1, 1, 1"

    def evaluate(self, item, s):
        result = scale.check(item.target)
        if result.state == scale.OK:
            return Evaluation(cv.OK, [], "")
        mirror = " (mirrored)" if scale.mirrored(result.scale) else ""
        issues = [(cv.ERROR, f"Scale is {scale.text(result.scale)}{mirror}, not 1, 1, 1")]
        if result.state == scale.MIXED:
            issues.append((cv.ERROR, "Instances at different scales: see the buttons below"))
            return Evaluation(cv.ERROR, issues, "")
        if result.state == scale.MANUAL:
            issues.append((cv.ERROR, "Armature: apply its scale by hand (Ctrl+A)"))
            return Evaluation(cv.ERROR, issues, "")
        return Evaluation(cv.ERROR, issues, "Apply scale")

    def fix(self, item, s, evaluation):
        return scale.fix(item.target)

    def info(self, item, s):
        return f"Scale {scale.text(scale.scale_of(item.target))} · {item.target.type.title()}"

    def ok_text(self, item, s):
        return "Scale 1, 1, 1"


class Normals(Step):
    kind = 'NORMALS'
    rescan_after_fix = True
    fix_tip = "Flip the faces facing the wrong way (instances share the mesh)"
    fix_undo = "Flip Normals"
    fix_note = "Faces flipped"
    expected_text = "faces point the way the mesh is seen from"
    keeps = True

    def evaluate(self, item, s):
        result = normals.check(item.target)
        if result is None or not result.wrong:
            return Evaluation(cv.OK, [], "")
        count = len(result.wrong)
        if count == result.faces:
            message = "All faces point inward" if result.expected == normals.OUTWARD else \
                "All faces point outward: an interior is seen from inside"
        else:
            message = f"{count} of {result.faces} faces face the wrong way"
        return Evaluation(cv.ERROR, [(cv.ERROR, message)], f"Flip {count} face{'s' if count > 1 else ''}")

    def fix(self, item, s, evaluation):
        return normals.fix(item.target)

    def info(self, item, s):
        result = normals.check(item.target)
        if result is None:  # hidden from renders or emptied since the scan
            return "Normals not checked"
        shape = "Closed" if result.closed else "Open"
        if result.kept:
            return f"{shape} · kept as is"
        facing = f"{result.expected} (guessed)" if result.guessed else result.expected
        return f"{shape} · {facing}" if result.closed else f"{shape} · faces agree with their neighbours"

    def ok_text(self, item, s):
        result = normals.check(item.target)
        if result is not None and result.kept:
            return "Kept as is: the normals pass until the mesh changes"
        return "Every face facing the right way"

    def can_keep(self, item, s):
        result = normals.check(item.target)
        return result is not None and bool(result.wrong)

    def keep(self, item, s):
        normals.keep(item.target)


class Origin(Step):
    kind = 'ORIGIN'
    rescan_after_fix = True  # the floor planes below the moved origins change
    fix_tip = "Move the origin without moving the mesh (instances follow)"
    fix_undo = "Fix Origin"
    fix_note = "Origin moved"
    expected_text = "by its mount (custom property 'mount')"
    keeps = True

    def evaluate(self, item, s):
        rule = origin.check(item.target, s)
        if rule is None or rule.ok:
            return Evaluation(cv.OK, [], "")
        return Evaluation(cv.WARNING, [(cv.WARNING, origin.message(rule))], f"Move origin to the {rule.note}")

    def fix(self, item, s, evaluation):
        rule = origin.check(item.target, s)
        if rule is None or rule.ok:
            return False
        origin.fix(item.target, rule)
        return True

    def info(self, item, s):
        rule = origin.check(item.target, s)
        if rule is None:
            return "No geometry of its own"
        if rule.manual:
            key = origin.current_point(item.target)
            return f"Set by hand · {origin.point_name(key) if key else 'custom point'}"
        return f"{rule.mount.title()}{' (guessed)' if rule.guessed else ''} · {rule.note}"

    def ok_text(self, item, s):
        return "Set by hand" if origin.is_manual(item.target) else "Where its mount puts it"

    def can_keep(self, item, s):
        rule = origin.check(item.target, s)
        return rule is not None and not rule.ok

    def keep(self, item, s):
        origin.keep(item.target)


class Front(Step):
    kind = 'FRONT'
    fix_tip = "Turn the mesh so that side faces the front axis; nothing moves on screen"
    fix_undo = "Set Front"
    fix_note = "Front turned"
    keeps = True

    def evaluate(self, item, s):
        obj = item.target
        result = front.check(obj, s)
        if result.state in (front.OK, front.KEPT):
            return Evaluation(cv.OK, [], "")
        if result.state == front.STALE:
            return Evaluation(cv.WARNING, [(cv.WARNING, f"Front was set facing {result.stored}, "
                                                        f"the convention is {s.front_axis}")],
                              f"Turn the front to {s.front_axis}")
        issues = [(cv.WARNING, "Front not set: click its front face in the preview")]
        wall = front.wall_face(obj, s)
        return Evaluation(cv.WARNING, issues, f"Front {wall}, away from the wall" if wall else "")

    def fix(self, item, s, evaluation):
        face = front.auto_face(item.target, s)
        if face is None:
            return False
        front.set_front(item.target, face, s)
        return True

    def info(self, item, s):
        if front.check(item.target, s).state == front.KEPT:
            return "Front doesn't matter"
        face = front.current_face(item.target, s)
        return f"Front {face}" if face else "Front not set"

    def ok_text(self, item, s):
        if front.check(item.target, s).state == front.KEPT:
            return "Front doesn't matter: kept as is"
        return f"Front faces {s.front_axis}"

    def can_keep(self, item, s):
        return front.check(item.target, s).state in (front.UNSET, front.STALE)

    def keep(self, item, s):
        front.keep(item.target)

    def expected(self, item, s):
        return f"front faces {s.front_axis}"


WALL_SUGGESTION = "ifc_class = " + hierarchy.WALL_CLASS


def space_name(item, s):
    """Name of the space Empty the placement row belongs under, or "" when it stands on no plane."""
    plane = bpy.data.objects.get(item.used_in) if item.used_in else None
    if plane is None:
        return ""
    prefixes = naming.object_prefixes(s)
    body = None
    if s.object_categories:
        # SM_STR_Living01_Floor -> SPC_Living01: the name without the prefix and the part.
        core = cv.NUMBERED_RE.sub("", plane.name)
        prefix = next((p for p in sorted(prefixes, key=len, reverse=True) if p and core.startswith(p)), "")
        body = core[len(prefix):].split("_", 1)[0] or None
    return hierarchy.group_name(plane, s, prefixes, body)


class Placement(Step):
    kind = 'PLACE'
    rescan_after_fix = True
    fix_undo = "Group"
    fix_note = "Grouped"
    expected_text = "grouped under its floor plane's space"

    def evaluate(self, item, s):
        obj = item.target
        if item.is_wall:
            if obj.get("ifc_class"):
                return Evaluation(cv.OK, [], "")
            return Evaluation(cv.WARNING, [(cv.WARNING, "Wall without an ifc_class: set IfcWall")],
                              WALL_SUGGESTION)
        if item.is_plane:
            space = space_name(item, s)
            issues = []
            if obj.parent is None or obj.parent.name != space:
                issues.append((cv.WARNING, f"Floor plane not grouped yet ({item.members} objects on it)"))
            if not obj.get("ifc_class"):
                issues.append((cv.WARNING, "No ifc_class yet: grouping makes it an IfcSlab"))
            return Evaluation(cv.status_of(issues), issues, space if issues else "")
        rule = origin.check(obj, s)
        if rule is not None and not rule.ok:
            # The floor plane is found below the origin, so a wrong origin gives a wrong group.
            return Evaluation(cv.WARNING, [(cv.WARNING, "Origin not fixed yet: fix it in the Origin step first")], "")
        if rule is None and hierarchy.origin_outside(obj):
            return Evaluation(cv.WARNING, [(cv.WARNING, "Origin lies outside the object's footprint: "
                                                        "fix it in the Origin step first")], "")
        if not item.used_in:
            return Evaluation(cv.OK, [], "")
        space = space_name(item, s)
        if hierarchy.group_of(obj, space) is not None or hierarchy.space_kept(obj):
            return Evaluation(cv.OK, [], "")
        return Evaluation(cv.WARNING, [(cv.WARNING, f"Stands on {item.used_in}, not grouped under {space}")], space)

    keeps = True

    def can_keep(self, item, s):
        # Only the grouping itself: a wrong origin is fixed in the Origin step, a floor plane is grouped.
        if item.is_wall or item.is_plane or not item.used_in:
            return False
        return bool(self.evaluate(item, s).suggestion)

    def keep(self, item, s):
        hierarchy.keep_space(item.target)

    def fix(self, item, s, evaluation):
        if item.is_wall:
            item.target["ifc_class"] = hierarchy.WALL_CLASS
            return True
        plane = bpy.data.objects.get(item.used_in)
        if plane is None:
            return False
        hierarchy.group(item.target, plane, evaluation.suggestion)
        return True

    def info(self, item, s):
        if item.is_wall:
            return f"Wall · {item.target.get('ifc_class') or 'no ifc_class'}"
        if item.is_plane:
            return f"Floor plane · {item.members} object(s) on it"
        return f"On {item.used_in}" if item.used_in else "Not on a floor plane"

    def ok_text(self, item, s):
        if item.is_wall:
            return "Wall: ifc_class set"
        if item.used_in and not item.is_plane and hierarchy.space_kept(item.target):
            space = hierarchy.current_space(item.target)
            return f"Kept in {space.name}" if space is not None else "Kept outside the spaces"
        return "Grouped" if item.used_in or item.is_plane else "Not on a floor plane"

    def fix_label(self, item):
        return ("Set", "Set") if item.is_wall else ("Group", "Group under")

    def suggestion_text(self, item, suggestion):
        return suggestion if item.is_wall else f"Group under {suggestion}"

    def fix_tooltip(self, item):
        return ("Set ifc_class = IfcWall" if item.is_wall else
                "Put the floor plane and this object under the space empty (created when missing)")


class Flatten(Step):
    kind = 'FLATTEN'
    expected_text = "image textures straight into the Principled BSDF"

    def evaluate(self, item, s):
        issues = [(issue.severity, issue.message) for issue in flatten.check(item.target)]
        return Evaluation(cv.status_of(issues), issues, "")

    def ok_text(self, item, s):
        return "Flat: exports as shown"


STEPS = {step.kind: step for step in (Scale(), Normals(), Origin(), Placement(), Front(), Flatten())}


def of(kind):
    """The step of a row kind, or None for a name row."""
    return STEPS.get(kind)


# MARK: steps of the sheet (the tabs)

class Stage(NamedTuple):
    verb: str  # status line after applying in bulk: "<verb> <n> item(s)"
    apply_tip: str  # tooltip of the bulk buttons
    keep_tip: str = ""  # tooltip of Keep Selected As Is, "" when the step has no such button


STAGES = {
    'SCALE': Stage("Fixed the geometry of",
                   "Apply each object's scale to its data and flip faces facing the wrong way; nothing moves on "
                   "screen. Instances at different scales and armatures are left to you",
                   "Accept the selected meshes' normals as they are; nothing turns (Check Again undoes it)"),
    'ORIGIN': Stage("Moved the origin of",
                    "Move each origin where its mount puts it. Origins set by hand are left alone; "
                    "click a point in the preview to set one",
                    "Accept the selected origins where they are now; nothing moves (Back to Auto undoes it)"),
    'HIERARCHY': Stage("Grouped", "",
                       "The selected objects belong where they are now (a switch or a sign on a room's edge): "
                       "keep them in their space; moving one to another space checks it again"),
    'FRONT': Stage("Turned", "Only fixes that need no pick: a front set for another axis, or a wall object's side "
                             "away from the wall. Pick the others in the preview",
                   "The selected models' front doesn't matter: leave them as they are (picking a side sets it)"),
}
NAMING_STAGE = Stage("Renamed", "")


def stage(key):
    return STAGES.get(key, NAMING_STAGE)


def rescans(stage_key):
    """True when fixing rows of this step changes what the scan finds."""
    return any(STEPS[kind].rescan_after_fix for kind in STAGE_KINDS[stage_key] if kind in STEPS)
