"""Asset Validator: batch quality report for Snap-To-Asset furniture models. Reports only; never edits a file."""


def register():
    from . import operators
    operators.register()


def unregister():
    from . import highlight, operators, qt_app
    qt_app.shutdown()
    highlight.clear()
    operators.unregister()
