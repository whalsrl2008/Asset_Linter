"""Run with:  Blender -b --factory-startup --python tests/run_validator_tests.py"""

import os
import sys
import tempfile
import traceback

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from asset_validator import geometry, report, validate  # noqa: E402
from asset_validator import preset as presets  # noqa: E402


def _run(folder, preset):
    gen = validate.run(folder, preset)
    try:
        while True:
            next(gen)
    except StopIteration as stop:
        return stop.value


def _export(tmp, name, build):
    """Build a scene with `build`, export it as <tmp>/<name>/model.glb, return the folder."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build()
    folder = os.path.join(tmp, "카테고리", name)
    os.makedirs(folder, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=os.path.join(folder, "model.glb"), export_format='GLB')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return folder


def test_components():
    lab = geometry.components(6, np.array([0, 1, 3]), np.array([1, 2, 4]))
    assert lab[0] == lab[1] == lab[2] and lab[3] == lab[4] and len(set(lab)) == 3


def test_scoring_helpers():
    assert presets.lin(70, 70, 30) == 1.0 and presets.lin(30, 70, 30) == 0.0 and presets.lin(50, 70, 30) == 0.5
    assert presets.lin(1, 1, 10) == 1.0 and presets.lin(10, 1, 10) == 0.0
    p = presets.load()
    assert presets.density_target(p, 0.5) == 12 and presets.density_target(p, 1.2) == 8
    assert presets.density_target(p, 2.5) == 5


def test_cube_and_plane():
    tmp = tempfile.mkdtemp()

    def cube():
        bpy.ops.mesh.primitive_cube_add(size=0.5, location=(0, 0, 0.25))

    def plane():
        bpy.ops.mesh.primitive_plane_add(size=1.0)

    preset = presets.load()
    preset["visibility_directions"] = 32
    r = _run(_export(tmp, "1_cube", cube), preset)
    assert not r.error, r.error
    assert r.product_id == "1" and r.category == "카테고리"
    assert r.triangles == 12
    assert "경계 에지 0" in r.check("holes").value
    assert r.check("hidden").value.startswith("0개")
    assert r.check("nonmanifold").status == "ok"
    assert r.check("uv_overlap").status == "ok", r.check("uv_overlap").value
    assert r.check("fidelity").status == "pending"
    assert r.score is not None and 0 <= r.score <= 100

    r = _run(_export(tmp, "2_plane", plane), preset)
    assert "경계 에지 4" in r.check("holes").value and "구멍 1개" in r.check("holes").value
    assert r.check("holes").faces is not None and len(r.check("holes").faces) == 2

    # the import is removed again
    assert not [o for o in bpy.data.objects if o.type == 'MESH']

    path, details = report.write([r], preset, os.path.join(tmp, "out.csv"))
    with open(details, encoding="utf-8-sig") as f:
        assert "열린 구멍" in f.read()


def test_preset_override():
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "p.json")
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"max_texture_size": 4096, "checks": {"slivers": "OFF"}, "score": {"uv_usage": {"full": 80}}}')
    p = presets.load(path)
    assert p["max_texture_size"] == 4096 and p["checks"]["slivers"] == "OFF"
    assert p["score"]["uv_usage"]["full"] == 80 and p["score"]["uv_usage"]["zero"] == 30


def test_window_builds():
    """The Qt window builds and shows a result (offscreen, without blender-qt)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_API", "pyside6")
    try:
        from qtpy import QtWidgets
    except ImportError:
        print("SKIP test_window_builds: qtpy is not installed in this Blender")
        return
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from asset_validator import qt_window

    tmp = tempfile.mkdtemp()
    folder = _export(tmp, "3_cube", lambda: bpy.ops.mesh.primitive_cube_add(size=0.5, location=(0, 0, 0.25)))
    w = qt_window.ValidatorWindow()
    w.set_folder(tmp)
    assert len(w.model.entries) == 1
    e = w.model.entries[0]
    preset = presets.load()
    preset["visibility_directions"] = 16
    e.result = _run(folder, preset)
    e.state = "완료"
    w.model.publish()
    w._show(e)
    assert w.checks.topLevelItemCount() == 5
    assert w.model.data(w.model.index(0, 3)) in ("합격(점수 기준 미정)", "불합격")
    w.close()
    app.processEvents()


def main():
    failed = 0
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception:
            failed += 1
            print("FAIL", name)
            traceback.print_exc()
    print(f"{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)


main()
