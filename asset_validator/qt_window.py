"""The Asset Validator window (QtPy): products on the left, the selected product's checks on the right.

blender-qt never runs processEvents(), so QTimers never fire: the batch runs on a Blender timer, a slice at a time.
QSortFilterProxyModel crashed inside Blender for Asset Linter, so the model sorts and filters itself.
"""

import os
import time

import bpy
from qtpy import QtCore, QtGui, QtWidgets

from . import highlight, report, validate
from . import preset as presets

STATUS_COLOURS = {
    "fail": QtGui.QColor(235, 90, 90),
    "warn": QtGui.QColor(235, 175, 60),
    "ok": QtGui.QColor(120, 195, 120),
    "info": QtGui.QColor(157, 169, 181),
    "score": QtGui.QColor(120, 170, 235),
    "pending": QtGui.QColor(120, 120, 120),
}
STATUS_TEXT = report.STATUS_LABELS

_QSS = """
QWidget { font-size: 8pt; }
QHeaderView::section { padding: 3px 8px; font-weight: bold; }
QTableView::item { padding: 0 6px; }
QPushButton { padding: 4px 12px; }
QPushButton#run { font-weight: bold; }
QLabel#statusLine, QLabel#note { color: #9DA9B5; padding: 2px; }
QLabel#title { font-size: 10pt; font-weight: bold; }
"""

SLICE = 0.12  # seconds of measuring per Blender timer tick


def _stylesheet():
    try:
        import qdarkstyle
    except ImportError:
        return _QSS
    return qdarkstyle.load_stylesheet(qt_api="pyside6") + _QSS


def _main_window():
    wm = bpy.context.window_manager
    windows = list(wm.windows)
    for w in windows:
        if any(a.type == 'VIEW_3D' for a in w.screen.areas):
            return w
    return windows[0] if windows else None


def _override():
    """Context for bpy calls from Qt slots and timers, which run outside any Blender window."""
    window = _main_window()
    if window is None:
        return {}
    area = max((a for a in window.screen.areas if a.type == 'VIEW_3D'), key=lambda a: a.width * a.height,
               default=None)
    if area is None:
        return {"window": window, "screen": window.screen}
    region = next((r for r in area.regions if r.type == 'WINDOW'), None)
    return {"window": window, "screen": window.screen, "area": area, "region": region}


def _temporary_window_open():
    return any(w.screen is not None and w.screen.is_temporary for w in bpy.context.window_manager.windows)


# MARK: products table

class Entry:
    """One product folder: waiting, running or done."""

    def __init__(self, folder):
        self.folder = folder
        self.result = validate.AssetResult(folder)
        self.state = "대기"


class AssetModel(QtCore.QAbstractTableModel):
    COLUMNS = ("카테고리", "상품ID", "이름", "판정", "점수", "불합격", "경고", "삼각형", "초")

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.entries = []
        self.rows = []
        self.only_failed = False
        self.sort_column = None
        self.sort_order = QtCore.Qt.AscendingOrder

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.COLUMNS)

    def headerData(self, section, orientation, role=QtCore.Qt.DisplayRole):
        if orientation == QtCore.Qt.Horizontal and role == QtCore.Qt.DisplayRole:
            return self.COLUMNS[section]
        return None

    def _verdict(self, e):
        if e.state != "완료":
            return e.state
        return report.verdict_text(e.result, self.window.preset)

    def _status(self, e):
        r = e.result
        if e.state != "완료":
            return "pending"
        if r.error or not r.passed:
            return "fail"
        return "warn" if r.warns else "ok"

    def _value(self, e, column):
        r = e.result
        done = e.state == "완료"
        return (r.category, r.product_id, r.name, self._verdict(e),
                r.score if done and r.score is not None else None,
                len(r.fails) if done else None, len(r.warns) if done else None,
                r.triangles if done else None, round(r.seconds, 1) if done else None)[column]

    def data(self, index, role=QtCore.Qt.DisplayRole):
        if not index.isValid():
            return None
        e = self.rows[index.row()]
        c = index.column()
        if role == QtCore.Qt.DisplayRole:
            v = self._value(e, c)
            if v is None:
                return ""
            if c == 4:
                return f"{v:.1f}"
            if c == 7:
                return f"{v:,}"
            return str(v)
        if role == QtCore.Qt.ForegroundRole and c == 3:
            return STATUS_COLOURS[self._status(e)]
        if role == QtCore.Qt.ToolTipRole:
            r = e.result
            if r.error:
                return r.error
            if c in (5, 6) and e.state == "완료":
                items = r.fails if c == 5 else r.warns
                return "\n".join(f"{x.label}: {x.value}" for x in items) or None
            return r.folder
        if role == QtCore.Qt.TextAlignmentRole and c in (4, 5, 6, 7, 8):
            return int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        return None

    def sort(self, column, order=QtCore.Qt.AscendingOrder):
        self.sort_column, self.sort_order = column, order
        self.publish()

    def publish(self):
        self.beginResetModel()
        rows = [e for e in self.entries
                if not self.only_failed or (e.state == "완료" and self._status(e) == "fail")]
        if self.sort_column is not None:
            def key(e):
                v = self._value(e, self.sort_column)
                return (v is None, v if v is not None else 0) if not isinstance(v, str) else (False, v)
            rows.sort(key=key, reverse=self.sort_order == QtCore.Qt.DescendingOrder)
        self.rows = rows
        self.endResetModel()

    def changed(self, entry):
        if entry in self.rows:
            r = self.rows.index(entry)
            self.dataChanged.emit(self.index(r, 0), self.index(r, len(self.COLUMNS) - 1))


# MARK: window

class ValidatorWindow(QtWidgets.QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AssetValidator")
        self.setWindowTitle("Asset Validator")
        self.preset = presets.load()
        self.model = AssetModel(self)
        self._job = None
        self._current = None  # Entry shown on the right
        self._root = None  # folder the products were found in

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(6)
        layout.addLayout(self._build_top())

        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_assets())
        splitter.addWidget(self._build_checks())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([560, 760])
        layout.addWidget(splitter, 1)

        bottom = QtWidgets.QHBoxLayout()
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(10)
        self.status = QtWidgets.QLabel("상품 폴더를 고르고 검사 시작을 누르세요")
        self.status.setObjectName("statusLine")
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self.progress)
        layout.addLayout(bottom)

        self.setStyleSheet(_stylesheet())
        screen = QtGui.QGuiApplication.screenAt(QtGui.QCursor.pos()) or QtGui.QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            self.resize(min(1380, int(available.width() * 0.95)), min(760, int(available.height() * 0.9)))
            self.move(available.center() - self.rect().center())
        else:
            self.resize(1380, 760)
        self._update_preset_label()
        self._update_buttons()

    # MARK: layout

    def _build_top(self):
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("폴더"))
        self.folder = QtWidgets.QLineEdit()
        self.folder.setPlaceholderText("상품 폴더들이 들어 있는 폴더 (하위 폴더의 model.glb를 모두 찾음)")
        self.folder.returnPressed.connect(self.find_products)
        row.addWidget(self.folder, 1)
        browse = QtWidgets.QPushButton("찾아보기…")
        browse.clicked.connect(lambda: self._browse(bpy.ops.asset_validator.choose_folder,
                                                    "Blender 창에서 폴더를 고르세요"))
        row.addWidget(browse)
        row.addSpacing(12)
        row.addWidget(QtWidgets.QLabel("프리셋"))
        self.preset_label = QtWidgets.QLabel()
        self.preset_label.setMinimumWidth(120)
        row.addWidget(self.preset_label)
        load = QtWidgets.QPushButton("불러오기…")
        load.clicked.connect(lambda: self._browse(bpy.ops.asset_validator.load_preset, "Blender 창에서 JSON을 고르세요"))
        row.addWidget(load)
        save = QtWidgets.QPushButton("저장…")
        save.setToolTip("지금 프리셋을 JSON으로 저장합니다. 고쳐서 다시 불러오면 기준값이 바뀝니다.")
        save.clicked.connect(lambda: self._browse(bpy.ops.asset_validator.save_preset))
        row.addWidget(save)
        reset = QtWidgets.QPushButton("기본값")
        reset.clicked.connect(lambda: self.set_preset(None))
        row.addWidget(reset)
        row.addSpacing(12)
        self.run_button = QtWidgets.QPushButton("검사 시작")
        self.run_button.setObjectName("run")
        self.run_button.clicked.connect(self.toggle_run)
        row.addWidget(self.run_button)
        return row

    def _build_assets(self):
        box = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        self.table = QtWidgets.QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        for c, w in ((0, 70), (1, 64), (3, 110), (4, 48), (5, 48), (6, 40), (7, 64), (8, 40)):
            self.table.setColumnWidth(c, w)
        self.table.selectionModel().currentRowChanged.connect(self._on_current)
        v.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        self.only_failed = QtWidgets.QCheckBox("불합격만")
        self.only_failed.toggled.connect(self._set_only_failed)
        row.addWidget(self.only_failed)
        row.addStretch(1)
        self.summary = QtWidgets.QLabel()
        self.summary.setObjectName("note")
        row.addWidget(self.summary)
        self.export_button = QtWidgets.QPushButton("CSV 저장…")
        self.export_button.clicked.connect(lambda: self._browse(bpy.ops.asset_validator.export_csv))
        row.addWidget(self.export_button)
        v.addLayout(row)
        return box

    def _build_checks(self):
        box = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        self.title = QtWidgets.QLabel("상품을 고르세요")
        self.title.setObjectName("title")
        v.addWidget(self.title)
        self.note = QtWidgets.QLabel("")
        self.note.setObjectName("note")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        self.checks = QtWidgets.QTreeWidget()
        self.checks.setColumnCount(5)
        self.checks.setHeaderLabels(["항목", "측정값", "기준", "결과", "점수"])
        self.checks.setRootIsDecorated(True)
        self.checks.setUniformRowHeights(True)
        self.checks.setAlternatingRowColors(True)
        header = self.checks.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        self.checks.setColumnWidth(0, 160)
        self.checks.setColumnWidth(2, 170)
        self.checks.setColumnWidth(3, 60)
        self.checks.setColumnWidth(4, 70)
        self.checks.currentItemChanged.connect(lambda *_: self._update_buttons())
        self.checks.itemDoubleClicked.connect(lambda *_: self.show_faces())
        v.addWidget(self.checks, 1)

        row = QtWidgets.QHBoxLayout()
        self.load_button = QtWidgets.QPushButton("모델 불러오기")
        self.load_button.setToolTip("고른 상품의 model.glb를 'Asset Validator' 컬렉션에 불러와 화면에 맞춥니다")
        self.load_button.clicked.connect(self.load_model)
        self.material_button = QtWidgets.QPushButton("머티리얼별 색")
        self.material_button.setToolTip("머티리얼마다 다른 색으로 칠합니다. atlas.001이 엉뚱한 부품에 들어갔는지 볼 때")
        self.material_button.clicked.connect(self.show_materials)
        self.faces_button = QtWidgets.QPushButton("문제 위치 표시")
        self.faces_button.setToolTip("고른 항목이 찾은 면을 빨갛게 칠합니다 (항목을 더블클릭해도 됨)")
        self.faces_button.clicked.connect(self.show_faces)
        self.texture_button = QtWidgets.QPushButton("텍스처 보기")
        self.texture_button.clicked.connect(self.show_textures)
        self.unload_button = QtWidgets.QPushButton("내리기")
        self.unload_button.setToolTip("불러온 모델을 장면에서 지웁니다")
        self.unload_button.clicked.connect(self.unload_model)
        for b in (self.load_button, self.material_button, self.faces_button, self.texture_button):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.unload_button)
        v.addLayout(row)
        self.legend = QtWidgets.QLabel("")
        self.legend.setObjectName("note")
        self.legend.setTextFormat(QtCore.Qt.RichText)
        v.addWidget(self.legend)
        return box

    # MARK: preset and folder

    def set_folder(self, path):
        self.folder.setText(path)
        self.find_products()

    def set_preset(self, path):
        try:
            self.preset = presets.load(path)
        except (OSError, ValueError) as exc:
            self.status.setText(f"프리셋을 읽지 못했습니다: {exc}")
            return
        self._update_preset_label()
        self.status.setText("프리셋을 바꿨습니다. 다시 검사해야 점수에 반영됩니다." if self.model.entries else "프리셋을 바꿨습니다")
        self.model.publish()

    def _update_preset_label(self):
        path = self.preset.get("path")
        self.preset_label.setText(os.path.basename(path) if path else "기본값")
        pass_score = self.preset.get("pass_score")
        self.preset_label.setToolTip(f"{path or '기본값'}\n합격 점수: {pass_score if pass_score is not None else '미정'}")

    def find_products(self):
        if self._job is not None:
            return
        root = self.folder.text().strip().strip('"')
        if not os.path.isdir(root):
            self.status.setText("폴더가 없습니다")
            return
        folders = validate.discover(root)
        self._root = root
        self.model.entries = [Entry(f) for f in folders]
        self.model.publish()
        self._show(None)
        self.status.setText(f"상품 {len(folders)}개를 찾았습니다" if folders else "model.glb가 있는 폴더가 없습니다")
        self._update_buttons()

    # MARK: running

    def toggle_run(self):
        if self._job is not None:
            self.stop()
            self.status.setText("중지했습니다")
            return
        if self.folder.text().strip().strip('"') != self._root:
            self.find_products()
        if not self.model.entries:
            return
        for e in self.model.entries:
            e.state = "대기"
            e.result = validate.AssetResult(e.folder)
        self.model.publish()
        highlight.clear()
        self._job = {"queue": list(self.model.entries), "gen": None, "entry": None, "started": time.time(),
                     "done": 0}
        self.run_button.setText("중지")
        self._update_buttons()
        bpy.app.timers.register(self._tick, first_interval=0.05)

    def stop(self):
        job = self._job
        self._job = None
        if job and job["gen"] is not None:
            job["gen"].close()  # runs the finally that removes the imported model
            job["entry"].state = "중지"
            self.model.changed(job["entry"])
        try:
            self.run_button.setText("검사 시작")
            self._update_buttons()
        except RuntimeError:
            pass

    def _tick(self):
        job = self._job
        if job is None:
            return None
        try:
            deadline = time.time() + SLICE
            while time.time() < deadline:
                if job["gen"] is None:
                    if not job["queue"]:
                        self._finish()
                        return None
                    entry = job["queue"].pop(0)
                    job["entry"] = entry
                    entry.state = "검사 중"
                    self.model.changed(entry)
                    job["gen"] = validate.run(entry.folder, self.preset, _override())
                try:
                    stage, progress = next(job["gen"])
                except StopIteration as stop:
                    entry = job["entry"]
                    entry.result = stop.value
                    entry.state = "완료"
                    job["gen"] = None
                    job["done"] += 1
                    self.model.changed(entry)
                    if entry is self._current:
                        self._show(entry)
                    continue
                total = len(self.model.entries)
                self.progress.setValue(int((job["done"] + progress) / max(total, 1) * 1000))
                self.status.setText(f"[{job['done'] + 1}/{total}] {job['entry'].result.product_id} "
                                    f"{job['entry'].result.name} · {stage}")
        except RuntimeError:
            self._job = None  # the window was closed
            return None
        return 0.01

    def _finish(self):
        job = self._job
        self._job = None
        self.run_button.setText("검사 시작")
        self.progress.setValue(1000)
        secs = time.time() - job["started"]
        self.model.publish()
        self._update_summary()
        self.status.setText(f"{job['done']}개 검사 완료 · {secs:.0f}초. CSV 저장으로 리포트를 남기세요.")
        self._update_buttons()
        if self._current is not None:
            self._show(self._current)

    def _update_summary(self):
        done = [e for e in self.model.entries if e.state == "완료"]
        if not done:
            self.summary.setText("")
            return
        failed = sum(1 for e in done if e.result.error or not e.result.passed)
        scores = [e.result.score for e in done if e.result.score is not None]
        avg = f" · 평균 {sum(scores) / len(scores):.1f}점" if scores else ""
        self.summary.setText(f"합격 {len(done) - failed} · 불합격 {failed}{avg}")

    def results(self):
        return [e.result for e in self.model.entries if e.state == "완료"]

    def export(self, path):
        results = self.results()
        if not results:
            self.status.setText("저장할 결과가 없습니다")
            return
        try:
            summary, details = report.write(results, self.preset, path)
        except OSError as exc:
            self.status.setText(f"저장하지 못했습니다: {exc}")
            return
        self.status.setText(f"저장했습니다: {summary} · {os.path.basename(details)}")

    # MARK: right side

    def _set_only_failed(self, on):
        self.model.only_failed = on
        self.model.publish()

    def _on_current(self, current, _previous):
        if not current.isValid() or current.row() >= len(self.model.rows):
            self._show(None)
            return
        self._show(self.model.rows[current.row()])

    def _show(self, entry):
        self._current = entry
        self.checks.clear()
        self.legend.setText("")
        if entry is None:
            self.title.setText("상품을 고르세요")
            self.note.setText("")
            self._update_buttons()
            return
        r = entry.result
        verdict = report.verdict_text(r, self.preset) if entry.state == "완료" else entry.state
        score = f" · {r.score:.1f}점" if entry.state == "완료" and r.score is not None else ""
        self.title.setText(f"{r.product_id} {r.name} — {verdict}{score}")
        lines = [f"{r.category} · {r.folder}"]
        if r.error:
            lines.append(f"오류: {r.error}")
        elif entry.state == "완료":
            lines.append(r.note)
            if r.fails:
                lines.append("불합격: " + ", ".join(c.label for c in r.fails))
        self.note.setText("\n".join(lines))
        groups = {}
        for c in r.checks:
            parent = groups.get(c.group)
            if parent is None:
                parent = QtWidgets.QTreeWidgetItem([validate.GROUPS.get(c.group, c.group)])
                font = parent.font(0)
                font.setBold(True)
                parent.setFont(0, font)
                parent.setFirstColumnSpanned(True)
                self.checks.addTopLevelItem(parent)
                parent.setExpanded(True)
                groups[c.group] = parent
            points = "" if c.max_points is None else (
                f"{c.points:.1f} / {c.max_points:g}" if c.points is not None else f"- / {c.max_points:g}")
            item = QtWidgets.QTreeWidgetItem([c.label, c.value, c.limit, STATUS_TEXT.get(c.status, c.status), points])
            item.setData(0, QtCore.Qt.UserRole, c.key)
            item.setForeground(3, STATUS_COLOURS[c.status])
            tip = f"{c.label}\n{c.value}\n기준: {c.limit}" + (f"\n{c.note}" if c.note else "")
            if c.faces is not None:
                tip += f"\n\n면 {len(c.faces):,}개 · 더블클릭하면 위치를 표시합니다"
            for col in range(5):
                item.setToolTip(col, tip)
            parent.addChild(item)
        self._update_buttons()

    def _selected_check(self):
        item = self.checks.currentItem()
        if item is None or self._current is None:
            return None
        key = item.data(0, QtCore.Qt.UserRole)
        return self._current.result.check(key) if key else None

    def _update_buttons(self):
        try:
            running = self._job is not None
            entry = self._current
            loadable = entry is not None and not running
            shown = loadable and highlight.shown_folder() == entry.folder
            check = self._selected_check()
            self.load_button.setEnabled(loadable)
            self.material_button.setEnabled(loadable)
            self.texture_button.setEnabled(shown)
            self.faces_button.setEnabled(loadable and check is not None and check.faces is not None)
            self.unload_button.setEnabled(highlight.shown_folder() is not None and not running)
            self.export_button.setEnabled(not running and any(e.state == "완료" for e in self.model.entries))
            self.folder.setEnabled(not running)
        except RuntimeError:
            pass

    # MARK: 3D View

    def _load(self):
        entry = self._current
        if entry is None or self._job is not None:
            return False
        try:
            highlight.show(entry.folder, _override())
        except Exception as exc:  # a broken GLB should not take the window down
            self.status.setText(f"불러오지 못했습니다: {exc}")
            return False
        return True

    def load_model(self):
        if self._load():
            self.status.setText(f"{self._current.result.product_id} 모델을 불러왔습니다")
            highlight.textures(_override())
        self._update_buttons()

    def unload_model(self):
        highlight.clear()
        self.legend.setText("")
        self.status.setText("불러온 모델을 지웠습니다")
        self._update_buttons()

    def show_materials(self):
        if not self._load():
            return
        legend = highlight.by_material(_override())
        swatches = []
        for name, colour, count in legend:
            hexc = "#%02x%02x%02x" % tuple(int(c * 255) for c in colour)
            swatches.append(f"<span style='color:{hexc}'>■</span> {name} ({count:,}면)")
        self.legend.setText(" &nbsp; ".join(swatches))
        self.status.setText("머티리얼별로 칠했습니다 (Solid · Attribute)")
        self._update_buttons()

    def show_faces(self):
        check = self._selected_check()
        if check is None or check.faces is None or not self._load():
            return
        n = highlight.faces(check.faces, _override())
        self.legend.setText(f"<span style='color:#f22'>■</span> {check.label}: 면 {n:,}개")
        self.status.setText(f"{check.label} 위치를 빨갛게 칠했습니다")
        self._update_buttons()

    def show_textures(self):
        highlight.textures(_override())
        self.legend.setText("")
        self.status.setText("텍스처로 보기")

    # MARK: Blender file browser

    def _browse(self, operator, note="Blender 창에서 저장할 곳을 고르세요"):
        """Run an operator with a file browser. It opens in a Blender window of its own, and this window stays
        above every Blender window, so it steps aside until the file browser closes."""
        if self._job is not None:
            return
        with bpy.context.temp_override(**_override()):
            operator('INVOKE_DEFAULT')
        self.status.setText(note)
        self.hide()
        waited = [0.0]

        def come_back():
            try:
                if _temporary_window_open():
                    waited[0] = -1.0  # the file browser is up: wait for it to close
                    return 0.3
                if 0 <= waited[0] < 3.0:
                    waited[0] += 0.3  # not open yet
                    return 0.3
                self.show()
                self.raise_()
            except RuntimeError:
                pass  # the window was closed meanwhile
            return None

        bpy.app.timers.register(come_back, first_interval=0.3)
