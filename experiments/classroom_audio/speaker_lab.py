"""Offline, opt-in ECAPA microphone study. Run directly with the existing ML venv."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import threading
import time

from speaker import (ECAPAEmbeddingExtractor, ExtractorConfig, ShadowSpeakerVerifier,
                     TemporaryEnrollmentStore, trial_from_verification)

ROOT = Path(__file__).resolve().parent
RATE = 16_000
PORT = 8103
PAIRED = {"other", "background", "overlap"}
CONDITIONS = {
    "enroll": None, "near": "target", "far": "target", "noise": "target",
    "stop": "target", "ruko": "target", "thamba": "target",
    "other": "other", "background": "other", "overlap": "overlap",
}


def working_set_mib():
    """Current Python process resident memory, including ML runtime allocations."""
    if os.name == "nt":
        import ctypes as c

        class Counters(c.Structure):
            _fields_ = [("size", c.c_uint32), ("faults", c.c_uint32), ("peak", c.c_size_t),
                        ("rss", c.c_size_t), ("other", c.c_size_t * 6)]

        info = Counters()
        info.size = c.sizeof(info)
        if c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1), c.byref(info), info.size):
            return round(info.rss / 2**20, 2)
    elif Path("/proc/self/statm").is_file():
        pages = int(Path("/proc/self/statm").read_text().split()[1])
        return round(pages * os.sysconf("SC_PAGE_SIZE") / 2**20, 2)
    return None


class Lab:
    """One owner at a time. Disconnect and deletion serialize with in-flight inference."""

    def __init__(self, extractor, sha, dirty, *, source="physical"):
        self.extractor, self.sha, self.dirty, self.source = extractor, sha, dirty, source
        self.store = TemporaryEnrollmentStore()
        self.verifier = ShadowSpeakerVerifier(extractor=extractor, enrollment_store=self.store)
        self.lock = threading.Lock()
        self.owner = None
        self.cuda = None
        if (extractor.device or "").startswith("cuda"):
            from torch import cuda
            self.cuda = cuda

    def start(self, adult, consent, partner):
        if adult is not True or consent is not True or partner not in ("yes", "no"):
            raise PermissionError
        with self.lock:
            if self.owner or not self.extractor.is_ready:
                raise ValueError
            key = secrets.token_urlsafe(24)
            self.store.start_enrollment(key, consent_granted=consent, adult_confirmed=adult,
                                        min_segments=3, max_segments=3)
            self.owner = key
            self.paired = partner == "yes"
            self.run_id = "speaker-" + secrets.token_hex(6)
            self.seq = 0
            self.expires = time.monotonic() + 120
            return key

    def close(self, key, *, disconnect=False):
        with self.lock:
            if not key or self.owner != key:
                return False
            if disconnect:
                self.store.on_disconnect(key)
            else:
                self.store.delete_template(key)
            self.owner = None
            return True

    def process(self, key, seq, case, samples):
        with self.lock:
            if not key or key != self.owner or time.monotonic() >= self.expires:
                raise PermissionError
            if case not in CONDITIONS or (case in PAIRED and not self.paired):
                raise PermissionError
            enrolled = self.store.get_template(key) is not None
            if seq != self.seq + 1 or (case == "enroll") == enrolled:
                raise ValueError
            self.seq = seq
            self.expires = time.monotonic() + 120
            if self.cuda:
                self.cuda.reset_peak_memory_stats()
            start = time.perf_counter()
            if case == "enroll":
                segment = self.store.add_segment(key, samples=samples, sample_rate=RATE,
                                                 extractor=self.extractor)
                ready = segment.accepted and segment.segment_count == 3
                if ready and not self.store.complete_enrollment(key).completed:
                    raise ValueError
                result = dict(status=segment.status, segments=segment.segment_count,
                              enrolled=ready, inference_ms=segment.extraction_ms)
            else:
                v = self.verifier.verify_audio(samples, RATE, session_id=key,
                                               overlap_detected=case == "overlap")
                trial = trial_from_verification(
                    v, sha=self.sha, run_id=self.run_id, trial_id=str(seq), condition=case,
                    truth=CONDITIONS[case], source=self.source,
                    invalid_reason=v.decision if v.similarity is None else None,
                    lang={"stop": "en-IN", "ruko": "hi-IN", "thamba": "mr-IN"}.get(case),
                )
                result = dict(status=v.decision, similarity=v.similarity, trial=trial,
                              inference_ms=v.inference_ms, active_s=v.speech_duration_s)
            return dict(**result, processing_ms=1000 * (time.perf_counter() - start),
                        collection_ms=1000 * len(samples) / RATE, cpu_rss_mib=working_set_mib(),
                        gpu_peak_mib=round(self.cuda.max_memory_allocated() / 2**20, 2)
                        if self.cuda else None)


class Handler(BaseHTTPRequestHandler):
    timeout = 8

    def log_message(self, *_):
        pass  # No request logging.

    def headers_for(self, status, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Permissions-Policy", "microphone=(self), camera=()")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src data:; style-src 'self' 'unsafe-inline'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()

    def allowed(self, post=False):
        host = f"127.0.0.1:{self.server.server_port}"
        origin = "http://" + host
        return (self.headers.get("Host") == host and
                self.headers.get("Origin", None if post else origin) == origin and
                "Transfer-Encoding" not in self.headers)

    def do_GET(self):
        if not self.allowed():
            return self.headers_for(403, "text/plain")
        files = {"/": "index.html", "/guide.js": "guide.js", "/capture.js": "capture.js"}
        if self.path not in files:
            return self.headers_for(404, "text/plain")
        self.headers_for(200, "text/html; charset=utf-8" if self.path == "/" else "text/javascript")
        self.wfile.write((ROOT / "speaker_ui" / files[self.path]).read_bytes())

    def stay_connected(self, lab):
        # A streaming response ties RAM enrollment to this specific open tab.
        # A dead browser loses the connection, with idle expiry as a backstop.
        key = lab.start(self.headers.get("X-Adult") == "yes",
                        self.headers.get("X-Consent") == "yes", self.headers.get("X-Partner"))
        try:
            self.headers_for(200, "application/x-ndjson")
            initial = dict(key=key, sha=lab.sha, dirty=lab.dirty,
                           device=lab.extractor.device_name, revision=lab.extractor.config.revision)
            self.wfile.write((json.dumps(initial) + "\n").encode())
            while lab.owner == key and time.monotonic() < lab.expires:
                time.sleep(1)
                self.wfile.write(b"\n")
        finally:
            lab.close(key, disconnect=True)

    def do_POST(self):
        if not self.allowed(True):
            return self.headers_for(403, "text/plain")
        lab = self.server.lab
        key = self.headers.get("X-Session")
        try:
            if self.path == "/start":
                return self.stay_connected(lab)
            if self.path == "/delete":
                if not lab.close(key):
                    raise PermissionError
                return self.headers_for(204, "text/plain")
            if self.path != "/sample" or not key or key != lab.owner:
                raise PermissionError
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 5 * RATE * 4 or self.headers.get("Content-Type") != "application/octet-stream":
                raise ValueError
            pcm = bytearray(size)
            try:
                # Consume even a misaligned bounded body before returning an error.
                # Otherwise Windows can reset the socket before the reply arrives.
                if self.rfile.readinto(pcm) != size or size % 4:
                    raise ValueError
                result = lab.process(key, int(self.headers.get("X-Seq", "0")),
                                     self.headers.get("X-Condition"), memoryview(pcm).cast("f"))
            finally:
                pcm[:] = bytes(size)
            payload = json.dumps(result, allow_nan=False).encode()
            self.headers_for(200, "application/json")
            self.wfile.write(payload)
        except PermissionError:
            self.headers_for(403, "text/plain")
        except ValueError:
            self.headers_for(409, "text/plain")
        except OSError:
            lab.close(key, disconnect=True)
        except Exception:
            lab.close(key, disconnect=True)
            self.headers_for(500, "text/plain")


def main():
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    cache = ROOT.parents[2] / "aaroh-ml-cache"
    os.environ.setdefault("HF_HOME", str(cache / "hf"))
    model = ECAPAEmbeddingExtractor(ExtractorConfig(
        cache_dir=os.getenv("AAROH_SPEAKER_CACHE_DIR", str(cache / "speechbrain")),
        local_files_only=True,
    ))
    if not model.ensure_loaded():
        raise SystemExit("ECAPA unavailable. Check the local cache and ML environment.")

    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, text=True).strip()

    lab = Lab(model, git("rev-parse", "HEAD"), bool(git("status", "--porcelain")))
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        server.lab = lab
        print(f"Offline ECAPA on {model.device_name} · http://127.0.0.1:{PORT}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            with lab.lock:
                lab.owner = None
                lab.store.on_stop()


if __name__ == "__main__":
    main()
