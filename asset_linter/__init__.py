from . import isolate, operators, properties, qt_sheet, ui

_modules = (properties, operators, ui, isolate)


def register():
    for module in _modules:
        module.register()


def unregister():
    qt_sheet.shutdown()
    for module in reversed(_modules):
        module.unregister()
