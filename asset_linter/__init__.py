from . import hide_done, isolate, operators, properties, qt_sheet, ui

_modules = (properties, operators, ui, isolate, hide_done)


def register():
    for module in _modules:
        module.register()


def unregister():
    qt_sheet.shutdown()
    for module in reversed(_modules):
        module.unregister()
