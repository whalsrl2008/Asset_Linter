from . import operators, properties, qt_sheet, ui

_modules = (properties, operators, ui)


def register():
    for module in _modules:
        module.register()


def unregister():
    qt_sheet.shutdown()
    for module in reversed(_modules):
        module.unregister()
