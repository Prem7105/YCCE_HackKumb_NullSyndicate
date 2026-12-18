"""Offline lab checks. Uses fabricated vectors and samples, no microphone or ML imports."""
from array import array
from contextlib import ExitStack
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from speaker import ExtractionResult, ExtractorConfig, preprocess_audio, validate_trials_batch
from speaker_lab import Handler, Lab, RATE


class FakeModel:
    config = ExtractorConfig()
    device = device_name = "cpu"
    is_ready = True

    def extract_embedding(self, samples, rate):
        _, quality = preprocess_audio(samples, rate)
        vector = (1., 0.) if samples[0] > 0 else (0., 1.)
        return ExtractionResult(status=quality.status, audio_validation=quality,
                                embedding=vector if quality.valid else None, inference_ms=1.5)


def new_lab():
    return Lab(FakeModel(), "a" * 40, True, source="synthetic")


class SpeakerLabTest(unittest.TestCase):
    def test_consent_order_expiry_and_isolation(self):
        lab = new_lab()
        for args in [(False, True, "yes"), (True, False, "yes"), (True, True, "")]:
            with self.assertRaises(PermissionError):
                lab.start(*args)
        self.assertFalse(lab.store.active_session_ids())
        key = lab.start(True, True, "no")
        with self.assertRaises(ValueError):
            lab.start(True, True, "no")
        with self.assertRaises(ValueError):
            lab.process(key, 1, "near", [])
        with self.assertRaises(PermissionError):
            lab.process(key, 1, "other", [])
        self.assertFalse(lab.close("wrong"))
        lab.expires = 0
        with self.assertRaises(PermissionError):
            lab.process(key, 1, "enroll", [])
        lab.close(key, disconnect=True)
        next_key = lab.start(True, True, "no")
        self.assertNotEqual(next_key, key)
        with self.assertRaises(PermissionError):
            lab.process(key, 1, "enroll", [])
        lab.close(next_key)

    def test_three_segments_short_overlap_and_deletion(self):
        lab = new_lab()
        key = lab.start(True, True, "yes")
        quiet = array("f", [0.]) * RATE
        self.assertEqual(lab.process(key, 1, "enroll", quiet)["segments"], 0)
        for seq in range(2, 5):
            result = lab.process(key, seq, "enroll", array("f", [.04 * seq]) * RATE)
            self.assertEqual(result["enrolled"], seq == 4)
        template = lab.store.get_template(key)
        self.assertEqual(template.segment_count, 3)
        with self.assertRaises(ValueError):
            lab.process(key, 5, "enroll", quiet)
        with self.assertRaises(ValueError):
            lab.process(key, 4, "near", quiet)
        rows = []
        for seq, (case, amp, expected) in enumerate([
                ("near", 0.3, "target"), ("other", -0.3, "other"),
                ("stop", 0.25, "insufficient_speech"), ("overlap", 0.2, "uncertain")], 5):
            n = RATE // 4 if case == "stop" else RATE
            result = lab.process(key, seq, case, array("f", [amp]) * n)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["collection_ms"], n / 16)
            self.assertIsNone(result["gpu_peak_mib"])
            self.assertNotIn(key, json.dumps(result))
            rows.append(result["trial"])
        self.assertEqual(len(validate_trials_batch(rows)), 4)
        self.assertFalse(rows[-1]["accepted"])
        self.assertTrue(lab.close(key))
        self.assertTrue(template.is_deleted)
        self.assertFalse(lab.store.active_session_ids())

    def test_loopback_headers_stream_and_disconnect(self):
        with ExitStack() as stack:
            server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), Handler))
            server.lab = new_lab()
            threading.Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            origin = "http://127.0.0.1:" + str(server.server_port)

            def request(path, headers, body=b""):
                client = HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                client.request("POST", path, body=body, headers=headers)
                return client.getresponse()

            headers = {"Origin": origin, "X-Adult": "yes", "X-Consent": "yes", "X-Partner": "no"}
            for bad in [dict(headers, Origin="null"), dict(headers, Host="example.invalid"), {"Origin": origin}]:
                with request("/start", bad) as error:
                    self.assertEqual(error.status, 403)
            with request("/start", headers) as channel:
                self.assertEqual(channel.status, 200)
                key = json.loads(channel.readline())["key"]
                send = {"Origin": origin, "X-Session": key, "X-Seq": "1", "X-Condition": "enroll",
                        "Content-Type": "application/octet-stream"}
                with request("/sample", send, b"bad") as error:
                    self.assertEqual(error.status, 409)
                with request("/sample", send, (array("f", [.2]) * RATE).tobytes()) as response:
                    self.assertEqual(json.load(response)["segments"], 1)
            deadline = time.monotonic() + 4
            while server.lab.owner and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertFalse(server.lab.store.active_session_ids())


if __name__ == "__main__":
    unittest.main()
