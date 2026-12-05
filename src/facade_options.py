"""Build every facade option (A from facade_params.yaml, B/C/D... from options/option_<X>.yaml).

    python facade_options.py            -> all options
    python facade_options.py B D        -> just these

Per option: build/FACADE_<X>.npz/.glb (viewer), renders + clearance checks in checks/ (A) or
checks/option_<X>/ (others). The viewer's Model buttons load build/FACADE_<X>.glb.
"""
import os, subprocess, sys
from pathlib import Path

SRC = Path(__file__).resolve().parent
ROOT = SRC.parent
STEPS = [["facade_skin.py"], ["facade_export.py"], ["facade_render.py", "both"],
         ["facade_checks.py", "front"], ["facade_checks.py", "left"]]


def main(opts):
    if not opts:
        opts = ["A"] + sorted(p.stem.split("_")[-1] for p in (ROOT / "options").glob("option_*.yaml"))
    for X in opts:
        env = dict(os.environ, FACADE_OPTION=X)
        print(f"=== Facade Option {X}")
        for st in STEPS:
            r = subprocess.run([sys.executable, "-W", "ignore", str(SRC / st[0])] + st[1:], cwd=SRC, env=env)
            if r.returncode:
                sys.exit(f"Option {X}: {' '.join(st)} failed")


if __name__ == "__main__":
    main([a.upper() for a in sys.argv[1:]])
