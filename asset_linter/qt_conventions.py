"""The naming convention's settings in the Qt sheet, with its JSON presets."""

import functools

import bpy
from PySide6 import QtWidgets

SECTIONS = (
    ("General", ("max_length", "ascii_only", "forbid_numbered")),
    ("Objects", ("object_case", "object_categories", "number_digits", "prefix_mesh", "prefix_skinned",
                 "prefix_armature", "prefix_light", "prefix_camera", "prefix_empty", "prefix_curve", "prefix_other",
                 "object_pattern")),
    ("Hierarchy", ("floor_pattern", "wall_pattern", "front_axis")),
    ("Materials", ("material_structure", "texture_folders", "custom_types", "custom_material_names", "custom_colors",
                   "material_case", "prefix_material", "material_pattern")),
    ("Textures", ("texture_case", "prefix_texture", "texture_require_suffix", "suffix_base_color", "suffix_normal",
                  "suffix_roughness", "suffix_metallic", "suffix_specular", "suffix_emission", "suffix_alpha",
                  "suffix_height", "suffix_packed", "suffix_subsurface", "suffix_coat", "suffix_transmission",
                  "texture_pattern")),
)
_INT_LIMIT = 2 ** 31 - 1


def _settings():
    return bpy.context.scene.asset_linter_conv


class ConventionsPanel(QtWidgets.QWidget):
    """on_change(identifier) runs after a setting was written to the scene."""

    def __init__(self, on_change, on_load, on_save, parent=None):
        super().__init__(parent)
        self._on_change = on_change
        self._editors = {}  # identifier: (widget, show the value in it)

        load = QtWidgets.QPushButton("Load Convention")
        load.clicked.connect(lambda: on_load())
        save = QtWidgets.QPushButton("Save Convention")
        save.clicked.connect(lambda: on_save())
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(load)
        buttons.addWidget(save)

        page = QtWidgets.QWidget()
        sections = QtWidgets.QVBoxLayout(page)
        sections.setContentsMargins(4, 4, 4, 4)
        properties = _settings().bl_rna.properties
        for title, identifiers in SECTIONS:
            box = QtWidgets.QGroupBox(title)
            form = QtWidgets.QFormLayout(box)
            form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
            for identifier in identifiers:
                prop = properties[identifier]
                widget = self._editor(prop)
                if prop.description:
                    widget.setToolTip(prop.description)
                form.addRow(prop.name, widget)
            sections.addWidget(box)
        sections.addStretch(1)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(page)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(buttons)
        layout.addWidget(scroll, 1)
        self.load()

    def _editor(self, prop):
        identifier = prop.identifier
        if prop.type == 'BOOLEAN':
            widget = QtWidgets.QCheckBox()
            widget.toggled.connect(functools.partial(self._write, identifier))
            show = widget.setChecked
        elif prop.type == 'INT':
            widget = QtWidgets.QSpinBox()
            widget.setRange(max(prop.hard_min, -_INT_LIMIT), min(prop.hard_max, _INT_LIMIT))
            widget.setKeyboardTracking(False)
            widget.valueChanged.connect(functools.partial(self._write, identifier))
            show = widget.setValue
        elif prop.type == 'ENUM':
            widget = QtWidgets.QComboBox()
            for item in prop.enum_items:
                widget.addItem(item.name, item.identifier)
            widget.currentIndexChanged.connect(functools.partial(self._write_choice, identifier))
            show = functools.partial(self._show_choice, identifier)
        else:
            widget = QtWidgets.QLineEdit()
            widget.setProperty("noTranslate", True)
            widget.editingFinished.connect(functools.partial(self._write_text, identifier))
            show = widget.setText
        self._editors[identifier] = (widget, show)
        return widget

    def _write_choice(self, identifier, _index):
        self._write(identifier, self._editors[identifier][0].currentData())

    def _write_text(self, identifier):
        self._write(identifier, self._editors[identifier][0].text())

    def _show_choice(self, identifier, value):
        widget = self._editors[identifier][0]
        widget.setCurrentIndex(widget.findData(value))

    def _write(self, identifier, value):
        s = _settings()
        if getattr(s, identifier) != value:
            setattr(s, identifier, value)
            self._on_change(identifier)

    def load(self):
        """Show the scene's values; the field being typed in keeps its text."""
        s = _settings()
        for identifier, (widget, show) in self._editors.items():
            if widget.hasFocus():
                continue
            widget.blockSignals(True)
            show(getattr(s, identifier))
            widget.blockSignals(False)
