"""Opening the Qt window. Same Qt stack as Asset Linter: PySide6 through QtPy, blender-qt, QDarkStyle.

Nothing Qt-related is imported until the window is first opened.
"""

import importlib.util
import os
import sys

import bpy

_window = None
_initialized = False
_available = None


def available():
    """Cached, since panels ask on every redraw."""
    global _available
    if _available is None:
        _available = all(importlib.util.find_spec(name) is not None for name in ("PySide6", "qtpy", "blender_qt"))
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
    """Make Qt follow Blender's UI scale, as Asset Linter does. Only takes effect before the QApplication exists."""
    from qtpy import QtWidgets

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


def window():
    """The open window, or None."""
    return _window


def open_window():
    global _window, _initialized
    os.environ.setdefault("QT_API", "pyside6")
    import blender_qt

    if not _initialized:
        if sys.platform == "darwin":
            _patch_macos_attachment()
        _match_blender_scale()
        blender_qt.init()
        _initialized = True

    from . import qt_window

    if _window is None:
        _window = qt_window.ValidatorWindow()
    blender_qt.register_window(_window, unique=True, on_close=_closed)
    return _window


def _closed(window):
    """blender-qt deletes a managed window once it closes, so the next open builds a new one."""
    global _window
    try:
        window.stop()
    except RuntimeError:
        pass  # the Qt object was already destroyed
    if _window is window:
        _window = None


def shutdown():
    """Close our window. blender-qt itself stays up while another add-on (Asset Linter) still has a window."""
    global _window, _initialized
    if not _initialized:
        return
    import blender_qt

    if _window is not None:
        try:
            _window.stop()
            _window.close()
        except RuntimeError:
            pass
    _window = None
    if not blender_qt.managed_windows():
        blender_qt.shutdown()
    _initialized = False
