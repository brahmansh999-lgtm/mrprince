"""Local website for the model:  .venv\\Scripts\\python serve.py  [port]

Serves the project folder on http://127.0.0.1:<port>/ (localhost only) and opens the viewer.
The viewer loads out/Prince_Residence.glb and offers the .3dm / .glb / reports as downloads.
"""
import functools, http.server, mimetypes, sys, threading, webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
for ext, mt in ((".glb", "model/gltf-binary"), (".3dm", "application/octet-stream"), (".js", "text/javascript"),
                (".md", "text/markdown; charset=utf-8"), (".csv", "text/csv; charset=utf-8"), (".json", "application/json")):
    mimetypes.add_type(mt, ext)


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")          # always serve the latest rebuild
        if self.path.split("?")[0].endswith((".3dm", ".glb", ".zip")):
            self.send_header("Content-Disposition", f'attachment; filename="{Path(self.path.split("?")[0]).name}"')
        super().end_headers()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Handler, directory=str(ROOT)))
    url = f"http://127.0.0.1:{PORT}/viewer/"
    print(f"Prince Residence viewer: {url}   (Ctrl+C to stop)")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
