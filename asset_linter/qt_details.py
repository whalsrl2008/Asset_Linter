"""Right-hand panel of the Qt sheet: edit the active item and see everything known about it."""

import bpy
from PySide6 import QtCore, QtWidgets

from . import conventions as cv
from . import flatten, front, navigation, operators, origin, rules, scale, scanner
from .properties import OBJECT_KINDS, ROLE_ITEMS

KIND_LABELS = {'OBJECT': "Object", 'MATERIAL': "Material", 'TEXTURE': "Texture", 'FLATTEN': "Shader (export check)",
               'PLACE': "Placement (hierarchy)", 'FRONT': "Front", 'ORIGIN': "Origin",
               'SCALE': "Scale"}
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

    def _show_empty(self, text):
        label = QtWidgets.QLabel(text)
        label.setObjectName("hint")
        label.setAlignment(QtCore.Qt.AlignCenter)
        self.setWidget(label)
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
        if item.kind == 'FLATTEN':
            self._flatten(item.mat)
        self._info(item, target)
        self._custom_props(target)
        self._layout.addStretch(1)
        self.setWidget(page)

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

        placement = item.kind == 'PLACE'
        if evaluation.suggestion:
            row = QtWidgets.QHBoxLayout()
            suggestion = self._value(evaluation.suggestion)
            suggestion.setObjectName("suggestion")
            fixes = item.kind in {'FRONT', 'ORIGIN', 'SCALE'}
            apply = QtWidgets.QPushButton("Fix" if fixes else ("Set" if item.is_wall else "Group")
                                          if placement else "Apply")
            if item.kind == 'FRONT':
                apply.setToolTip("Turn the mesh so that side faces the front axis; nothing moves on screen")
                apply.clicked.connect(self._fix_front)
            elif item.kind == 'ORIGIN':
                apply.setToolTip("Move the origin without moving the mesh (instances follow)")
                apply.clicked.connect(self._fix_origin)
            elif item.kind == 'SCALE':
                apply.setToolTip("Scale the data and set the object back to 1, 1, 1; nothing moves on screen "
                                 "(instances follow)")
                apply.clicked.connect(self._fix_scale)
            elif placement:
                apply.setToolTip("Set ifc_class = IfcWall" if item.is_wall else
                                 "Put the floor plane and this object under the space empty (created when missing)")
                apply.clicked.connect(self._group)
            else:
                apply.setToolTip("Rename to the suggested name")
                apply.clicked.connect(lambda: self._rename(evaluation.suggestion))
            row.addWidget(suggestion, 1)
            row.addWidget(apply)
            form.addRow("Fix" if fixes else ("Set" if item.is_wall else "Group under") if placement
                        else "Suggestion", row)
        if placement and not item.is_wall:
            form.addRow("Floor plane", self._value(item.used_in or "None below the origin"))

        if item.kind == 'ORIGIN':
            self._origin_rows(form, target, s)
        if item.kind == 'FRONT':
            self._front_rows(form, target, s)
        if item.kind == 'SCALE':
            form.addRow("Scale", self._value(scale.text(scale.scale_of(target))))
            self._scale_buttons(form, target)
        if item.kind not in {'FLATTEN', 'PLACE', 'FRONT', 'ORIGIN', 'SCALE'}:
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
                box.addWidget(label)
            form.addRow("Issues", box)
        else:
            form.addRow("Issues", self._value(f"Front faces {s.front_axis}" if item.kind == 'FRONT'
                                              else "Set by hand" if item.kind == 'ORIGIN' and origin.is_manual(target)
                                              else "Where its mount puts it" if item.kind == 'ORIGIN'
                                              else "Scale 1, 1, 1" if item.kind == 'SCALE'
                                              else "Wall, not grouped into a space" if item.is_wall
                                              else "Grouped" if placement and item.used_in
                                              else "Not on a floor plane" if placement
                                              else "Follows the convention"))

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
        self.on_change(f"Renamed to {target.name}")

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

    def _origin_rows(self, form, obj, s):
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

    def _fix_scale(self):
        scene = bpy.context.scene
        state = scene.asset_linter
        if not 0 <= self.index < len(state.items):
            return
        with bpy.context.temp_override(**self.override()):
            if rules.apply_fix(state.items[self.index], scene.asset_linter_conv):
                operators.rescan_keeping_stage(bpy.context, state)
                bpy.ops.ed.undo_push(message="Asset Linter: Apply Scale")
        self.on_change("Scale applied")

    def _fix_origin(self):
        scene = bpy.context.scene
        state = scene.asset_linter
        if not 0 <= self.index < len(state.items):
            return
        with bpy.context.temp_override(**self.override()):
            if rules.apply_fix(state.items[self.index], scene.asset_linter_conv):
                operators.rescan_keeping_stage(bpy.context, state)
                bpy.ops.ed.undo_push(message="Asset Linter: Fix Origin")
        self.on_change("Origin moved")

    def _front_rows(self, form, obj, s):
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

    def _set_front(self, face):
        obj = self._target()
        if obj is None:
            return
        s = bpy.context.scene.asset_linter_conv
        with bpy.context.temp_override(**self.override()):
            front.set_front(obj, face, s)
            bpy.ops.ed.undo_push(message="Asset Linter: Set Front")
        self.on_change(f"Front of {obj.data.name}: {face} now faces {s.front_axis}")

    def _fix_front(self):
        scene = bpy.context.scene
        state = scene.asset_linter
        if not 0 <= self.index < len(state.items):
            return
        with bpy.context.temp_override(**self.override()):
            if rules.apply_fix(state.items[self.index], scene.asset_linter_conv):
                bpy.ops.ed.undo_push(message="Asset Linter: Set Front")
        self.on_change("Front turned")

    def _group(self):
        scene = bpy.context.scene
        state = scene.asset_linter
        if not 0 <= self.index < len(state.items):
            return
        with bpy.context.temp_override(**self.override()):
            if rules.apply_fix(state.items[self.index], scene.asset_linter_conv):
                operators.rescan_keeping_stage(bpy.context, state)
                bpy.ops.ed.undo_push(message="Asset Linter: Group")
        self.on_change("Grouped")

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
        kind = "Skinned Mesh" if rules.is_skinned(obj) else obj.type.title()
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
        form.addRow("Packed", self._value("Yes" if image.packed_file else "No"))
        form.addRow("Used in", self._value(item.used_in))
        form.addRow("Users", self._value(str(image.users)))

    # MARK: custom properties

    @staticmethod
    def _props_signature(target):
        return tuple((key, repr(target[key])) for key in target.keys() if not key.startswith("_"))

    def _custom_props(self, target):
        box = QtWidgets.QGroupBox("Custom Properties")
        layout = QtWidgets.QVBoxLayout(box)
        keys = [key for key in target.keys() if not key.startswith("_")]

        table = QtWidgets.QTableWidget(len(keys), 2)
        table.setHorizontalHeaderLabels(["Key", "Value"])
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
        self.on_change(note)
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
