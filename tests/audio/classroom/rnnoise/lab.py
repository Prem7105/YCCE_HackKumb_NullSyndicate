"""Local-only lab. Python 3.11+, no dependency for prepare or serve."""
import hashlib
import io
import json
import sys
import tarfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATIC = HERE.parents[3] / "static"
CACHE = HERE / ".cache"
XIPH = "https://raw.githubusercontent.com/xiph/rnnoise/9acc1e5a633e0961a5895a73204df24744f199b6/"
SPEECH = "https://raw.githubusercontent.com/speechbrain/speechbrain/c672b6607d195b1fd2bf6e66c4b1eb281798bc02/tests/samples/ASR/"
ARCHIVE = "https://registry.npmjs.org/@jitsi/rnnoise-wasm/-/rnnoise-wasm-0.2.1.tgz"
COMMAND = ("https://raw.githubusercontent.com/tensorflow/tflite-micro/main/"
           "tensorflow/lite/micro/examples/micro_speech/testdata/")
FILES = {
    "no_1000ms.wav": "21e2b640385e4a751d480a87ae5a1633a6ff00e838b0e2ad48b22f8034e946d8",
    "yes_1000ms.wav": "b40e137a9d25bbdf135e03fa0f6bff4696d0bfc203aef8bc73b27c9428ba5a92",
    "rnnoise.js": "83a86f528a0f4d5c61a84be40dac9f15e5d114f24971bd5953f7f21879bc9bdf",
    "rnnoise.wasm": "677147b9248aedc0a00de79dc090d1ecead37c08c8bb773a790da16109d2c487",
    "COPYING": "e2f59ff41d9d03adc3dcf3deff170f8c8cf4a6eb4a9b174762a7656d23200ffa",
    "spk1_snt3.wav": "dc85f251ecb6f89652e8e3add9f35a39e86cb64a48384c89255437fd0f1bbc69",
    "spk1_snt4.wav": "719e441a93a3ec220dfc4337c30944aa1774847739ae9d461c3280b612cf869d",
    "spk1_snt5.wav": "6972d80554dfb14e5ad23c7b355a870e9beb18ab2331fbd4b12ff1777e6ed277",
    "spk2_snt1.wav": "5f3f534ba99f159358c6ee2e4fb5e42b3b9399f37f4e290651405c76095f26f0",
    "spk2_snt2.wav": "589bcda06796c124544138d7ff40562c146be5e06c1765f2fb4d27c22d19ea8a",
    "spk2_snt3.wav": "3831efa2081105f8c820312e83f605a320581761c75c52e06f908a12a5da8472",
}


def check(data, digest):
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Integrity check failed")
    return data


def download(url):
    with urllib.request.urlopen(url, timeout=40) as f:
        return f.read(2_000_000)


def prepare():
    CACHE.mkdir(exist_ok=True)
    archive = check(download(ARCHIVE), "c80b015b69701699868086a30015e5e680bee41a68df4c8ad2daed8b1bbc1173")
    with tarfile.open(fileobj=io.BytesIO(archive)) as package:
        (CACHE / "LICENSE").write_bytes(package.extractfile("package/LICENSE").read())
        for name, digest in FILES.items():
            dest = CACHE / name
            local = STATIC.parents[1] / "aaroh-ml-cache/public_samples" / name
            if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == digest:
                continue
            if name.startswith("rnnoise"):
                data = package.extractfile("package/dist/" + name).read()
            elif name == "COPYING":
                data = download(XIPH + name)
            elif name.endswith("_1000ms.wav"):
                data = download(COMMAND + name)
            else:
                data = local.read_bytes() if local.exists() else download(SPEECH + name)
            dest.write_bytes(check(data, digest))
            print(name, len(data))


def routes():
    files = {"/": HERE / "index.html"}
    for ext in ("*.mjs", "*.css"):
        files.update({"/" + f.name: f for f in HERE.glob(ext)})
    files.update({"/rn/" + f.name: f for f in (STATIC / "classroom-audio/rnnoise").glob("*.mjs")})
    files.update({"/assets/" + n: CACHE / n for n in FILES})
    files["/vad-worker.js"] = STATIC / "vad-worker.js"
    for name in ["ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs",
                 "ort-wasm-simd-threaded.wasm", "silero_vad.onnx"]:
        files["/models/" + name] = STATIC / "models" / name
    return files


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        file = self.server.files.get(self.path)
        if not file or not file.is_file():
            return self.send_error(404)
        data = file.read_bytes()
        if file.suffix == ".wav":
            check(data, FILES[file.name])
        self.send_response(200)
        self.send_header("Content-Type", {".js": "text/javascript", ".mjs": "text/javascript",
            ".html": "text/html; charset=utf-8", ".css": "text/css", ".wasm": "application/wasm",
            ".wav": "audio/wav"}.get(file.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass  # rapid worker replacement can abort an in-flight asset request


def run(server):
    from playwright.sync_api import sync_playwright
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", args=["--use-fake-device-for-media-stream"])
        page = browser.new_page(permissions=["microphone"])
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("http://127.0.0.1:%d/" % server.server_port)
        page.set_default_timeout(180000)
        try:
            method = "safety" if mode == "check" else "run"
            result = page.evaluate("async () => (await import('/check.mjs'))." + method + "()")
        finally:
            server.shutdown()
        if errors:
            raise RuntimeError(errors)
        if mode == "check":
            print(result)
            return
        result["chrome"] = browser.version
        browser.close()
        (HERE / "measurements.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if mode == "prepare":
        prepare()
    elif mode in ("serve", "run", "check"):
        with ThreadingHTTPServer(("127.0.0.1", 8112 if mode == "serve" else 0), Handler) as server:
            server.files = routes()
            if mode != "serve":
                run(server)
            else:
                print("http://127.0.0.1:8112/", flush=True)
                server.serve_forever()
    else:
        sys.exit("Expected prepare, serve, check or run")
