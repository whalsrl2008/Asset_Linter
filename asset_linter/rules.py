"""The sheet's rows, whatever their kind: evaluate, fix, describe and count them.

Geometry and export rows go to their step (steps.py), name rows to naming.py. Callers use this module and
never test the kind themselves for what a row checks or how it is fixed.
"""

import bpy

from . import conventions as cv
from . import naming, steps, texfile
from .properties import INSTANCE_KINDS, STAGE_ITEMS, STAGE_KINDS

STATUS_ICONS = {cv.OK: 'CHECKMARK', cv.WARNING: 'ERROR', cv.ERROR: 'CANCEL'}


def evaluate(item, s, with_suggestion=True):
    if item.target is None:
        return cv.Evaluation(cv.ERROR, [(cv.ERROR, "Data-block was removed, scan again")], "")
    step = steps.of(item.kind)
    if step is not None:
        return step.evaluate(item, s)
    return naming.evaluate(item, s, with_suggestion)


def apply_fix(item, s):
    """Apply the row's suggestion: rename, move the origin, turn the front, group under the plane's space ...
    True when something changed."""
    evaluation = evaluate(item, s)
    if item.kind == 'TEXTURE' and item.target is not None:
        if evaluation.suggestion:
            item.target.name = evaluation.suggestion
        # The file follows the (new) name as a copy, where file names are checked (the material structure);
        # the original stays for other .blend files.
        copied = s.material_structure and texfile.match(item.target) is not None
        return bool(evaluation.suggestion) or copied
    if not evaluation.suggestion:
        return False
    step = steps.of(item.kind)
    if step is not None:
        return step.fix(item, s, evaluation)
    if item.kind == 'OBJECT' and naming.missing_spatial_class(item.target):
        item.target["ifc_class"] = naming.missing_spatial_class(item.target)
        return True
    item.target.name = evaluation.suggestion
    return True


def can_keep(item, s):
    """True when the row is flagged and can be accepted as it is (Keep As Is)."""
    step = steps.of(item.kind)
    return step is not None and step.keeps and item.target is not None and step.can_keep(item, s)


def keep_as_is(item, s):
    """Accept the row as already right, without changing the model. True when something changed."""
    if not can_keep(item, s):
        return False
    steps.of(item.kind).keep(item, s)
    return True


def info_text(item):
    """Short description for the sheet's Info column."""
    step = steps.of(item.kind)
    text = step.info(item, bpy.context.scene.asset_linter_conv) if step is not None else naming.info(item)
    return f"{text} · {item.instances} instances" if item.kind in INSTANCE_KINDS and item.instances > 1 else text


def ok_text(item, s):
    """What the details panels say about a row that passes."""
    step = steps.of(item.kind)
    return step.ok_text(item, s) if step is not None else "Follows the convention"


def expected(item, s):
    """The "Expected: ..." line of the details panels."""
    step = steps.of(item.kind)
    return step.expected(item, s) if step is not None else naming.expected(item, s)


def suggestion_text(item, suggestion):
    """The suggestion as the sheet shows it ("Group under SPC_Living01")."""
    step = steps.of(item.kind)
    return step.suggestion_text(item, suggestion) if step is not None and suggestion else suggestion


def stage_counts(state, s):
    """{stage: (errors, warnings)} over the whole sheet."""
    kind_stage = {kind: stage for stage, kinds in STAGE_KINDS.items() for kind in kinds}
    counts = {stage: [0, 0] for stage, *_ in STAGE_ITEMS}
    for item in state.items:
        status = evaluate(item, s, False).status
        if status != cv.OK:
            counts[kind_stage[item.kind]][0 if status == cv.ERROR else 1] += 1
    return {stage: tuple(c) for stage, c in counts.items()}


def visible_indices(state, s, name_filter=""):
    name_filter = name_filter.lower().strip("*")
    kinds = STAGE_KINDS[state.stage]
    result = []
    for index, item in enumerate(state.items):
        if item.kind not in kinds:
            continue
        target = item.target
        if name_filter and (target is None or name_filter not in target.name.lower()):
            continue
        if state.issues_only and evaluate(item, s, with_suggestion=False).status == cv.OK:
            continue
        result.append(index)
    return result


_valid_icons = None


def kind_icon(item):
    global _valid_icons
    if item.kind == 'MATERIAL':
        return 'MATERIAL'
    if item.kind == 'TEXTURE':
        return 'IMAGE_DATA'
    if item.kind == 'FLATTEN':
        return 'NODETREE'
    if _valid_icons is None:
        _valid_icons = set(bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items.keys())
    icon = f"OUTLINER_OB_{item.obj.type}" if item.obj else ""
    return icon if icon in _valid_icons else 'OBJECT_DATA'
