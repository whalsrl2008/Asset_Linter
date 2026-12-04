"""Optional Qt sheet window (prototype).

Needs PySide6 and blender-qt to be importable; the rest of the addon works without them.
Nothing Qt-related is imported until the window is first opened.
"""

import importlib.util
import os
import sys

import bpy

from . import i18n, normals

_window = None
_initialized = False
_available = None


def available():
    """Cached, since panels ask on every redraw."""
    global _available
    if _available is None:
        _available = all(importlib.util.find_spec(name) is not None for name in ("PySide6", "blender_qt"))
    return _available


def _patch_macos_attachment():
    """Replace blender-qt 0.4.2's macOS window attachment.

    It calls objc_msgSend through ctypes without argument types, so 64-bit pointers get truncated
    and Blender crashes on Apple Silicon. These versions declare one prototype per call signature.
    """
    import ctypes
    import ctypes.util

    from blender_qt._internal.platform import macos

    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    objc.object_getClassName.restype = ctypes.c_char_p
    objc.object_getClassName.argtypes = [ctypes.c_void_p]
    send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
    send_count = ctypes.CFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
    send_index = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong)(
        ("objc_msgSend", objc))
    send_child = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)(
        ("objc_msgSend", objc))

    def sel(name):
        return objc.sel_registerName(name.encode())

    blender_window = []
    attached = set()

    def find_blender_window():
        # NSApp.mainWindow can already be the Qt window, so pick the first window that isn't Qt's.
        if not blender_window:
            app = send(objc.objc_getClass(b"NSApplication"), sel("sharedApplication"))
            windows = app and send(app, sel("windows"))
            if not windows:
                return None
            for i in range(send_count(windows, sel("count"))):
                window = send_index(windows, sel("objectAtIndex:"), i)
                if window and not objc.object_getClassName(window).startswith(b"QNS"):
                    blender_window.append(window)
                    break
            else:
                return None
        return blender_window[0]

    def bind_widget(widget):
        parent = find_blender_window()
        # On macOS winId() is the NSView; its window is the NSWindow to attach.
        child = send(int(widget.winId()), sel("window"))
        if not parent or not child or parent == child:
            return False
        if child not in attached:
            send_child(parent, sel("addChildWindow:ordered:"), child, 1)  # NSWindowAbove
            attached.add(child)
        return True

    macos.find_blender_window = find_blender_window
    macos.bind_widget = bind_widget


def _match_blender_scale():
    """Make Qt follow Blender's UI scale (Resolution Scale x OS display scaling).

    blender-qt sets QT_SCALE_FACTOR=1 and QT_FONT_DPI=96 with setdefault, which ignores Windows
    display scaling: at 150% the sheet drew text at 2/3 of Blender's size. Retina is handled by Qt
    itself (device pixel ratio 2). On Windows system.ui_scale (Resolution Scale x display scaling)
    is the factor. On macOS it also includes Retina (2.0 at 100%), which doubled the sheet on top of
    Qt's own device pixel ratio, and the OS has no display scaling of its own, so only Resolution
    Scale applies; QT_FONT_DPI=96 enlarged everything by another 4/3 there, where the logical DPI
    is 72. Only takes effect before the QApplication exists.
    """
    from PySide6 import QtWidgets

    if QtWidgets.QApplication.instance() is not None:
        return
    if sys.platform == "darwin":
        os.environ.setdefault("QT_FONT_DPI", "72")
    if "QT_SCALE_FACTOR" in os.environ:
        return
    if sys.platform == "darwin":
        scale = bpy.context.preferences.view.ui_scale or 1.0
    else:
        scale = bpy.context.preferences.system.ui_scale or 1.0
    os.environ["QT_SCALE_FACTOR"] = f"{scale:.3g}"


def open_window():
    global _window, _initialized
    import blender_qt

    if not _initialized:
        if sys.platform == "darwin":
            _patch_macos_attachment()
        _match_blender_scale()
        blender_qt.init()
        _initialized = True

    from . import qt_sheet_ui

    if _window is None:
        _window = qt_sheet_ui.SheetWindow()
        qt_sheet_ui.install_handlers(_window)
    blender_qt.register_window(_window, unique=True, on_close=_closed)
    # Nothing watched the meshes while the window was closed. The first check of a heavy scene takes a while,
    # so the window shows up before it starts.
    normals.forget()
    _window.status.setText(i18n.tr("Checking..."))
    _window.schedule_refresh()
    return _window


def rebuild():
    """Build the open sheet window again (after the language changed), where it was."""
    global _window
    if _window is None:
        return
    try:
        geometry = _window.geometry()
        _window.close()  # _closed forgets it
    except RuntimeError:
        geometry = None
    _window = None
    window = open_window()
    if geometry is not None:
        window.setGeometry(geometry)


def _closed(window):
    """blender-qt deletes a managed window once it closes, so the next open builds a new one."""
    global _window
    from . import qt_sheet_ui

    qt_sheet_ui.remove_handlers()
    try:
        window.preview.free()
    except RuntimeError:
        pass  # the Qt object was already destroyed
    if _window is window:
        _window = None


def shutdown():
    global _window, _initialized
    if not _initialized:
        return
    import blender_qt

    from . import qt_sheet_ui

    qt_sheet_ui.remove_handlers()
    if _window is not None:
        try:
            _window.preview.free()
        except RuntimeError:
            pass  # the Qt object was already destroyed
    blender_qt.shutdown()
    _window = None
    _initialized = False
