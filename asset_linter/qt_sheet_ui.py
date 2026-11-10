"""Qt widgets for the sheet window. Imported only after blender_qt.init()."""

import bpy
from PySide6 import QtCore, QtGui, QtWidgets

from . import conventions as cv
from . import navigation, operators, rules, scanner
from .properties import SCOPE_ITEMS

COLUMNS = ("Type", "Name", "Status", "Issue", "Suggestion", "Info")
COL_NAME, COL_STATUS, COL_SUGGESTION = 1, 2, 4
KIND_LABELS = {'OBJECT': "Object", 'MATERIAL': "Material", 'TEXTURE': "Texture", 'FLATTEN': "Flatten"}
KIND_FILTERS = (("All", 'ALL'), ("Objects", 'OBJECT'), ("Materials", 'MATERIAL'), ("Textures", 'TEXTURE'),
                ("Flatten (export)", 'FLATTEN'))
STATUS_LABELS = {cv.OK: "OK", cv.WARNING: "Warning", cv.ERROR: "Error"}
STATUS_RANK = {cv.ERROR: 0, cv.WARNING: 1, cv.OK: 2}
STATUS_COLORS = {
    cv.ERROR: QtGui.QColor(235, 90, 90),
    cv.WARNING: QtGui.QColor(235, 175, 60),
    cv.OK: QtGui.QColor(120, 195, 120),
}


# Applied on top of QDarkStyleSheet. blender-qt keeps forcing 96 DPI fonts into the application,
# which reads too large on macOS, so the window sets its own sizes.
_SHEET_QSS = """
QWidget { font-size: 8pt; }
QTableView { font-size: 8pt; }
QHeaderView::section { padding: 3px 8px; font-size: 8pt; font-weight: bold; }
QTableView::item { padding: 0 6px; }
QPushButton { padding: 4px 12px; }
QLabel#statusLine { color: #9DA9B5; padding: 2px; }
"""


def _stylesheet():
    """QDarkStyleSheet when it is installed, plus the sheet's own sizing."""
    try:
        import qdarkstyle
    except ImportError:
        return _SHEET_QSS
    return qdarkstyle.load_stylesheet(qt_api="pyside6") + _SHEET_QSS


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

    __slots__ = ("index", "kind", "name", "status", "issues", "suggestion", "info")

    def __init__(self, index, item, s):
        target = item.target
        evaluation = rules.evaluate(item, s)
        self.index = index
        self.kind = item.kind
        self.name = target.name if target else "(removed)"
        self.status = evaluation.status
        self.issues = [message for _, message in evaluation.issues]
        self.suggestion = evaluation.suggestion
        self.info = rules.info_text(item) if target else ""


class SheetModel(QtCore.QAbstractTableModel):
    """All rows from the scene, filtered and sorted here rather than in a QSortFilterProxyModel,
    which crashed inside Blender with PySide6 6.12."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.all_rows = []
        self.rows = []
        self.kind = 'ALL'
        self.issues_only = False
        self.text = ""
        self.sort_column = -1
        self.sort_order = QtCore.Qt.AscendingOrder

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=QtCore.Qt.DisplayRole):
        if orientation == QtCore.Qt.Horizontal and role == QtCore.Qt.DisplayRole:
            return COLUMNS[section]
        return None

    def flags(self, index):
        flags = super().flags(index)
        if index.column() == COL_NAME:
            flags |= QtCore.Qt.ItemIsEditable
        return flags

    def _text(self, row, column):
        if column == 3:
            extra = len(row.issues) - 1
            return (row.issues[0] + (f" (+{extra})" if extra > 0 else "")) if row.issues else ""
        return (KIND_LABELS[row.kind], row.name, STATUS_LABELS[row.status], None, row.suggestion, row.info)[column]

    def data(self, index, role=QtCore.Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        column = index.column()
        if role in (QtCore.Qt.DisplayRole, QtCore.Qt.EditRole):
            return self._text(row, column)
        if role == QtCore.Qt.DecorationRole and column == COL_STATUS:
            return STATUS_ICONS[row.status]
        if role == QtCore.Qt.ForegroundRole:
            if column == COL_STATUS:
                return STATUS_COLORS[row.status]
            if column == COL_SUGGESTION:
                return QtGui.QColor(150, 150, 150)
        if role == QtCore.Qt.ToolTipRole and column == 3 and row.issues:
            return "\n".join(row.issues)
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
        with bpy.context.temp_override(**_override()):
            target.name = value
            bpy.ops.ed.undo_push(message="Asset Linter: Rename")
        self.refresh()
        return True

    # MARK: filtering and sorting

    def set_filter(self, kind=None, issues_only=None, text=None):
        if kind is not None:
            self.kind = kind
        if issues_only is not None:
            self.issues_only = issues_only
        if text is not None:
            self.text = text.lower()
        self._publish()

    def sort(self, column, order=QtCore.Qt.AscendingOrder):
        self.sort_column = column
        self.sort_order = order
        self._publish()

    def _accepts(self, row):
        if self.kind != 'ALL' and row.kind != self.kind:
            return False
        if self.issues_only and row.status == cv.OK:
            return False
        return not self.text or self.text in row.name.lower()

    def _sort_key(self, row):
        if self.sort_column == COL_STATUS:
            return STATUS_RANK[row.status]
        return self._text(row, self.sort_column).lower()

    def _publish(self):
        rows = [row for row in self.all_rows if self._accepts(row)]
        if self.sort_column >= 0:
            rows.sort(key=self._sort_key, reverse=self.sort_order == QtCore.Qt.DescendingOrder)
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
        self._publish()


class SheetWindow(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AssetLinterSheet")
        self.setWindowTitle("Asset Linter")
        self.resize(1100, 640)

        self.model = SheetModel(self)

        self.scope = QtWidgets.QComboBox()
        for key, label, _ in SCOPE_ITEMS:
            self.scope.addItem(label, key)
        scan = QtWidgets.QPushButton("Scan")
        scan.clicked.connect(self.scan)

        self.kind = QtWidgets.QComboBox()
        for label, key in KIND_FILTERS:
            self.kind.addItem(label, key)
        self.kind.currentIndexChanged.connect(lambda: self.model.set_filter(kind=self.kind.currentData()))
        self.issues_only = QtWidgets.QCheckBox("Issues only")
        self.issues_only.toggled.connect(lambda on: self.model.set_filter(issues_only=on))
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Filter by name")
        self.search.textChanged.connect(lambda text: self.model.set_filter(text=text))

        self.auto_focus = QtWidgets.QCheckBox("Focus on select")
        self.auto_focus.setChecked(True)
        apply_selected = QtWidgets.QPushButton("Apply to Selected")
        apply_selected.clicked.connect(self.apply_selected)
        apply_visible = QtWidgets.QPushButton("Apply All Visible")
        apply_visible.clicked.connect(self.apply_visible)

        toolbar = QtWidgets.QHBoxLayout()
        for widget in (self.scope, scan):
            toolbar.addWidget(widget)
        toolbar.addSpacing(16)
        for widget in (self.kind, self.issues_only, self.search):
            toolbar.addWidget(widget)
        toolbar.addStretch(1)
        for widget in (self.auto_focus, apply_selected, apply_visible):
            toolbar.addWidget(widget)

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
        for column, width in enumerate((80, 220, 90, 260, 200)):
            self.table.setColumnWidth(column, width)
        self.table.selectionModel().currentRowChanged.connect(self._on_current_row)

        self.status = QtWidgets.QLabel()
        self.status.setObjectName("statusLine")

        toolbar.setSpacing(6)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(8)
        layout.addLayout(toolbar)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.status)

        self.setStyleSheet(_stylesheet())

        # blender-qt only flushes posted events and never runs processEvents(), so QTimers never fire.
        # Deferred work goes through Blender timers instead.
        self._refresh_pending = False
        # Renames from the Outliner or scripts don't reliably fire Blender handlers, so compare names once a second.
        bpy.app.timers.register(self._poll_names, first_interval=1.0, persistent=True)

    # MARK: data

    def schedule_refresh(self):
        """Debounced: many Blender updates in a row cause one refresh."""
        if not self._refresh_pending:
            self._refresh_pending = True
            bpy.app.timers.register(self._deferred_refresh, first_interval=0.25)

    def _deferred_refresh(self):
        self._refresh_pending = False
        try:
            self.refresh()
        except RuntimeError:
            pass  # the Qt object was already destroyed
        return None

    def _poll_names(self):
        try:
            if self.isVisible():
                items = bpy.context.scene.asset_linter.items
                names = [item.target.name if item.target else "(removed)" for item in items]
                if names != [row.name for row in self.model.all_rows]:
                    self.refresh()
        except RuntimeError:
            return None  # the Qt object was destroyed: stop polling
        return 1.0

    def refresh(self, note=""):
        state = bpy.context.scene.asset_linter
        index = self.scope.findData(state.scope)
        if index >= 0:
            self.scope.setCurrentIndex(index)
        self.model.refresh()
        counts = {status: 0 for status in STATUS_LABELS}
        for row in self.model.all_rows:
            counts[row.status] += 1
        summary = (f"{len(self.model.all_rows)} items · {counts[cv.ERROR]} errors · "
                   f"{counts[cv.WARNING]} warnings")
        if not self.model.all_rows:
            summary = "No items yet. Press Scan."
        self.status.setText(f"{summary}    {note}" if note else summary)

    def scan(self):
        state = bpy.context.scene.asset_linter
        state.scope = self.scope.currentData()
        with bpy.context.temp_override(**_override()):
            scanner.scan(bpy.context, state)
        self.refresh()

    # MARK: navigation

    def _row_at(self, index):
        return self.model.rows[index.row()]

    def _on_current_row(self, current, previous):
        if current.isValid() and self.auto_focus.isChecked():
            self.focus(self._row_at(current))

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

    def _apply(self, rows):
        scene = bpy.context.scene
        state, s = scene.asset_linter, scene.asset_linter_conv
        renamed = 0
        with bpy.context.temp_override(**_override()):
            for row in rows:
                item = state.items[row.index]
                evaluation = rules.evaluate(item, s)
                if evaluation.suggestion:
                    item.target.name = evaluation.suggestion
                    renamed += 1
            if renamed:
                bpy.ops.ed.undo_push(message="Asset Linter: Apply Suggestions")
        self.refresh(f"Renamed {renamed} item(s)")


# MARK: Blender handlers

_handlers = []
_HANDLER_LISTS = ("depsgraph_update_post", "load_post", "undo_post", "redo_post")


def install_handlers(window):
    @bpy.app.handlers.persistent
    def on_blender_change(*_args):
        try:
            window.schedule_refresh()
        except RuntimeError:
            pass  # the Qt object was already destroyed

    for name in _HANDLER_LISTS:
        getattr(bpy.app.handlers, name).append(on_blender_change)
    _handlers.append(on_blender_change)


def remove_handlers():
    for handler in _handlers:
        for name in _HANDLER_LISTS:
            handlers = getattr(bpy.app.handlers, name)
            if handler in handlers:
                handlers.remove(handler)
    _handlers.clear()
