"""One-command rebuild:  .venv\\Scripts\\python run.py

PDF plans  ->  extract + calibrate (per floor)  ->  plan JSON  ->  solids  ->  .3dm / .glb  ->  checks  ->  viewer manifest
Edit config.yaml (levels, heights, sills, tolerances...) and rerun; everything is regenerated.

  python run.py            full rebuild
  python run.py --serve    full rebuild, then start the local website (http://127.0.0.1:8000/viewer/)
"""
import json, os, subprocess, sys, time, zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC, BUILD, OUT, CHECKS, VIEWER = (ROOT / d for d in ("src", "build", "out", "checks", "viewer"))
PY = sys.executable
FLOORS = ["GF", "FF", "SF"]

STEPS = [
    ("Extract + calibrate + plan JSON (GF, FF, SF)", ["plan.py", *FLOORS]),
    ("Walls, openings, frames, glass, rooms",        ["build.py", *FLOORS]),
    ("Stairs (main curved, rear spiral, roof stair)", ["stairs.py"]),
    ("Slabs, voids, parapets, lift core, roof",       ["massing.py"]),
    ("Site (boundary, gates, guard room, ground, water)", ["site_model.py"]),
    ("Export GLB (web viewer)",                       ["export_glb.py"]),
    ("Export 3DM (Rhino, inches)",                    ["export_3dm.py"]),
    ("Checks (overlay, room audit, openings, cores, counts, slabs)", ["checks.py"]),
    ("Facade Option A: continuous skin from facade_params.yaml (south + west)", ["facade_skin.py"]),
    ("Facade Option A: viewer model (build/FACADE_A.glb)", ["facade_export.py"]),
    ("Facade Option A: renders vs reference", ["facade_render.py", "both"]),
    ("Facade Option A: openings clearance, south", ["facade_checks.py", "front"]),
    ("Facade Option A: openings clearance, west", ["facade_checks.py", "left"]),
]


def human(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def manifest():
    """Download list for the website + a zip of all check reports."""
    z = OUT / "Prince_Residence_checks.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        for p in sorted(CHECKS.glob("*")):
            if p.is_file() and p.suffix in (".md", ".csv", ".png", ".json"):
                f.write(p, f"checks/{p.name}")
        for p in ("ASSUMPTIONS.md", "README.md", "config.yaml"):
            if (ROOT / p).exists():
                f.write(ROOT / p, p)
    items = [
        ("Rhino model (.3dm, inches, layered)", "out/Prince_Residence.3dm", "design team, engineers & consultants"),
        ("glTF model (.glb, metres)", "out/Prince_Residence.glb", "web / AR / other 3D tools"),
        ("Check reports (.zip)", "out/Prince_Residence_checks.zip", "QA: overlays, room audit, openings schedule"),
        ("Checks summary (.md)", "checks/CHECKS.md", "quick read of all checks"),
        ("Assumptions (.md)", "ASSUMPTIONS.md", "everything assumed or not drawn"),
    ]
    dl = [dict(label=l, href="../" + h, size=human((ROOT / h).stat().st_size), **{"for": w})
          for l, h, w in items if (ROOT / h).exists()]
    (VIEWER / "manifest.json").write_text(json.dumps(dict(built=datetime.now().strftime("%d %b %Y %H:%M"), downloads=dl), indent=1))


def main():
    t0 = time.time()
    for d in (BUILD, OUT, CHECKS):
        d.mkdir(exist_ok=True)
    for p in BUILD.glob("*_regions.json"):        # cached flood fills: recompute on every full run
        p.unlink()
    for i, (title, cmd) in enumerate(STEPS, 1):
        print(f"[{i}/{len(STEPS)}] {title}", flush=True)
        t = time.time()
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        r = subprocess.run([PY, "-W", "ignore", *cmd], cwd=SRC, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env)
        if r.returncode:
            print(r.stdout[-3000:], r.stderr[-3000:])
            sys.exit(f"step failed: {' '.join(cmd)}")
        last = [l for l in r.stdout.strip().splitlines() if l.strip() and l.strip() != "}"][-1:]
        print(f"      done in {time.time() - t:.0f}s  {last[0][:110] if last else ''}", flush=True)
    manifest()
    print(f"\nRebuilt in {time.time() - t0:.0f}s")
    print("  out/Prince_Residence.3dm          Rhino model (inches)")
    print("  out/Prince_Residence.glb          glTF for the web viewer")
    print("  out/Prince_Residence_checks.zip   all check reports")
    print("  checks/CHECKS.md                  check summary")
    print("  viewer/index.html                 run  python serve.py  ->  http://127.0.0.1:8000/viewer/")
    if "--serve" in sys.argv:
        subprocess.run([PY, str(ROOT / "serve.py")])


if __name__ == "__main__":
    main()
