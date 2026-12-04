"""Qt widgets for the sheet window. Imported only after blender_qt.init()."""

import time

import bpy
from PySide6 import QtCore, QtGui, QtWidgets

from . import conventions as cv
from . import front, guid, hide_done, i18n, isolate, naming, navigation, normals, operators, origin, qt_conventions, qt_details, qt_preview, rules, scanner, steps
from .properties import INSTANCE_KINDS, SCOPE_ITEMS, STAGE_ITEMS, STAGE_KINDS

COLUMNS = ("Type", "Name", "Status", "Issue", "Suggestion", "Info")
COL_NAME, COL_STATUS, COL_SUGGESTION = 1, 2, 4
KIND_LABELS = {'OBJECT': "Object", 'MATERIAL': "Material", 'TEXTURE': "Texture", 'FLATTEN': "Shader",
               'PLACE': "Placement", 'FRONT': "Front", 'ORIGIN': "Origin",
               'SCALE': "Scale", 'NORMALS': "Normals"}
STATUS_WORST = (cv.ERROR, cv.WARNING, cv.OK)
STATUS_LABELS = {cv.OK: "OK", cv.WARNING: "Warning", cv.ERROR: "Error"}
STATUS_RANK = {cv.ERROR: 0, cv.WARNING: 1, cv.OK: 2}
STATUS_COLORS = {
    cv.ERROR: QtGui.QColor(235, 90, 90),
    cv.WARNING: QtGui.QColor(235, 175, 60),
    cv.OK: QtGui.QColor(120, 195, 120),
}
_HELP_ICON = []


def _help_icon():
    if not _HELP_ICON:
        _HELP_ICON.append(qt_details.help_icon())
    return _HELP_ICON[0]


# Rows fixed in this session: a quiet green behind the row.
FIXED_BACKGROUND = QtGui.QColor(48, 92, 62)


# Applied on top of QDarkStyleSheet. blender-qt keeps forcing 96 DPI fonts into the application,
# which reads too large on macOS, so the window sets its own sizes.
_SHEET_QSS = """
QWidget { font-size: 8pt; }
QTableView { font-size: 8pt; }
QHeaderView::section { padding: 3px 8px; font-size: 8pt; font-weight: bold; }
QTableView::item { padding: 0 6px; }
QPushButton { padding: 4px 12px; }
QPushButton#step { padding: 6px 3px; }
QPushButton#step:checked, QPushButton#view:checked { background-color: #346792; border-color: #4A8FC7; color: white; }
QPushButton#view { padding: 4px 8px; }
QPushButton#next { font-weight: bold; }
QLabel#statusLine { color: #9DA9B5; padding: 2px; }
QLabel#stepHint { color: #9DA9B5; }
QToolTip { font-size: 8pt; padding: 3px 6px; }
"""


def _stylesheet():
    """QDarkStyleSheet when it is installed, plus the sheet's own sizing."""
    own = _SHEET_QSS + qt_details.QSS
    try:
        import qdarkstyle
    except ImportError:
        return own
    return qdarkstyle.load_stylesheet(qt_api="pyside6") + own


def _status_icon(color):
    pixmap = QtGui.QPixmap(10, 10)
    pixmap.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setBrush(color)
    painter.setPen(QtCore.Qt.NoPen)
    painter.drawEllipse(1, 1, 8, 8)
    painter.end()
    return QtGui.QIcon(pixmap)


STATUS_ICONS = {status: _status_icon(color) for status, color in STATUS_COLORS.items()}


def _override():
    """Context for bpy calls from Qt slots, which run from a timer outside any Blender window."""
    window = navigation.main_window(bpy.context)
    if window is None:
        return {}
    area = next((a for a in window.screen.areas if a.type == 'VIEW_3D'), None)
    if area is None:
        return {"window": window, "screen": window.screen}
    region = next((r for r in area.regions if r.type == 'WINDOW'), None)
    return {"window": window, "screen": window.screen, "area": area, "region": region}


class Row:
    """Snapshot of one sheet item; `index` points back into scene.asset_linter.items."""

    __slots__ = ("index", "kind", "name", "status", "issues", "suggestion", "info",
                 "instance_key", "instances", "lead", "member", "shown_status", "hidden_issues", "key", "fixed",
                 "shown_fixed", "has_help")

    def __init__(self, index, item, s):
        target = item.target
        evaluation = rules.evaluate(item, s)
        self.index = index
        self.kind = item.kind
        self.name = target.name if target else "(removed)"
        self.status = evaluation.status
        self.issues = [message for _, message in evaluation.issues]
        self.suggestion = evaluation.suggestion
        if item.kind == 'PLACE' and self.suggestion and not item.is_wall:
            self.suggestion = "→ " + self.suggestion
        self.info = rules.info_text(item) if target else ""
        self.has_help = any(naming.issue_help(message, s) for message in self.issues)
        # Alt+D duplicates share data: the first one leads a collapsible group of them.
        self.instance_key = item.instance_key if item.kind in INSTANCE_KINDS and item.instances > 1 else ""
        self.instances = 1
        self.lead = False  # leads a group of instances
        self.member = False  # shown under its group's lead
        self.shown_status = self.status  # a collapsed lead shows the worst status of its group
        self.hidden_issues = 0
        # The same data-block in the same step, across renames and rescans.
        self.key = (item.kind, target.as_pointer()) if target else None
        self.fixed = False  # had issues earlier in this session and has none now
        self.shown_fixed = False  # a collapsed lead is marked when any of its instances is


class SheetModel(QtCore.QAbstractTableModel):
    """All rows from the scene, filtered and sorted here rather than in a QSortFilterProxyModel,
    which crashed inside Blender with PySide6 6.12."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.all_rows = []
        self.rows = []
        self.kinds = STAGE_KINDS['OBJECTS']
        self.issues_only = False
        self.text = ""
        self.compact = False  # Simple view: names only, with the status dot next to them
        self.sort_column = -1
        self.sort_order = QtCore.Qt.AscendingOrder
        self.expanded = set()  # instance keys whose members are listed
        # Rows that had issues, and those of them fixed since: marked in the list until the window closes.
        self.troubled = set()
        self.fixed = set()

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=QtCore.Qt.DisplayRole):
        if orientation == QtCore.Qt.Horizontal and role == QtCore.Qt.DisplayRole:
            return i18n.tr(COLUMNS[section])
        return None

    def flags(self, index):
        flags = super().flags(index)
        if index.column() == COL_NAME:
            flags |= QtCore.Qt.ItemIsEditable
        return flags

    def _text(self, row, column):
        if column == 3:
            extra = len(row.issues) - 1
            text = (i18n.tr_any(row.issues[0]) + (f" (+{extra})" if extra > 0 else "")) if row.issues else ""
            if row.hidden_issues:
                more = (f"문제가 있는 인스턴스 {row.hidden_issues}개 더" if i18n.korean()
                        else f"{row.hidden_issues} more instance(s) with issues")
                text = f"{text} · {more}" if text else more
            return text
        if column == COL_NAME:
            if row.lead:
                arrow = "▾" if row.instance_key in self.expanded else "▸"
                return f"{arrow} {row.name}   ×{row.instances}"
            return f"      {row.name}" if row.member else row.name
        return (i18n.tr(KIND_LABELS[row.kind]), None, i18n.tr(STATUS_LABELS[row.shown_status]), None,
                i18n.tr_any(row.suggestion), i18n.tr_any(row.info))[column]

    def toggle(self, row):
        """Expand or collapse the instances led by the row."""
        if not row.lead:
            return False
        self.expanded ^= {row.instance_key}
        self._publish()
        return True

    def data(self, index, role=QtCore.Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        column = index.column()
        if role == QtCore.Qt.EditRole:
            return row.name if column == COL_NAME else self._text(row, column)
        if role == QtCore.Qt.DisplayRole:
            return self._text(row, column)
        if role == QtCore.Qt.DecorationRole and column == 3 and row.has_help and not self.compact:
            return _help_icon()  # hover the issue for the list to pick from
        if role == QtCore.Qt.DecorationRole and column == (COL_NAME if self.compact else COL_STATUS):
            return STATUS_ICONS[row.shown_status]
        if role == QtCore.Qt.ToolTipRole and column == COL_NAME and row.lead:
            return (f"{row.instances} objects share this object's data (Alt+D duplicates). Mesh and materials "
                    "are checked once; names are checked per object. Click the arrow to list them.")
        if role == QtCore.Qt.ToolTipRole and column == COL_NAME and self.compact:
            return "\n".join([f"{i18n.tr(KIND_LABELS[row.kind])} · {i18n.tr(STATUS_LABELS[row.status])}",
                              *(i18n.tr_any(m) for m in row.issues)])
        if role == QtCore.Qt.ForegroundRole:
            if column == COL_STATUS:
                return STATUS_COLORS[row.shown_status]
            if column == COL_SUGGESTION:
                return QtGui.QColor(150, 150, 150)
        if role == QtCore.Qt.ToolTipRole and column == 3 and row.issues:
            s = bpy.context.scene.asset_linter_conv
            helps = [i18n.tr_any(h) for h in dict.fromkeys(naming.issue_help(m, s) for m in row.issues) if h]
            return "\n\n".join(["\n".join(i18n.tr_any(m) for m in row.issues), *helps])
        if role == QtCore.Qt.BackgroundRole and row.shown_fixed:
            return FIXED_BACKGROUND
        if role == QtCore.Qt.ToolTipRole and row.shown_fixed:
            return "Fixed in this session (had issues, has none now)"
        return None

    def setData(self, index, value, role=QtCore.Qt.EditRole):
        if role != QtCore.Qt.EditRole or index.column() != COL_NAME:
            return False
        value = str(value).strip()
        row = self.rows[index.row()]
        if not value or value == row.name:
            return False
        target = bpy.context.scene.asset_linter.items[row.index].target
        if target is None:
            return False
        window = self.parent()
        working = window._working_on(row) if hasattr(window, "_working_on") else None
        with bpy.context.temp_override(**_override()):
            target.name = value
            bpy.ops.ed.undo_push(message="Asset Linter: Rename")
        self.refresh()
        # Typed and entered: scan again once the cell editor has closed, then on to the next name to fix.
        if hasattr(window, "rescan"):
            QtCore.QTimer.singleShot(0, lambda: (window.rescan(f"Renamed to {target.name}"),
                                                 window._move_on(working)))
        return True

    # MARK: filtering and sorting

    def set_filter(self, kinds=None, issues_only=None, text=None):
        if kinds is not None:
            self.kinds = kinds
        if issues_only is not None:
            self.issues_only = issues_only
        if text is not None:
            self.text = text.lower()
        self._publish()

    def set_compact(self, compact):
        self.compact = compact
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(COLUMNS) - 1))

    def sort(self, column, order=QtCore.Qt.AscendingOrder):
        self.sort_column = column
        self.sort_order = order
        self._publish()

    def _accepts(self, row):
        if row.kind not in self.kinds:
            return False
        if self.issues_only and row.status == cv.OK:
            return False
        return not self.text or self.text in row.name.lower()

    def _sort_key(self, row):
        if self.sort_column == COL_STATUS:
            return STATUS_RANK[row.status]
        if self.sort_column == COL_NAME:
            return row.name.lower()
        return self._text(row, self.sort_column).lower()

    def _group_instances(self, rows):
        """Collapse each set of instances under its first row; expanded members follow their lead."""
        groups = {}
        for row in rows:
            row.lead = row.member = False
            row.shown_status, row.hidden_issues = row.status, 0
            row.shown_fixed = row.fixed
            if row.instance_key:
                groups.setdefault(row.instance_key, []).append(row)
        result = []
        for row in rows:
            members = groups.get(row.instance_key) if row.instance_key else None
            if not members or len(members) < 2:
                result.append(row)
                continue
            if row is not members[0]:
                continue  # listed under its lead
            row.lead = True
            row.instances = len(members)
            result.append(row)
            if row.instance_key in self.expanded:
                for member in members[1:]:
                    member.member = True
                    result.append(member)
            else:
                row.shown_status = next(s for s in STATUS_WORST if s in {m.status for m in members})
                row.hidden_issues = sum(1 for m in members[1:] if m.status != cv.OK)
                row.shown_fixed = any(m.fixed for m in members)
        return result

    def _publish(self):
        rows = [row for row in self.all_rows if self._accepts(row)]
        if self.sort_column >= 0:
            rows.sort(key=self._sort_key, reverse=self.sort_order == QtCore.Qt.DescendingOrder)
        rows = self._group_instances(rows)
        same_shape = len(rows) == len(self.rows) and all(a.index == b.index for a, b in zip(rows, self.rows))
        if same_shape:
            # Keep rows in place (an open cell editor and the selection survive) and only repaint them.
            self.rows = rows
            if rows:
                self.dataChanged.emit(self.index(0, 0), self.index(len(rows) - 1, len(COLUMNS) - 1))
        else:
            self.beginResetModel()
            self.rows = rows
            self.endResetModel()

    def refresh(self):
        scene = bpy.context.scene
        s = scene.asset_linter_conv
        self.all_rows = [Row(i, item, s) for i, item in enumerate(scene.asset_linter.items)]
        for row in self.all_rows:
            if row.key is None:
                continue
            if row.status != cv.OK:
                self.troubled.add(row.key)
                self.fixed.discard(row.key)
            elif row.key in self.troubled:
                self.fixed.add(row.key)
            row.fixed = row.key in self.fixed
        self._publish()


class SheetWindow(QtWidgets.QWidget):
    """List on the left, 3D preview in the middle, details of the active item on the right."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AssetLinterSheet")
        self.setWindowTitle("Asset Linter")

        self.model = SheetModel(self)
        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_list())
        splitter.addWidget(self._build_preview())
        self.details = qt_details.DetailsPanel(self._on_details_change, _override)
        self.conventions = qt_conventions.ConventionsPanel(
            self._on_convention_change,
            lambda: self._browse(bpy.ops.asset_linter.preset_load, "Choose a file in the Blender window"),
            lambda: self._browse(bpy.ops.asset_linter.preset_save))
        # The right side shows the selected item, or the convention while Conventions is pressed.
        self.side = QtWidgets.QStackedWidget()
        self.side.addWidget(self.details)
        self.side.addWidget(self.conventions)
        splitter.addWidget(self.side)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([520, 560, 400])

        self.status = QtWidgets.QLabel()
        self.status.setObjectName("statusLine")

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(6)
        # Keep the window usable on displays narrower than the three panels' combined minimum.
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(splitter)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.status)
        self._shown_stage = None
        self._guid_note = ""  # shown once in the status line after GUIDs were given
        self.skip_guids = False  # set by an undo or redo: the refresh after it gives no GUIDs
        self._shown_index = None

        self.setStyleSheet(_stylesheet())
        self.set_view_mode('DETAILED')

        screen = QtGui.QGuiApplication.screenAt(QtGui.QCursor.pos()) or QtGui.QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            self.resize(min(1480, int(available.width() * 0.95)), min(780, int(available.height() * 0.90)))
            self.move(available.center() - self.rect().center())
        else:
            self.resize(1480, 780)

        # blender-qt only flushes posted events and never runs processEvents(), so QTimers never fire.
        # Deferred work goes through Blender timers instead.
        self._refresh_pending = False
        self._refresh_cost = 0.0
        self._visual_change = False
        self._skip_preview = False
        # Renames from the Outliner or scripts don't reliably fire Blender handlers, so compare names once a second.
        bpy.app.timers.register(self._poll_names, first_interval=1.0, persistent=True)

    # MARK: layout

    def _build_list(self):
        self.scope = QtWidgets.QComboBox()
        for key, label, _ in SCOPE_ITEMS:
            self.scope.addItem(label, key)
        scan = QtWidgets.QPushButton("Scan")
        scan.clicked.connect(self.scan)
        self.auto_focus = QtWidgets.QCheckBox("Focus on select")
        self.auto_focus.setChecked(True)
        self.auto_focus.setToolTip("Select and frame the item in Blender's 3D View and Shader Editor")
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.scope)
        top.addWidget(scan)
        top.addStretch(1)
        top.addWidget(self.auto_focus)
        self.conventions_button = QtWidgets.QPushButton("Conventions")
        self.conventions_button.setCheckable(True)
        self.conventions_button.setToolTip("Naming convention and its presets")
        self.conventions_button.toggled.connect(self._show_conventions)
        objects_csv = QtWidgets.QPushButton("Objects CSV")
        objects_csv.setToolTip("Write every object with its class, spatial location in the hierarchy and custom "
                               "properties")
        objects_csv.clicked.connect(lambda: self._browse(bpy.ops.asset_linter.export_objects))
        sheet_csv = QtWidgets.QPushButton("Sheet CSV")
        sheet_csv.setToolTip("Write the sheet with issues and suggestions to a CSV file")
        sheet_csv.clicked.connect(self.export_sheet)
        for button in (self.conventions_button, objects_csv, sheet_csv):
            top.addWidget(button)

        # Steps, kept in scene.asset_linter.stage.
        self.step_buttons = {}
        self.step_group = QtWidgets.QButtonGroup(self)
        self.step_group.setExclusive(True)
        steps = QtWidgets.QHBoxLayout()
        steps.setSpacing(3)
        for number, (key, label, description, *_) in enumerate(STAGE_ITEMS, 1):
            # Six steps share the list width: the number goes in the tooltip.
            button = QtWidgets.QPushButton(label)
            button.setObjectName("step")
            button.setCheckable(True)
            button.setToolTip(description)
            button.clicked.connect(lambda _checked=False, key=key: self.set_stage(key))
            self.step_group.addButton(button)
            self.step_buttons[key] = (button, label)
            steps.addWidget(button, 1)
        self.step_hint = QtWidgets.QLabel()
        self.step_hint.setObjectName("stepHint")
        self.next_step = QtWidgets.QPushButton()
        self.next_step.setObjectName("next")
        self.next_step.clicked.connect(self.go_next_stage)
        hint = QtWidgets.QHBoxLayout()
        hint.addWidget(self.step_hint, 1)
        hint.addWidget(self.next_step)

        # Filters and the Detailed / Simple list switch.
        self.issues_only = QtWidgets.QCheckBox("Issues only")
        self.issues_only.toggled.connect(lambda on: self.model.set_filter(issues_only=on))
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Filter by name")
        self.search.textChanged.connect(lambda text: self.model.set_filter(text=text))
        self.view_buttons = {}
        view_group = QtWidgets.QButtonGroup(self)
        filters = QtWidgets.QHBoxLayout()
        filters.setSpacing(4)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.issues_only)
        filters.addSpacing(8)
        for mode, label, tip in (('DETAILED', "Detailed", "Show type, status, issue, suggestion and info columns"),
                                 ('SIMPLE', "Simple", "Show only names with their status")):
            button = QtWidgets.QPushButton(label)
            button.setObjectName("view")
            button.setCheckable(True)
            button.setToolTip(tip)
            button.clicked.connect(lambda _checked=False, mode=mode: self.set_view_mode(mode))
            view_group.addButton(button)
            self.view_buttons[mode] = button
            filters.addWidget(button)

        self.table = QtWidgets.QTableView()
        self.table.setModel(self.model)
        # Errors first by default; enabling sorting applies the indicator.
        self.table.horizontalHeader().setSortIndicator(COL_STATUS, QtCore.Qt.AscendingOrder)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked
                                   | QtWidgets.QAbstractItemView.EditKeyPressed)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        rows = self.table.verticalHeader()
        rows.hide()
        # The hidden row header's minimum (sized from the stylesheet font) would otherwise win over 22.
        rows.setMinimumSectionSize(18)
        rows.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        rows.setDefaultSectionSize(22)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(True)
        header.setDefaultAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        for column, width in enumerate((70, 200, 80, 240, 180)):
            self.table.setColumnWidth(column, width)
        self.table.selectionModel().currentRowChanged.connect(self._on_current_row)
        self.table.clicked.connect(self._on_click)

        # Bottom row: naming steps rename, the export step exports.
        self.apply_selected_button = QtWidgets.QPushButton("Apply to Selected")
        self.apply_selected_button.clicked.connect(self.apply_selected)
        self.apply_visible_button = QtWidgets.QPushButton("Apply All Visible")
        self.apply_visible_button.clicked.connect(self.apply_visible)
        self.keep_button = QtWidgets.QPushButton("Keep Selected As Is")
        self.keep_button.clicked.connect(self.keep_selected)
        self.export_button = QtWidgets.QPushButton("Export USDZ…")
        self.export_button.setToolTip("Scan again and export; refused while names have errors")
        self.export_button.clicked.connect(self.export_usdz)
        bottom = QtWidgets.QHBoxLayout()
        bottom.addStretch(1)
        for widget in (self.keep_button, self.apply_selected_button, self.apply_visible_button, self.export_button):
            bottom.addWidget(widget)

        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(6)
        for part in (top, steps, hint, filters):
            layout.addLayout(part)
        layout.addWidget(self.table, 1)
        layout.addLayout(bottom)
        panel.setMinimumWidth(320)
        return panel

    def _build_preview(self):
        self.preview = qt_preview.PreviewWidget()
        self.shading = QtWidgets.QComboBox()
        for key, label in qt_preview.SHADING_ITEMS:
            self.shading.addItem(label, key)
        self.shading.currentIndexChanged.connect(self._set_shading)
        self.overlays = QtWidgets.QCheckBox("Overlays")
        self.overlays.setToolTip("Grid, selection outline and other 3D View overlays")
        self.overlays.toggled.connect(self._set_overlays)
        self.isolate = QtWidgets.QCheckBox("Isolate")
        self.isolate.setToolTip("Show the selected item as usual and everything else as a translucent ghost")
        self.isolate.toggled.connect(self.set_isolate)
        self.hide_done = QtWidgets.QCheckBox("Hide Done")
        self.hide_done.setToolTip("Hide the models that passed every step, with their materials and textures. "
                                  "The selected item stays visible")
        self.hide_done.toggled.connect(self.set_hide_done)
        self.ghost_alpha = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.ghost_alpha.setRange(0, 100)
        self.ghost_alpha.setFixedWidth(90)
        self.ghost_alpha.setToolTip("Ghost opacity")
        self.ghost_alpha.valueChanged.connect(self.set_ghost_alpha)
        frame = QtWidgets.QPushButton("Frame")
        frame.setToolTip("Point the preview at the selected item again (or double-click the preview)")
        frame.clicked.connect(self.preview.reframe)

        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(6)
        for widget in (self.shading, self.overlays, self.isolate, self.ghost_alpha, self.hide_done):
            bar.addWidget(widget)
        bar.addStretch(1)
        bar.addWidget(frame)

        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(6)
        layout.addLayout(bar)
        layout.addWidget(self.preview, 1)
        return panel

    def set_view_mode(self, mode):
        """Detailed shows every column; Simple shows names with a status dot."""
        self.model.set_compact(mode == 'SIMPLE')
        for column in range(len(COLUMNS)):
            self.table.setColumnHidden(column, mode == 'SIMPLE' and column != COL_NAME)
        self.view_buttons[mode].setChecked(True)

    def _set_shading(self, _index):
        self.preview.shading = self.shading.currentData()
        self.preview.request()

    def _set_overlays(self, on):
        self.preview.overlays = on
        self.preview.request()

    def _on_details_change(self, note, rescan=False):
        working = self._working_on()  # the list still shows the row as it was before the edit
        _redraw_blender()
        if rescan:
            self.rescan(note)
        else:
            self.refresh(note)
        self._move_on(working)
        self.preview.request()

    def rescan(self, note=""):
        """Scan again after a typed change, staying on the same step and the same item."""
        state = bpy.context.scene.asset_linter
        active = state.items[state.active_index] if 0 <= state.active_index < len(state.items) else None
        key = (active.kind, active.target.as_pointer()) if active is not None and active.target else None
        with bpy.context.temp_override(**_override()):
            operators.rescan_keeping_stage(bpy.context, state)
        if key is not None:
            index = next((i for i, item in enumerate(state.items)
                          if item.target is not None and (item.kind, item.target.as_pointer()) == key), -1)
            if index >= 0:
                operators.set_active_index(state, index)
        _redraw_blender()
        self.refresh(note)
        self._select_active(state)

    def _select_active(self, state):
        """Select the active item's row without moving Blender's views."""
        row = next((r for r, x in enumerate(self.model.rows) if x.index == state.active_index), None)
        if row is None:
            return
        selection = self.table.selectionModel()
        selection.blockSignals(True)
        self.table.selectRow(row)
        selection.blockSignals(False)
        self.table.viewport().update()

    # MARK: data

    def schedule_refresh(self, visual=True):
        """Debounced: many Blender updates in a row cause one refresh. A slow refresh waits longer, so that on
        a heavy scene it never takes more than a fifth of Blender's time."""
        self._visual_change = self._visual_change or visual
        if not self._refresh_pending:
            self._refresh_pending = True
            bpy.app.timers.register(self._deferred_refresh, first_interval=max(0.25, self._refresh_cost * 4))

    def _deferred_refresh(self):
        self._refresh_pending = False
        started = time.perf_counter()
        # Only what can look different redraws the preview, which renders the whole scene.
        self._skip_preview = not self._visual_change
        self._visual_change = False
        try:
            self.refresh()
            self._skip_preview = False
            self._refresh_cost = time.perf_counter() - started
        except RuntimeError:
            pass  # the Qt object was already destroyed
        return None

    def _poll_names(self):
        try:
            if self.isVisible():
                items = bpy.context.scene.asset_linter.items
                names = [item.target.name if item.target else "(removed)" for item in items]
                stage = bpy.context.scene.asset_linter.stage  # an undo may have switched steps
                if names != [row.name for row in self.model.all_rows] or stage != self._shown_stage:
                    self.refresh()
        except RuntimeError:
            return None  # the Qt object was destroyed: stop polling
        return 1.0

    def refresh(self, note=""):
        with normals.cached():
            self._refresh(note)

    def _refresh(self, note):
        state = bpy.context.scene.asset_linter
        index = self.scope.findData(state.scope)
        if index >= 0:
            self.scope.setCurrentIndex(index)
        # Mirror the Blender panel's isolate settings without echoing them back.
        self.isolate.blockSignals(True)
        self.hide_done.blockSignals(True)
        self.ghost_alpha.blockSignals(True)
        self.isolate.setChecked(state.isolate)
        self.hide_done.setChecked(state.hide_done)
        self.ghost_alpha.setValue(round(state.ghost_alpha * 100))
        self.isolate.blockSignals(False)
        self.hide_done.blockSignals(False)
        self.ghost_alpha.blockSignals(False)
        self.ghost_alpha.setEnabled(state.isolate)
        self.model.kinds = STAGE_KINDS[state.stage]
        self.model.refresh()
        hide_done.refresh(bpy.context, state)  # what was just fixed may have finished a model
        self._update_steps(state)
        if self._guid_note:
            note = f"{note}    {self._guid_note}" if note else self._guid_note
            self._guid_note = ""
        shown = [row for row in self.model.all_rows if row.kind in self.model.kinds]
        errors = sum(row.status == cv.ERROR for row in shown)
        warnings = sum(row.status == cv.WARNING for row in shown)
        summary = f"{len(shown)} items · {errors} errors · {warnings} warnings"
        if not self.model.all_rows:
            summary = "No items yet. Press Scan."
        summary, note = i18n.tr_any(summary), i18n.tr_any(note)
        self.status.setText(f"{summary}    {note}" if note else summary)
        if self.side.currentWidget() is self.conventions:
            self.conventions.load()  # a preset may have just been loaded
        i18n.translate_widgets(self)  # whatever was (re)built in English: labels, buttons, tooltips
        self._sync_active(state)

    def _sync_active(self, state):
        """Details and preview follow scene.asset_linter.active_index."""
        index = state.active_index if 0 <= state.active_index < len(state.items) else -1
        self.details.show_item(index)
        if index != self._shown_index:
            self._shown_index = index
            names, _material = isolate.focus_of(state, bpy.context.view_layer) if index >= 0 else (set(), None)
            self.preview.frame([obj for obj in bpy.context.view_layer.objects if obj.name in names])
        elif not self._skip_preview:
            self.preview.request()
        item = state.items[index] if index >= 0 else None
        s = bpy.context.scene.asset_linter_conv
        if item is not None and item.kind == 'FRONT' and state.stage == 'FRONT':
            self.preview.set_pick(item.obj, s, self._set_front, 'FRONT')
        elif item is not None and item.kind == 'ORIGIN' and state.stage == 'ORIGIN':
            self.preview.set_pick(item.obj, s, self._set_origin, 'ORIGIN')
        else:
            self.preview.set_pick(None, s, None)

    def _set_origin(self, name, key):
        """A click on a snap point of the box in the preview: the origin goes there, set by hand."""
        obj = bpy.data.objects.get(name)
        if obj is None:
            return
        state = bpy.context.scene.asset_linter
        working = self._working_on()
        with bpy.context.temp_override(**_override()):
            origin.set_point(obj, key)
            operators.rescan_keeping_stage(bpy.context, state)  # the floor plane below may change
            bpy.ops.ed.undo_push(message="Asset Linter: Set Origin")
        _redraw_blender()
        self.refresh(f"Origin of {obj.data.name}: {origin.point_name(key)} (set by hand)")
        self._move_on(working)

    def _set_front(self, name, face):
        """A click on a face of the box in the preview: that face becomes the front."""
        obj = bpy.data.objects.get(name)
        if obj is None:
            return
        s = bpy.context.scene.asset_linter_conv
        working = self._working_on()
        with bpy.context.temp_override(**_override()):
            front.set_front(obj, face, s)
            bpy.ops.ed.undo_push(message="Asset Linter: Set Front")
        _redraw_blender()
        self.refresh(f"Front of {obj.data.name}: {face} now faces {s.front_axis}")
        self._move_on(working)

    def _working_on(self, row=None):
        """(key, place in the list) of the row edited (the active one by default) while it has issues; taken
        before the edit, since a rescan may renumber the rows. None when it already passes: nothing moves on."""
        if row is None:
            state = bpy.context.scene.asset_linter
            row = next((r for r in self.model.all_rows if r.index == state.active_index), None)
        if row is None or row.key is None or row.status == cv.OK:
            return None
        return row.key, next((i for i, r in enumerate(self.model.rows) if r is row), -1)

    def _move_on(self, working):
        """Once the row worked on has no issues left (or is gone, like a material swapped for an alike one),
        select the next row below it that still has some, wrapping around. Otherwise keep it active."""
        if working is None:
            return
        key, place = working
        state = bpy.context.scene.asset_linter
        row = next((r for r in self.model.all_rows if r.key == key), None)
        if row is not None and row.status != cv.OK:
            if row.index != state.active_index:  # a rescan put it elsewhere
                operators.set_active_index(state, row.index)
                self.refresh()
                self._select_active(state)
            return
        rows = self.model.rows
        current = next((i for i, r in enumerate(rows) if r.key == key), None)
        if current is not None:
            order = list(range(current + 1, len(rows))) + list(range(0, current))
        else:  # out of the list: the next one slid into its place
            place = min(max(place, 0), len(rows))
            order = list(range(place, len(rows))) + list(range(0, place))
        following = next((i for i in order if rows[i].shown_status != cv.OK and not rows[i].member), None)
        if following is not None:
            self.table.selectRow(following)

    def _update_steps(self, state):
        """Step buttons show each step's status; the current step decides the bottom buttons."""
        s = bpy.context.scene.asset_linter_conv
        counts = rules.stage_counts(state, s)
        scanned = bool(state.items)
        self._assign_guids(state, counts)
        for key, (button, label) in self.step_buttons.items():
            errors, warnings = counts[key]
            status = cv.ERROR if errors else cv.WARNING if warnings else cv.OK
            button.setIcon(STATUS_ICONS[status] if scanned else QtGui.QIcon())
            # The count only, the words in the tooltip.
            count = errors or warnings
            shown = i18n.tr(label)
            button.setText(f"{shown}  {count}" if scanned and count else shown)
            description = next(d for k, _l, d, *_ in STAGE_ITEMS if k == key)
            button.setToolTip(i18n.tr_any(f"{description}\n{errors} errors · {warnings} warnings" if scanned
                                          else description))
            button.setChecked(key == state.stage)

        keys = [key for key, *_ in STAGE_ITEMS]
        index = keys.index(state.stage)
        errors, _ = counts[state.stage]
        following = STAGE_ITEMS[index + 1] if index + 1 < len(keys) else None
        self.next_step.setVisible(scanned and following is not None and not errors)
        if following is not None:
            self.next_step.setText(i18n.tr_any(f"Next: {following[1]}  →"))
        if not scanned:
            self.step_hint.setText("")
        elif errors:
            self.step_hint.setText(i18n.tr("Fix the errors in this step before moving on"))
        elif following is None:
            self.step_hint.setText(i18n.tr("Ready to export"))
        else:
            self.step_hint.setText("")

        export_step = state.stage == 'EXPORT'
        self.apply_selected_button.setVisible(not export_step)
        self.apply_visible_button.setVisible(not export_step)
        self.export_button.setVisible(export_step)
        stage = steps.stage(state.stage)
        self.keep_button.setVisible(scanned and bool(stage.keep_tip))
        self.keep_button.setToolTip(i18n.tr(stage.keep_tip))
        grouping = state.stage == 'HIERARCHY'
        self.apply_selected_button.setText(i18n.tr("Group Selected" if grouping else "Apply to Selected"))
        self.apply_visible_button.setText(i18n.tr("Group All Visible" if grouping else "Apply All Visible"))
        self.apply_selected_button.setToolTip(stage.apply_tip)
        self.apply_visible_button.setToolTip(stage.apply_tip)
        self._shown_stage = state.stage

    def _assign_guids(self, state, counts):
        """Once no step has errors, every scanned object gets a GUID (ifc_guid)."""
        if self.skip_guids:
            self.skip_guids = False
            return
        with bpy.context.temp_override(**_override()):
            given = guid.auto_assign(state, counts)
            if given:
                bpy.ops.ed.undo_push(message="Asset Linter: Assign GUIDs")
        if given:
            self._guid_note = f"GUIDs given to {given} object(s)"

    def set_stage(self, key):
        state = bpy.context.scene.asset_linter
        if state.stage != key:
            state.stage = key
            _redraw_blender()
        self.table.clearSelection()
        self.refresh()

    def go_next_stage(self):
        keys = [key for key, *_ in STAGE_ITEMS]
        index = keys.index(bpy.context.scene.asset_linter.stage)
        if index + 1 < len(keys):
            self.set_stage(keys[index + 1])

    def set_isolate(self, on):
        with bpy.context.temp_override(**_override()):
            bpy.context.scene.asset_linter.isolate = on
        self.ghost_alpha.setEnabled(on)

    def set_hide_done(self, on):
        with bpy.context.temp_override(**_override()):
            bpy.context.scene.asset_linter.hide_done = on
        _redraw_blender()
        self.preview.request()

    def set_ghost_alpha(self, value):
        bpy.context.scene.asset_linter.ghost_alpha = value / 100

    def scan(self):
        scene = bpy.context.scene
        state = scene.asset_linter
        state.scope = self.scope.currentData()
        with bpy.context.temp_override(**_override()):
            scanner.scan(bpy.context, state)
        operators.open_first_failing_stage(state, scene.asset_linter_conv)
        _redraw_blender()
        self.refresh()

    def _show_conventions(self, on):
        if on:
            self.conventions.load()
        self.side.setCurrentWidget(self.conventions if on else self.details)

    def _on_convention_change(self, identifier):
        with bpy.context.temp_override(**_override()):
            bpy.ops.ed.undo_push(message="Asset Linter: Convention")
        self.refresh(f"Convention changed: {identifier}")

    def export_sheet(self):
        if not bpy.context.scene.asset_linter.items:
            self.refresh("No items yet. Press Scan.")
            return
        self._browse(bpy.ops.asset_linter.export_csv)

    def export_usdz(self):
        # The operator rescans and gates the export.
        self._browse(bpy.ops.asset_linter.export_usdz)

    def _browse(self, operator, note="Choose where to save in the Blender window"):
        """Run an operator with a file browser. It opens in a Blender window of its own, and the sheet stays above
        every Blender window, so it steps aside until the file browser closes."""
        with bpy.context.temp_override(**_override()):
            operator('INVOKE_DEFAULT')
        self.refresh(note)
        self.hide()
        waited = [0.0]

        def come_back():
            try:
                if qt_preview.temporary_window_open():
                    waited[0] = -1.0  # the file browser is up: wait for it to close
                    return 0.3
                if 0 <= waited[0] < 3.0:
                    waited[0] += 0.3  # not open yet
                    return 0.3
                self.show()
                self.raise_()
                self.refresh()
            except RuntimeError:
                pass  # the window was closed meanwhile
            return None

        bpy.app.timers.register(come_back, first_interval=0.3)

    # MARK: navigation

    def _row_at(self, index):
        return self.model.rows[index.row()]

    def _on_click(self, index):
        """A click on the arrow at the start of a lead's name lists or hides its instances."""
        if index.column() != COL_NAME or not 0 <= index.row() < len(self.model.rows):
            return
        position = self.table.viewport().mapFromGlobal(QtGui.QCursor.pos())
        if position.x() - self.table.visualRect(index).left() < 22:
            self.model.toggle(self.model.rows[index.row()])

    def _on_current_row(self, current, previous):
        if not current.isValid():
            return
        row = self._row_at(current)
        if self.auto_focus.isChecked():
            self.focus(row)
        else:
            # Still follow the row in the details and the preview, without touching Blender's views.
            operators.set_active_index(bpy.context.scene.asset_linter, row.index)
            self.refresh()

    def focus(self, row):
        state = bpy.context.scene.asset_linter
        if row.index >= len(state.items):
            return
        operators.set_active_index(state, row.index)
        with bpy.context.temp_override(**_override()):
            message = navigation.focus_item(bpy.context, state.items[row.index], state)
        self.refresh(message)

    # MARK: fixes

    def apply_selected(self):
        self._apply([self._row_at(i) for i in self.table.selectionModel().selectedRows()])

    def apply_visible(self):
        rows = list(self.model.rows)
        answer = QtWidgets.QMessageBox.question(self, "Asset Linter", f"Apply suggestions to {len(rows)} visible rows?")
        if answer == QtWidgets.QMessageBox.Yes:
            self._apply(rows)

    def keep_selected(self):
        """The selected rows were already right: accept them as they are (origins, normals, fronts)."""
        scene = bpy.context.scene
        state, s = scene.asset_linter, scene.asset_linter_conv
        rows = [self._row_at(i) for i in self.table.selectionModel().selectedRows()]
        working = self._working_on(rows[0]) if len(rows) == 1 else None
        with bpy.context.temp_override(**_override()):
            kept = sum(rules.keep_as_is(state.items[row.index], s) for row in rows if row.index < len(state.items))
            if kept:
                if steps.rescans(state.stage):
                    operators.rescan_keeping_stage(bpy.context, state)
                bpy.ops.ed.undo_push(message="Asset Linter: Keep As Is")
        _redraw_blender()
        self.refresh(f"Kept {kept} item(s) as is")
        self._move_on(working)

    def _apply(self, rows):
        scene = bpy.context.scene
        state, s = scene.asset_linter, scene.asset_linter_conv
        grouping = state.stage == 'HIERARCHY'
        working = self._working_on(rows[0]) if len(rows) == 1 else None  # one row: on to the next, like Fix
        with bpy.context.temp_override(**_override()):
            fixed = sum(rules.apply_fix(state.items[row.index], s) for row in rows)
            if fixed:
                if steps.rescans(state.stage):
                    operators.rescan_keeping_stage(bpy.context, state)
                bpy.ops.ed.undo_push(message="Asset Linter: " + ("Group" if grouping else "Apply Suggestions"))
        _redraw_blender()
        self.refresh(f"{steps.stage(state.stage).verb} {fixed} item(s)")
        self._move_on(working)


def _redraw_blender():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()


# MARK: Blender handlers

_handlers = []
_HANDLER_LISTS = ("depsgraph_update_post", "load_post", "undo_post", "redo_post")


def install_handlers(window):
    @bpy.app.handlers.persistent
    def on_blender_change(*args):
        depsgraph = args[1] if len(args) > 1 and isinstance(args[1], bpy.types.Depsgraph) else None
        if depsgraph is not None:
            normals.note_updates(depsgraph)
        else:
            normals.forget()  # undo, redo or another file: any mesh may be different
        # The preview's own draw, not a change worth refreshing for.
        if qt_preview.drawing:
            return
        if depsgraph is not None and qt_preview.is_own_update(depsgraph):
            return
        # Selecting reports objects without any of these: the rows may change, the picture does not.
        visual = depsgraph is None or any(u.is_updated_geometry or u.is_updated_transform or u.is_updated_shading
                                          for u in depsgraph.updates)
        try:
            window.schedule_refresh(visual)
        except RuntimeError:
            pass  # the Qt object was already destroyed

    @bpy.app.handlers.persistent
    def on_undo(*_args):
        # Giving GUIDs again right after an undo would push a new step and wipe the redo history.
        window.skip_guids = True

    for name in _HANDLER_LISTS:
        getattr(bpy.app.handlers, name).append(on_blender_change)
    for name in ("undo_post", "redo_post"):
        getattr(bpy.app.handlers, name).append(on_undo)
    _handlers.extend((on_blender_change, on_undo))


def remove_handlers():
    for handler in _handlers:
        for name in _HANDLER_LISTS:
            handlers = getattr(bpy.app.handlers, name)
            if handler in handlers:
                handlers.remove(handler)
    _handlers.clear()
