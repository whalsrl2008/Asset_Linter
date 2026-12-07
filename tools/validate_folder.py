"""Validate every product folder under a root without opening Blender's window.

Blender -b --factory-startup --python tools/validate_folder.py -- <root> [--preset p.json] [--out report.csv]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from asset_validator import preset as presets  # noqa: E402
from asset_validator import report, validate  # noqa: E402


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(prog="validate_folder")
    parser.add_argument("root")
    parser.add_argument("--preset")
    parser.add_argument("--out", help="summary CSV path; details go next to it")
    parser.add_argument("--only", help="only folders whose name contains this")
    args = parser.parse_args(argv)

    preset = presets.load(args.preset)
    folders = [f for f in validate.discover(args.root) if not args.only or args.only in os.path.basename(f)]
    results = []
    for i, folder in enumerate(folders, 1):
        gen = validate.run(folder, preset)
        try:
            while True:
                next(gen)
        except StopIteration as stop:
            r = stop.value
        results.append(r)
        flags = ", ".join(c.label for c in r.fails) or "-"
        print(f"[{i}/{len(folders)}] {r.product_id} {r.name}: {report.verdict_text(r, preset)} "
              f"{'' if r.score is None else f'{r.score:.1f}'} · 불합격 {flags} · {r.seconds:.1f}s"
              f"{' · ' + r.error if r.error else ''}", flush=True)
    out = args.out or report.default_name(args.root)
    paths = report.write(results, preset, out)
    print("REPORT", *paths, flush=True)


main()
