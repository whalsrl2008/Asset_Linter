"""Right-hand panel of the Qt sheet: edit the active item and see everything known about it."""

import os

import bpy
from PySide6 import QtCore, QtGui, QtWidgets

from . import conventions as cv
from . import flatten, front, i18n, matconv, naming, navigation, normals, operators, origin, rules, scale, scanner, similar, steps, texfile
from .properties import OBJECT_KINDS, ROLE_ITEMS

KIND_LABELS = {'OBJECT': "Object", 'MATERIAL': "Material", 'TEXTURE': "Texture", 'FLATTEN': "Shader (export check)",
               'PLACE': "Placement (hierarchy)", 'FRONT': "Front", 'ORIGIN': "Origin",
               'SCALE': "Scale", 'NORMALS': "Normals"}
STATUS_LABELS = {cv.OK: "OK", cv.WARNING: "Warning", cv.ERROR: "Error"}
_SIMPLE_TYPES = (str, int, float, bool)


def _fmt(values, digits=3):
    return ", ".join(f"{v:.{digits}g}" for v in values)


def _parse(text, like=None):
    """Turn typed text into a property value, keeping the type of `like` when given."""
    text = text.strip()
    if isinstance(like, bool) or (like is None and text.lower() in {"true", "false"}):
        if text.lower() not in {"true", "false", "1", "0"}:
            raise ValueError("expected true or false")
        return text.lower() in {"true", "1"}
    if isinstance(like, int):
        return int(text)
    if isinstance(like, float):
        return float(text)
    if like is None:
        for kind in (int, float):
            try:
                return kind(text)
            except ValueError:
                pass
    return text


def help_icon(size=16):
    """A round question mark, drawn rather than taken from the style, so it reads the same everywhere."""
    pixmap = QtGui.QPixmap(size * 2, size * 2)  # drawn at 2x for high DPI screens
    pixmap.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setPen(QtGui.QPen(QtGui.QColor(120, 170, 230), 2.4))
    painter.setBrush(QtGui.QColor(60, 90, 130))
    painter.drawEllipse(QtCore.QRectF(2, 2, size * 2 - 4, size * 2 - 4))
    font = painter.font()
    font.setBold(True)
    font.setPixelSize(int(size * 1.3))
    painter.setFont(font)
    painter.setPen(QtGui.QColor(235, 242, 250))
    painter.drawText(QtCore.QRectF(0, 0, size * 2, size * 2), QtCore.Qt.AlignCenter, "?")
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QtGui.QIcon(pixmap)


def help_badge(tip):
    """The round "?" next to an issue; hover it (or the issue) for the tooltip."""
    badge = QtWidgets.QLabel()
    badge.setPixmap(help_icon().pixmap(16, 16))
    badge.setToolTip(tip)
    badge.setCursor(QtCore.Qt.WhatsThisCursor)
    return badge


def _swatch(rgb):
    """A small colour square for the colour list; linear colours shown in sRGB, transparent as a checker."""
    pixmap = QtGui.QPixmap(14, 14)
    if rgb is None:
        pixmap.fill(QtGui.QColor(230, 230, 230))
        painter = QtGui.QPainter(pixmap)
        painter.fillRect(0, 0, 7, 7, QtGui.QColor(160, 160, 160))
        painter.fillRect(7, 7, 7, 7, QtGui.QColor(160, 160, 160))
        painter.end()
    else:
        srgb = [round(255 * (c ** (1 / 2.2))) for c in rgb]
        pixmap.fill(QtGui.QColor(*srgb))
    return QtGui.QIcon(pixmap)


class DetailsPanel(QtWidgets.QScrollArea):
    """Rebuilt whenever the active item or its data changes.

    `on_change(note)` is called after an edit so the window can refresh the list and the preview.
    `override()` returns the context override for bpy operators.
    """

    def __init__(self, on_change, override, parent=None):
        super().__init__(parent)
        self.on_change = on_change
        self.override = override
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setMinimumWidth(260)
        self.index = -1
        self._name_edit = None
        self._signature = None
        self._show_empty("Select an item in the list")

    # MARK: building

    def _replace_page(self, widget):
        """Show a new page. The old one is deleted later, not now: the page is rebuilt from inside its own
        buttons' clicks (Apply, Fix ...), and deleting a button while its click is still running crashes."""
        old = self.takeWidget()
        self.setWidget(widget)
        if old is not None:
            old.hide()
            old.deleteLater()

    def _show_empty(self, text):
        label = QtWidgets.QLabel(text)
        label.setObjectName("hint")
        label.setAlignment(QtCore.Qt.AlignCenter)
        self._replace_page(label)
        self._name_edit = None

    def _section(self, title):
        box = QtWidgets.QGroupBox(title)
        form = QtWidgets.QFormLayout(box)
        form.setLabelAlignment(QtCore.Qt.AlignRight)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self._layout.addWidget(box)
        return form

    def _value(self, text):
        label = QtWidgets.QLabel(text if text not in (None, "") else "-")
        label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        label.setWordWrap(True)
        return label

    def show_item(self, index, force=False):
        """Show scene.asset_linter.items[index]. Skips the rebuild while the name is being typed."""
        if self._name_edit is not None and self._name_edit.hasFocus() and index == self.index and not force:
            return
        scene = bpy.context.scene
        state, s = scene.asset_linter, scene.asset_linter_conv
        if not 0 <= index < len(state.items):
            self.index = -1
            self._signature = None
            self._show_empty("Select an item in the list")
            return
        item = state.items[index]
        target = item.target
        if target is None:
            self.index = index
            self._signature = None
            self._show_empty("This data-block was removed. Scan again.")
            return

        evaluation = rules.evaluate(item, s)
        signature = (index, target.name, evaluation, item.role, self._props_signature(target), self._info_signature(item))
        if signature == self._signature and not force:
            return
        self.index = index
        self._signature = signature

        page = QtWidgets.QWidget()
        self._layout = QtWidgets.QVBoxLayout(page)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(8)
        self._header(item, evaluation)
        self._naming(item, target, evaluation, s)
        if item.kind == 'MATERIAL':
            self._alike_materials(target, s)
            self._existing_materials(target, s)
        if item.kind == 'MATERIAL' and s.material_structure:
            self._material_builder(target, s)
        if item.kind == 'FLATTEN':
            self._flatten(item.mat)
        self._info(item, target)
        self._custom_props(target)
        self._layout.addStretch(1)
        i18n.translate_widgets(page)
        self._replace_page(page)

    def _header(self, item, evaluation):
        row = QtWidgets.QHBoxLayout()
        kind = QtWidgets.QLabel(KIND_LABELS[item.kind])
        kind.setObjectName("detailsKind")
        status = QtWidgets.QLabel(STATUS_LABELS[evaluation.status])
        status.setObjectName("status" + STATUS_LABELS[evaluation.status])
        row.addWidget(kind)
        row.addStretch(1)
        row.addWidget(status)
        self._layout.addLayout(row)

    # MARK: naming

    def _naming(self, item, target, evaluation, s):
        form = self._section("Name")
        self._name_edit = QtWidgets.QLineEdit(target.name)
        self._name_edit.editingFinished.connect(self._commit_name)
        form.addRow("Name", self._name_edit)

        step = steps.of(item.kind)
        if evaluation.suggestion:
            row = QtWidgets.QHBoxLayout()
            suggestion = self._value(evaluation.suggestion)
            suggestion.setObjectName("suggestion")
            if step is not None:
                button_text, row_label = step.fix_label(item)
                apply = QtWidgets.QPushButton(button_text)
                apply.setToolTip(step.fix_tooltip(item))
                apply.clicked.connect(self._fix)
            else:
                row_label = "Suggestion"
                apply = QtWidgets.QPushButton("Apply")
                if item.kind == 'OBJECT' and naming.missing_spatial_class(target):
                    apply.setToolTip("Set the ifc_class its prefix stands for; the name stays")
                    apply.clicked.connect(self._set_spatial_class)
                else:
                    apply.setToolTip("Rename to the suggested name")
                    apply.clicked.connect(lambda: self._rename(evaluation.suggestion))
            row.addWidget(suggestion, 1)
            row.addWidget(apply)
            form.addRow(row_label, row)

        rows = {'PLACE': self._placement_rows, 'ORIGIN': self._origin_rows, 'FRONT': self._front_rows,
                'SCALE': self._scale_rows, 'NORMALS': self._normals_rows}.get(item.kind)
        if rows is not None:
            rows(form, item, target, s)
        elif step is None:
            form.addRow("Expected", self._value(rules.expected(item, s)))
        if item.kind == 'TEXTURE':
            usage = QtWidgets.QComboBox()
            for key, label, _ in ROLE_ITEMS:
                usage.addItem(label, key)
            usage.setCurrentIndex(usage.findData(item.role))
            usage.setToolTip("What the texture is used for; decides the required suffix")
            usage.currentIndexChanged.connect(lambda _i: self._set_role(usage.currentData()))
            form.addRow("Usage", usage)

        issues = evaluation.issues
        if item.kind == 'FLATTEN':
            return  # the Export section lists them with their nodes
        if issues:
            box = QtWidgets.QVBoxLayout()
            for severity, message in issues:
                label = self._value(message)
                label.setObjectName("issue" + STATUS_LABELS[severity])
                tip = naming.issue_help(message, s)
                if not tip:
                    box.addWidget(label)
                    continue
                # A round "?" says there is more to see: the list to pick from, on hover.
                row = QtWidgets.QHBoxLayout()
                row.setSpacing(6)
                row.addWidget(help_badge(tip), 0, QtCore.Qt.AlignTop)  # in front, as in the list
                row.addWidget(label, 1)
                label.setToolTip(tip)
                label.setCursor(QtCore.Qt.WhatsThisCursor)
                box.addLayout(row)
            form.addRow("Issues", box)
        else:
            form.addRow("Issues", self._value(rules.ok_text(item, s)))

    # MARK: material name builder

    def _alike_materials(self, material, s):
        """Materials alike enough to stand in for this one: use one instead of naming a near copy."""
        alike = similar.alike(material, prefer=lambda m: naming.material_follows(m, s))
        if not alike:
            return
        form = self._section("Alike Materials")
        count = len(similar.users(material))
        for other, diff in alike[:5]:
            row = QtWidgets.QHBoxLayout()
            how = "same values" if diff < 1e-6 else "nearly the same values"
            follows = "" if naming.material_follows(other, s) else " · name to fix"
            row.addWidget(self._value(f"{other.name}\n{how} · {len(similar.users(other))} objects{follows}"), 1)
            use = QtWidgets.QPushButton("Use Instead")
            use.setToolTip(f"Put {other.name} on the {count} object(s) using {material.name}; "
                           f"{material.name} is removed once nothing uses it")
            use.clicked.connect(lambda _checked=False, name=other.name: self._reuse_material(name))
            row.addWidget(use)
            form.addRow(row)
        hint = self._value("Same shader setup and textures, values within a glance: "
                           "no need for one more material")
        hint.setObjectName("hint")
        form.addRow(hint)

    def _existing_materials(self, material, s):
        """Any material of the file whose name follows the convention, picked from a list, to use instead."""
        choices = similar.following(material, s)
        if not choices:
            return
        alike = {m for m, _ in similar.alike(material)}
        form = self._section("Use an Existing Material")
        combo = QtWidgets.QComboBox()
        combo.setObjectName("existingMaterials")
        combo.setEditable(True)  # type to narrow the list
        combo.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        combo.completer().setFilterMode(QtCore.Qt.MatchContains)
        combo.completer().setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        for other in choices:
            users = len(similar.users(other))
            tag = " · alike" if other in alike else ""
            combo.addItem(f"{other.name}   ({users} objects{tag})", other.name)
        combo.setCurrentIndex(-1)
        combo.lineEdit().setPlaceholderText(f"{len(choices)} materials follow the convention")
        use = QtWidgets.QPushButton("Use Instead")
        use.setEnabled(False)
        count = len(similar.users(material))

        def picked():
            index = combo.findText(combo.currentText())
            name = combo.itemData(index) if index >= 0 else None
            use.setEnabled(name is not None)
            if name is not None:
                use.setToolTip(f"Put {name} on the {count} object(s) using {material.name}; "
                               f"{material.name} is removed once nothing uses it")
            return name

        combo.currentTextChanged.connect(lambda _text: picked())
        use.clicked.connect(lambda: (lambda name: name and self._reuse_material(name))(picked()))
        row = QtWidgets.QHBoxLayout()
        row.addWidget(combo, 1)
        row.addWidget(use)
        form.addRow(row)
        hint = self._value("Only materials whose names follow the convention are listed")
        hint.setObjectName("hint")
        form.addRow(hint)

    def _reuse_material(self, name):
        material, target = self._target(), bpy.data.materials.get(name)
        if material is None or target is None:
            return
        old = material.name
        state = bpy.context.scene.asset_linter
        with bpy.context.temp_override(**self.override()):
            changed = similar.reuse(material, target)
            operators.rescan_keeping_stage(bpy.context, state)
            bpy.ops.ed.undo_push(message="Asset Linter: Use Material Instead")
        self.on_change(f"{changed} object(s) use {name} instead of {old}")

    def _material_builder(self, material, s):
        """Pick the parts of a material name from lists instead of remembering every code."""
        form = self._section("Name Builder")
        core = cv.NUMBERED_RE.sub("", material.name)
        type_codes = matconv.types(s)
        parsed = matconv.parse(core, matconv.MATERIAL_PREFIX, naming.CATEGORIES, type_codes)
        if parsed is None:
            suggested = naming.suggest_material(
                material, s, lambda n: bpy.data.materials.get(n) not in (None, material))
            parsed = (matconv.parse(suggested, matconv.MATERIAL_PREFIX, naming.CATEGORIES, type_codes)
                      if suggested else None)
        users = [o for o in naming.material_users(material) if o.type == 'MESH']

        kind = QtWidgets.QComboBox()
        kind.addItem("Shared", 'SHARED')
        kind.setItemData(0, "No texture of its own, or used by several assets", QtCore.Qt.ToolTipRole)
        kind.addItem("Unique", 'UNIQUE')
        kind.setItemData(1, "Textures made for one asset", QtCore.Qt.ToolTipRole)
        kind.setToolTip("Shared: no texture of its own, or used by several assets.\n"
                        "Unique: textures made for one asset.")
        form.addRow("Kind", kind)

        type_combo = QtWidgets.QComboBox()
        for code, label in type_codes.items():
            type_combo.addItem(f"{code}  ·  {label}", code)
        name_combo = QtWidgets.QComboBox()
        for group, names in matconv.material_name_groups(s):
            if name_combo.count():
                name_combo.insertSeparator(name_combo.count())
            for name in names:
                name_combo.addItem(name, name)
                name_combo.setItemData(name_combo.count() - 1, group, QtCore.Qt.ToolTipRole)
        color_combo = QtWidgets.QComboBox()
        for code, (label, rgb) in matconv.colors(s).items():
            color_combo.addItem(_swatch(rgb), f"{code}  ·  {label}", code)
        category_combo = QtWidgets.QComboBox()
        for code, label in naming.CATEGORIES.items():
            category_combo.addItem(f"{code}  ·  {label}", code)
        asset_combo = QtWidgets.QComboBox()
        asset_combo.setEditable(True)
        assets = [a for a in naming.material_assets(s, material, [o for o in users if o.type == 'MESH']) if a]
        asset_combo.addItems(assets)
        asset_combo.setToolTip("The object's name without prefix and category: with its number when one object "
                               "uses the material (SM_FUR_Chair01 -> Chair01), without it when several do "
                               "(instances or copies: Chair)")
        part_edit = QtWidgets.QLineEdit("All")
        part_edit.setToolTip("Where on the asset the material goes, in PascalCase; All for the whole asset")
        number = QtWidgets.QSpinBox()
        number.setRange(1, 10 ** s.number_digits - 1)
        prop = "Tex" if naming.has_image_textures(material) else "Prm"

        for combo in (kind, type_combo, name_combo, color_combo, category_combo, asset_combo):
            # Lists must not widen the panel past its column.
            combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
        rows = {}
        adders = {"Type": self._add_type, "Material Name": self._add_material_name, "Color": self._add_color}
        for label, widget in (("Type", type_combo), ("Material Name", name_combo), ("Color", color_combo),
                              ("Category", category_combo), ("Asset Name", asset_combo), ("Part", part_edit)):
            if label in adders:
                # A + next to the list adds a word to the convention (shared through the JSON preset).
                field = QtWidgets.QWidget()
                line = QtWidgets.QHBoxLayout(field)
                line.setContentsMargins(0, 0, 0, 0)
                line.setSpacing(4)
                line.addWidget(widget, 1)
                plus = QtWidgets.QPushButton("+")
                plus.setFixedWidth(28)
                plus.setToolTip(f"Add a {label.lower()} to the convention (saved with Save Convention)")
                plus.clicked.connect(lambda _c=False, add=adders[label]: add())
                line.addWidget(plus)
                form.addRow(label, field)
                rows[label] = field
            else:
                form.addRow(label, widget)
                rows[label] = widget
        form.addRow("Variant", number)
        form.addRow("Property", self._value(f"{prop}  (the shader {'uses' if prop == 'Tex' else 'uses no'} "
                                            f"image textures)"))
        preview = QtWidgets.QLabel()
        preview.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        preview.setWordWrap(True)
        apply = QtWidgets.QPushButton("Apply")
        apply.setToolTip("Rename the material to the name above")
        line = QtWidgets.QHBoxLayout()
        line.addWidget(preview, 1)
        line.addWidget(apply)
        form.addRow("Name", line)

        def select(combo, value):
            index = combo.findData(value)
            if index >= 0:
                combo.setCurrentIndex(index)

        # Start from the current name, or else the suggestion.
        if parsed is not None:
            first, second, third, nn = parsed.parts
            select(kind, parsed.kind)
            if parsed.kind == 'SHARED':
                select(type_combo, first)
                select(name_combo, second)
                select(color_combo, third)
            else:
                select(category_combo, first)
                asset_combo.setCurrentText(second)
                part_edit.setText(third)
            if nn.isdigit():
                number.setValue(max(1, min(int(nn), number.maximum())))
        elif users:
            select(category_combo, naming.category_of(s, users[0]))
        # After adding a word the panel is rebuilt: keep what was picked, with the new word selected.
        restore, self._builder_restore = getattr(self, "_builder_restore", None), None
        if restore:
            select(kind, restore["kind"])
            for combo, key in ((type_combo, "type"), (name_combo, "name"), (color_combo, "color"),
                               (category_combo, "category")):
                select(combo, restore[key])
            asset_combo.setCurrentText(restore["asset"])
            part_edit.setText(restore["part"])
            number.setValue(restore["number"])

        def build():
            nn = f"{number.value():0{s.number_digits}d}"
            if kind.currentData() == 'SHARED':
                parts = (type_combo.currentData(), name_combo.currentData(), color_combo.currentData())
            else:
                asset = cv.make_body(cv.tokenize(asset_combo.currentText()), 'PASCAL').replace("_", "")
                part = cv.make_body(cv.tokenize(part_edit.text()), 'PASCAL').replace("_", "") or "All"
                parts = (category_combo.currentData(), asset or "Asset", part)
            return f"{matconv.MATERIAL_PREFIX}{'_'.join(parts)}_{nn}_{prop}"

        def update():
            shared = kind.currentData() == 'SHARED'
            for label in ("Type", "Material Name", "Color"):
                form.setRowVisible(rows[label], shared)
            for label in ("Category", "Asset Name", "Part"):
                form.setRowVisible(rows[label], not shared)
            name = build()
            taken = bpy.data.materials.get(name) not in (None, material)
            preview.setText(i18n.tr_any(name + ("  (used by another material: change the variant)" if taken else "")))
            preview.setObjectName("issueError" if taken else "suggestion")
            preview.style().unpolish(preview)  # pick up the colour of the new object name
            preview.style().polish(preview)
            apply.setEnabled(not taken and name != material.name)

        for widget in (kind, type_combo, name_combo, color_combo, category_combo):
            widget.currentIndexChanged.connect(lambda _i: update())
        asset_combo.currentTextChanged.connect(lambda _t: update())
        part_edit.textChanged.connect(lambda _t: update())
        number.valueChanged.connect(lambda _v: update())
        apply.clicked.connect(lambda: self._rename(build()))
        self._builder_capture = lambda: {
            "kind": kind.currentData(), "type": type_combo.currentData(), "name": name_combo.currentData(),
            "color": color_combo.currentData(), "category": category_combo.currentData(),
            "asset": asset_combo.currentText(), "part": part_edit.text(), "number": number.value()}
        update()

    def _ask(self, title, fields):
        """A small form; returns the typed values, or None when cancelled."""
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(title)
        form = QtWidgets.QFormLayout(dialog)
        edits = []
        for label, placeholder in fields:
            edit = QtWidgets.QLineEdit()
            edit.setPlaceholderText(placeholder)
            form.addRow(label, edit)
            edits.append(edit)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return None
        return [edit.text() for edit in edits]

    def _add_word(self, add, values, note, pick):
        if values is None:
            return
        s = bpy.context.scene.asset_linter_conv
        with bpy.context.temp_override(**self.override()):
            problem = add(s, *values)
            if not problem:
                bpy.ops.ed.undo_push(message=f"Asset Linter: {note}")
        if problem:
            QtWidgets.QMessageBox.warning(self, "Asset Linter", problem)
            return
        capture = getattr(self, "_builder_capture", None)
        picked = dict(capture(), **{pick: values[0].strip()}) if capture is not None else None
        self.on_change(f"{note}: {values[0]}")
        self._builder_restore = picked  # used by the rebuild right below
        self.show_item(self.index, force=True)

    def _add_type(self):
        values = self._ask("Add a material Type", [("Code", "Brk (three letters)"), ("Description", "Brick")])
        self._add_word(lambda s, code, label: matconv.add_type(s, code, label, naming.CATEGORIES), values,
                       "Type added", "type")

    def _add_material_name(self):
        values = self._ask("Add a material name", [("Word", "Sandblasted (PascalCase)")])
        self._add_word(matconv.add_material_name, values, "Material name added", "name")

    def _add_color(self):
        values = self._ask("Add a color", [("Code", "Tel (three letters)"), ("Name", "Teal"),
                                           ("Color", "#008080 (optional)")])
        self._add_word(matconv.add_color, values, "Color added", "color")

    def _commit_name(self):
        if self._name_edit is not None:
            self._rename(self._name_edit.text().strip())

    def _target(self):
        items = bpy.context.scene.asset_linter.items
        return items[self.index].target if 0 <= self.index < len(items) else None

    def _rename(self, name):
        target = self._target()
        if target is None or not name or name == target.name:
            return
        with bpy.context.temp_override(**self.override()):
            target.name = name
            bpy.ops.ed.undo_push(message="Asset Linter: Rename")
        self.on_change(f"Renamed to {target.name}", True)

    def _set_spatial_class(self):
        obj = self._target()
        ifc_class = naming.missing_spatial_class(obj) if obj is not None else None
        if ifc_class is None:
            return
        with bpy.context.temp_override(**self.override()):
            obj["ifc_class"] = ifc_class
            bpy.ops.ed.undo_push(message="Asset Linter: Set ifc_class")
        self.on_change(f"{obj.name}: ifc_class = {ifc_class}")

    def _mount_row(self, form, obj, s):
        """Floor / wall / ceiling, stored in the "mount" custom property; Auto guesses from the origin."""
        rule = origin.check(obj, s)
        if rule is None:
            form.addRow("Mount", self._value("No geometry of its own: origin not checked"))
            return
        combo = QtWidgets.QComboBox()
        combo.addItem(f"Auto ({rule.mount})" if rule.guessed else "Auto", "")
        for mount in origin.MOUNTS:
            combo.addItem(mount.title(), mount)
        combo.setCurrentIndex(0 if rule.guessed else combo.findData(rule.mount))
        combo.setToolTip("Where the object is installed; decides where its origin belongs.\n"
                         "Stored in the custom property 'mount'.")
        combo.currentIndexChanged.connect(lambda _i: self._set_mount(combo.currentData()))
        form.addRow("Mount", combo)

    def _set_mount(self, mount):
        obj = self._target()
        if obj is None:
            return
        with bpy.context.temp_override(**self.override()):
            if mount:
                obj[origin.MOUNT_KEY] = mount
            elif origin.MOUNT_KEY in obj:
                del obj[origin.MOUNT_KEY]
            bpy.ops.ed.undo_push(message="Asset Linter: Mount")
        self.on_change(f"Mount: {mount or 'auto'}")

    # MARK: step rows (geometry and placement)

    def _placement_rows(self, form, item, obj, s):
        if not item.is_wall:
            form.addRow("Floor plane", self._value(item.used_in or "None below the origin"))

    def _scale_rows(self, form, item, obj, s):
        form.addRow("Scale", self._value(scale.text(scale.scale_of(obj))))
        self._scale_buttons(form, obj)

    def _origin_rows(self, form, item, obj, s):
        self._mount_row(form, obj, s)
        rule = origin.check(obj, s)
        if rule is None:
            return
        key = origin.current_point(obj)
        where = origin.point_name(key) if key else "not on a snap point"
        if rule.manual:
            row = QtWidgets.QHBoxLayout()
            row.addWidget(self._value(f"Set by hand · {where}"), 1)
            auto = QtWidgets.QPushButton("Back to Auto")
            auto.setToolTip("Let the mount rule check this origin again; it stays where it is until you fix it")
            auto.clicked.connect(self._origin_auto)
            row.addWidget(auto)
            form.addRow("Origin", row)
        else:
            form.addRow("Origin", self._value(where))
        if rules.can_keep(item, s):
            self._keep_row(form, "Already right: keep the origin where it is and stop checking it "
                                 "(nothing moves; Back to Auto undoes it)")
        hint = self._value("Click a point on the box in the preview to set the origin by hand")
        hint.setObjectName("hint")
        form.addRow(hint)

    def _origin_auto(self):
        obj = self._target()
        if obj is None:
            return
        with bpy.context.temp_override(**self.override()):
            origin.set_auto(obj)
            bpy.ops.ed.undo_push(message="Asset Linter: Origin Auto")
        self.on_change(f"Origin of {obj.data.name}: checked by its mount again")

    def _normals_rows(self, form, item, obj, s):
        """Which way the faces should point: guessed, or set in the custom property "normals"."""
        result = normals.check(obj)
        if result is None:
            return
        combo = QtWidgets.QComboBox()
        combo.addItem(f"Auto ({result.expected})" if result.guessed else "Auto", "")
        combo.addItem("Outward", normals.OUTWARD)
        combo.addItem("Inward", normals.INWARD)
        combo.setCurrentIndex(0 if result.guessed else combo.findData(result.expected))
        combo.setToolTip("Outward for objects seen from outside, inward for an interior seen from inside (a room).\n"
                         "Auto: inward for an IfcSpace or a closed mesh with other objects inside it.\n"
                         "Stored in the custom property 'normals'.")
        combo.currentIndexChanged.connect(lambda _i: self._set_normals(combo.currentData()))
        form.addRow("Normals", combo)
        shape = "Closed mesh" if result.closed else "Open mesh: only faces against their neighbours count"
        form.addRow("Shape", self._value(shape))
        if result.kept:
            row = QtWidgets.QHBoxLayout()
            row.addWidget(self._value("Kept as is: the normals pass until the mesh changes"), 1)
            again = QtWidgets.QPushButton("Check Again")
            again.setToolTip("Forget Keep As Is and check the faces again")
            again.clicked.connect(self._normals_check_again)
            row.addWidget(again)
            form.addRow("Kept", row)
        elif rules.can_keep(item, s):
            self._keep_row(form, "Already right: accept the normals as they are and stop flagging them "
                                 "(nothing turns; checked again when the mesh changes, or with Check Again)")

    def _normals_check_again(self):
        obj = self._target()
        if obj is None:
            return
        state = bpy.context.scene.asset_linter
        with bpy.context.temp_override(**self.override()):
            normals.check_again(obj)
            operators.rescan_keeping_stage(bpy.context, state)
            bpy.ops.ed.undo_push(message="Asset Linter: Check Normals Again")
        self.on_change(f"Normals of {obj.data.name}: checked again")

    def _set_normals(self, direction):
        obj = self._target()
        if obj is None:
            return
        with bpy.context.temp_override(**self.override()):
            if direction:
                obj[normals.KEY] = direction
            elif normals.KEY in obj:
                del obj[normals.KEY]
            bpy.ops.ed.undo_push(message="Asset Linter: Normals")
        self.on_change(f"Normals: {direction or 'auto'}")

    def _scale_buttons(self, form, obj):
        """The two ways out when the scale can't simply be applied: split the instances, or reset the value."""
        if scale.is_unit(scale.scale_of(obj)):
            return
        row = QtWidgets.QHBoxLayout()
        if scale.can_split(obj):
            split = QtWidgets.QPushButton("Make Single User && Apply")
            split.setToolTip("Give each scale its own copy of the data (instances at the same scale keep sharing "
                             "one), then apply the scale; nothing moves on screen")
            split.clicked.connect(lambda: self._scale_action(scale.split_apply, "Split by scale and applied"))
            row.addWidget(split)
        reset = QtWidgets.QPushButton("Reset to 1, 1, 1")
        reset.setToolTip("Set the scale to 1, 1, 1 without applying it: the object shrinks or grows on screen")
        reset.clicked.connect(lambda: self._scale_action(scale.reset, "Scale reset to 1, 1, 1"))
        row.addWidget(reset)
        form.addRow("Or", row)

    def _scale_action(self, action, note):
        obj = self._target()
        if obj is None:
            return
        state = bpy.context.scene.asset_linter
        with bpy.context.temp_override(**self.override()):
            if action(obj):
                operators.rescan_keeping_stage(bpy.context, state)
                bpy.ops.ed.undo_push(message="Asset Linter: " + note)
        self.on_change(note)

    def _front_rows(self, form, item, obj, s):
        current = front.current_face(obj, s)
        form.addRow("Front axis", self._value(f"{s.front_axis} (set in the conventions)"))
        buttons = QtWidgets.QHBoxLayout()
        buttons.setSpacing(2)
        for face in front.FACES:
            button = QtWidgets.QPushButton(face)
            button.setCheckable(True)
            button.setChecked(face == current)
            button.setToolTip(f"The local {face} side is the front (or click a side in the preview)")
            button.clicked.connect(lambda _checked=False, face=face: self._set_front(face))
            buttons.addWidget(button)
        form.addRow("Front side", buttons)
        if front.check(obj, s).state == front.KEPT:
            form.addRow("Kept", self._value("Front doesn't matter: pick a side above to set one"))
        elif rules.can_keep(item, s):
            self._keep_row(form, "The front doesn't matter for this model (round, symmetric): leave it as it is "
                                 "and stop flagging it (nothing turns; picking a side sets it)")

    def _keep_row(self, form, tip):
        keep = QtWidgets.QPushButton("Keep As Is")
        keep.setToolTip(tip)
        keep.clicked.connect(self._keep)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(keep)
        row.addStretch(1)
        form.addRow("Or", row)

    def _fix(self):
        """The Fix button of a step row: apply its suggestion, then rescan when the step says so."""
        step = self._step_action(rules.apply_fix, lambda step: step.fix_undo)
        if step is not None:
            self.on_change(step.fix_note)

    def _keep(self):
        if self._step_action(rules.keep_as_is, lambda _step: "Keep As Is") is not None:
            self.on_change("Kept as is")

    def _step_action(self, action, undo):
        """Run action(item, s) on the shown step row. Returns its step, or None when no step row is shown."""
        scene = bpy.context.scene
        state = scene.asset_linter
        if not 0 <= self.index < len(state.items):
            return None
        item = state.items[self.index]
        step = steps.of(item.kind)
        if step is None:
            return None
        with bpy.context.temp_override(**self.override()):
            if action(item, scene.asset_linter_conv):
                if step.rescan_after_fix:
                    operators.rescan_keeping_stage(bpy.context, state)  # item is stale from here on
                bpy.ops.ed.undo_push(message="Asset Linter: " + undo(step))
        return step

    def _set_front(self, face):
        obj = self._target()
        if obj is None:
            return
        s = bpy.context.scene.asset_linter_conv
        with bpy.context.temp_override(**self.override()):
            front.set_front(obj, face, s)
            bpy.ops.ed.undo_push(message="Asset Linter: Set Front")
        self.on_change(f"Front of {obj.data.name}: {face} now faces {s.front_axis}")

    def _set_role(self, role):
        items = bpy.context.scene.asset_linter.items
        if 0 <= self.index < len(items) and items[self.index].role != role:
            items[self.index].role = role
            self.on_change("Usage changed")

    # MARK: export check

    def _flatten(self, material):
        form = self._section("Export (USDZ)")
        issues = flatten.check(material)
        if not issues:
            form.addRow(self._value("Flat: exports as shown"))
            return
        for issue in issues:
            # Message on its own line (it wraps), then what export does with it and a button to the node.
            text = self._value(issue.message)
            text.setObjectName("issue" + STATUS_LABELS[issue.severity])
            form.addRow(text)
            row = QtWidgets.QHBoxLayout()
            result = self._value("Baked into a texture on export" if issue.bake is not None
                                 else "Exported inaccurately")
            result.setObjectName("hint")
            row.addWidget(result, 1)
            if issue.node_name:
                show = QtWidgets.QPushButton("Show Node")
                show.setToolTip(f"Show '{issue.node_name}' in the Shader Editor")
                show.clicked.connect(lambda _c=False, name=issue.node_name: self._show_node(material, name))
                row.addWidget(show)
            form.addRow(row)

    def _show_node(self, material, node_name):
        state = bpy.context.scene.asset_linter
        with bpy.context.temp_override(**self.override()):
            navigation.show_in_shader_editor(bpy.context, material, node_name=node_name,
                                             open_new=state.open_shader_editor)

    # MARK: info

    def _info_signature(self, item):
        target = item.target
        if item.kind in OBJECT_KINDS:
            return (tuple(target.matrix_world.translation), tuple(target.dimensions), target.parent,
                    tuple(slot.material for slot in target.material_slots))
        if item.kind == 'TEXTURE':
            return (tuple(target.size), target.filepath, target.colorspace_settings.name)
        return (item.used_in,)

    def _info(self, item, target):
        form = self._section("Info")
        if item.kind in OBJECT_KINDS:
            self._object_info(form, target)
            self._instance_info(form, item, target)
        elif item.kind == 'TEXTURE':
            self._texture_info(form, item, target)
        else:
            self._material_info(form, item, target)

    def _object_info(self, form, obj):
        kind = "Skinned Mesh" if naming.is_skinned(obj) else obj.type.title()
        form.addRow("Type", self._value(kind))
        form.addRow("Parent", self._value(obj.parent.name if obj.parent else ""))
        form.addRow("Collections", self._value(", ".join(c.name for c in obj.users_collection)))
        form.addRow("Location (m)", self._value(_fmt(obj.matrix_world.translation, 4)))
        form.addRow("Rotation (°)", self._value(_fmt((v * 57.2958 for v in obj.rotation_euler), 4)))
        form.addRow("Dimensions (m)", self._value(_fmt(obj.dimensions, 4)))
        if obj.type == 'MESH':
            mesh = obj.data
            form.addRow("Mesh", self._value(f"{len(mesh.vertices):,} vertices · {len(mesh.polygons):,} faces"
                                            f" · {len(mesh.uv_layers)} UV map(s)"))
        elif obj.type == 'EMPTY':
            form.addRow("Display", self._value(f"{obj.empty_display_type.replace('_', ' ').title()}"
                                               f" · size {obj.empty_display_size:g}"))
        elif obj.type == 'ARMATURE':
            skinned = sorted(o.name for o in bpy.context.view_layer.objects
                             if any(m.type == 'ARMATURE' and m.object == obj for m in o.modifiers))
            form.addRow("Bones", self._value(str(len(obj.data.bones))))
            form.addRow("Deforms", self._value("\n".join(skinned)))
        elif obj.type == 'LIGHT':
            light = obj.data
            form.addRow("Light", self._value(f"{light.type.title()} · {light.energy:g} W"))
        elif obj.type == 'CAMERA':
            camera = obj.data
            form.addRow("Camera", self._value(f"{camera.type.title()} · {camera.lens:g} mm"))
        if obj.children:
            children = obj.children_recursive
            form.addRow("Children", self._value(f"{len(obj.children)} direct · {len(children)} in hierarchy"))
        slots = [f"{i + 1}. {slot.material.name if slot.material else '(empty)'}"
                 + (" [object]" if slot.link == 'OBJECT' else "")
                 for i, slot in enumerate(obj.material_slots)]
        form.addRow("Materials", self._value("\n".join(slots)))
        form.addRow("Visible", self._value("Yes" if obj.visible_get() else "No (hidden)"))

    def _instance_info(self, form, item, obj):
        if obj.data is None:
            return
        state = bpy.context.scene.asset_linter
        names = sorted(other.obj.name for other in state.items
                       if other.kind == 'OBJECT' and other.obj and other.obj.data == obj.data)
        if len(names) > 1:
            form.addRow("Instances", self._value(f"{len(names)} objects share {obj.data.name}:\n"
                                                 + "\n".join(names)))

    def _material_info(self, form, item, material):
        form.addRow("Used by", self._value(item.used_in))
        textures = sorted({image.name for _top, _node, image in scanner.iter_textures(material)})
        form.addRow("Textures", self._value("\n".join(textures)))
        tree = material.node_tree
        form.addRow("Nodes", self._value(str(len(tree.nodes)) if tree else "No node tree"))
        method = getattr(material, "surface_render_method", None)
        if method:
            form.addRow("Render Method", self._value(method.title()))
        form.addRow("Users", self._value(str(material.users)))

    def _texture_info(self, form, item, image):
        width, height = image.size
        form.addRow("Size", self._value(f"{width} × {height}" if width else "Not loaded"))
        form.addRow("Color Space", self._value(image.colorspace_settings.name))
        form.addRow("Source", self._value(image.source.title()))
        form.addRow("File", self._value(image.filepath or ""))
        names = texfile.mismatch(image)
        if names is not None:
            row = QtWidgets.QHBoxLayout()
            row.addWidget(self._value(f"{names[0]} → {names[1]}"), 1)
            copy = QtWidgets.QPushButton("Copy File as Named")
            copy.setToolTip("Copy the file next to it under the image's name and use the copy; the original "
                            "stays for other .blend files (delete it yourself when nothing uses it)")
            copy.clicked.connect(self._match_texture_file)
            row.addWidget(copy)
            form.addRow("File name", row)
        form.addRow("Packed", self._value("Yes" if image.packed_file else "No"))
        form.addRow("Used in", self._value(item.used_in))
        form.addRow("Users", self._value(str(image.users)))

    def _match_texture_file(self):
        image = self._target()
        if image is None:
            return
        with bpy.context.temp_override(**self.override()):
            path = texfile.match(image)
            if path is not None:
                bpy.ops.ed.undo_push(message="Asset Linter: Copy Texture File")
        self.on_change(f"Texture file copied as {os.path.basename(path)}" if path else
                       "The texture file could not be copied")

    # MARK: custom properties

    @staticmethod
    def _props_signature(target):
        return tuple((key, repr(target[key])) for key in target.keys() if not key.startswith("_"))

    def _custom_props(self, target):
        box = QtWidgets.QGroupBox("Custom Properties")
        layout = QtWidgets.QVBoxLayout(box)
        keys = [key for key in target.keys() if not key.startswith("_")]

        table = QtWidgets.QTableWidget(len(keys), 2)
        table.setHorizontalHeaderLabels([i18n.tr("Key"), i18n.tr("Value")])
        table.verticalHeader().hide()
        table.horizontalHeader().setStretchLastSection(True)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        for row, key in enumerate(keys):
            value = target[key]
            key_cell = QtWidgets.QTableWidgetItem(key)
            key_cell.setFlags(key_cell.flags() & ~QtCore.Qt.ItemIsEditable)
            value_cell = QtWidgets.QTableWidgetItem(str(value) if isinstance(value, _SIMPLE_TYPES) else repr(value))
            if not isinstance(value, _SIMPLE_TYPES):
                value_cell.setFlags(value_cell.flags() & ~QtCore.Qt.ItemIsEditable)
                value_cell.setToolTip("Only text, numbers and true/false can be edited here")
            table.setItem(row, 0, key_cell)
            table.setItem(row, 1, value_cell)
        table.resizeColumnToContents(0)
        table.setFixedHeight(min(260, 28 + 24 * max(len(keys), 1)))
        table.cellChanged.connect(lambda row, column: self._set_prop(table, row))
        layout.addWidget(table)

        add = QtWidgets.QHBoxLayout()
        new_key = QtWidgets.QLineEdit()
        new_key.setPlaceholderText("key")
        new_value = QtWidgets.QLineEdit()
        new_value.setPlaceholderText("value")
        add_button = QtWidgets.QPushButton("Add")
        add_button.clicked.connect(lambda: self._add_prop(new_key.text(), new_value.text()))
        remove = QtWidgets.QPushButton("Remove")
        remove.setToolTip("Remove the selected property")
        remove.clicked.connect(lambda: self._remove_prop(table))
        for widget, stretch in ((new_key, 1), (new_value, 1), (add_button, 0), (remove, 0)):
            add.addWidget(widget, stretch)
        layout.addLayout(add)
        self._layout.addWidget(box)

    def _set_prop(self, table, row):
        target = self._target()
        key = table.item(row, 0).text()
        if target is None or key not in target:
            return
        old = target[key]
        try:
            value = _parse(table.item(row, 1).text(), old)
        except ValueError:
            self.on_change(f"'{key}' expects a {type(old).__name__}")
            self.show_item(self.index, force=True)
            return
        if value != old:
            self._write(lambda: target.__setitem__(key, value), f"Set {key}")

    def _add_prop(self, key, text):
        target = self._target()
        key = key.strip()
        if target is None or not key:
            return
        if key in target:
            self.on_change(f"'{key}' already exists; edit it in the table")
            return
        self._write(lambda: target.__setitem__(key, _parse(text)), f"Added {key}")

    def _remove_prop(self, table):
        target = self._target()
        row = table.currentRow()
        if target is None or row < 0:
            return
        key = table.item(row, 0).text()
        self._write(lambda: target.__delitem__(key), f"Removed {key}")

    def _write(self, change, note):
        with bpy.context.temp_override(**self.override()):
            change()
            bpy.ops.ed.undo_push(message=f"Asset Linter: {note}")
        self.on_change(note, True)  # a typed value: scan again
        self.show_item(self.index, force=True)


# Colors for the object names set above; kept here so the panel can be used on its own.
QSS = """
QLabel#hint { color: #9DA9B5; }
QLabel#detailsKind { font-weight: bold; font-size: 10pt; }
QLabel#statusError, QLabel#issueError { color: #EB5A5A; }
QLabel#statusWarning, QLabel#issueWarning { color: #EBAF3C; }
QLabel#statusOK { color: #78C378; }
QLabel#suggestion { color: #9DA9B5; }
QGroupBox { font-weight: bold; margin-top: 10px; padding-top: 6px; }
QGroupBox QLabel, QGroupBox QLineEdit, QGroupBox QTableWidget { font-weight: normal; }
"""
