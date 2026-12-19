"""Serve only the offline demo and its two production assets on loopback."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
DEMO = "/tests/frontend/lesson-diagrams/"
ALLOWED = {DEMO + name for name in ("index.html", "demo.css", "adapter.js", "demo.js")}
ALLOWED.update({"/static/lesson-diagrams.js", "/static/lesson-diagrams.css"})


class Handler(SimpleHTTPRequestHandler):
    def send_head(self):
        path = urlsplit(self.path).path
        if path in {"/", DEMO}:
            path = DEMO + "index.html"
        if path not in ALLOWED:
            self.send_error(404)
            return None
        self.path = path
        self.directory = str(ROOT)
        return super().send_head()


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 18764), Handler) as server:
        print("http://127.0.0.1:18764" + DEMO, flush=True)
        server.serve_forever()
