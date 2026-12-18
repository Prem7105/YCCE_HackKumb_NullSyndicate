"""Check the real FastAPI static routes without a provider or browser."""
from html.parser import HTMLParser
import unittest
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from app import app


class Assets(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.styles = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and "stylesheet" in attrs.get("rel", "").split():
            self.styles.append(attrs.get("href", ""))
        if tag == "script" and "src" in attrs:
            self.scripts.append(attrs["src"])


class FrontendStaticRoutes(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, base_url="http://localhost")
        self.addCleanup(self.client.close)
        self.index = self.client.get("/")
        self.assertEqual(self.index.status_code, 200)
        self.assertIn("text/html", self.index.headers["content-type"])
        self.assets = Assets()
        self.assets.feed(self.index.text)

    def get_asset(self, ref):
        url = urlsplit(ref)
        self.assertFalse(url.scheme or url.netloc or not url.path or
                         ".." in url.path.split("/"), f"Not a local asset: {ref}")
        response = self.client.get("/" + url.path.lstrip("/"))
        self.assertEqual(response.status_code, 200, ref)
        self.assertTrue(response.content, ref)
        return response

    def test_referenced_stylesheets_load(self):
        self.assertIn("styles.css", self.assets.styles)
        for ref in self.assets.styles:
            with self.subTest(asset=ref):
                r = self.get_asset(ref)
                self.assertIn("text/css", r.headers["content-type"])

    def test_referenced_scripts_and_audio_worker_load(self):
        for required in ("main.js", "hud.js", "visuals.js", "notes.js"):
            self.assertIn(required, self.assets.scripts)
        for ref in self.assets.scripts + ["audio.js", "vad-worker.js"]:
            with self.subTest(asset=ref):
                r = self.get_asset(ref)
                self.assertIn("javascript", r.headers["content-type"])


if __name__ == "__main__":
    unittest.main()
