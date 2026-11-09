"""Remove build leftovers with very long paths from a wheel, in place.

PySide6-Essentials' Windows wheel ships CMake object files such as
PySide6/qml/Qt/labs/assetdownloader/objects-RelWithDebInfo/.../qrc_qmake_Qt_labs_assetdownloader_init.cpp.obj
(151 characters). Blender extracts wheels under
%APPDATA%\\Blender Foundation\\Blender\\<ver>\\extensions\\.local\\lib\\python3.x\\site-packages\\
and its Python is not long-path aware, so for most user names the install fails with
"[WinError 206] The filename or extension is too long". These files are never used at runtime.

Usage: python tools/slim_wheel.py asset_linter/wheels/pyside6_essentials-*-win_amd64.whl
"""

import re
import sys
import zipfile
from pathlib import Path

DROP = re.compile(r"/objects-[^/]+/")  # CMake object directories (objects-Debug, objects-RelWithDebInfo, ...)


def slim(path):
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    dropped = []
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            if DROP.search(info.filename):
                dropped.append(info.filename)
                continue
            data = src.read(info)
            if info.filename.endswith(".dist-info/RECORD"):
                lines = data.decode().splitlines(keepends=True)
                data = "".join(l for l in lines if not DROP.search(l.split(",", 1)[0])).encode()
            dst.writestr(info, data)
    tmp.replace(path)
    longest = max(len(n) for n in zipfile.ZipFile(path).namelist())
    print(f"{path.name}: dropped {len(dropped)} file(s), longest path now {longest}")


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        slim(arg)
