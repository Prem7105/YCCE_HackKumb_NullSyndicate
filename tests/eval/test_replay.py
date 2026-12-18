"""Synthetic WebSocket and temporary WAV fixtures; no real speech/API use."""
import asyncio
import base64
import json
import tempfile
import unittest
import wave
from pathlib import Path

import bench
from run_eval import CHUNK_FRAMES, digest, load_workload, local_endpoint, pace_pcm, phase_deadline, run_trial, score_rows


class Socket:
    def __init__(self, *, ack="verified", final=True, pcm=True, stale=False, error=False):
        self.q = asyncio.Queue()
        self.q.put_nowait(json.dumps({"kind": "ready", "session": "s1", "sample_rate": 16000}))
        self.sent = []
        self.final_received = False
        self.after_final = asyncio.Event()
        self.ack, self.final, self.pcm, self.stale, self.error = ack, final, pcm, stale, error

    async def send(self, data):
        self.sent.append(data)
        if isinstance(data, bytes):
            return
        event = json.loads(data)
        if event["event"] == "terms":
            payload = {"kind": "ack", "session": "s1", "revision": 1}
            if self.ack == "verified":
                payload["terms"] = event["terms"]
            elif self.ack == "mismatch":
                payload["terms"] = ["not requested"]
            await self.q.put(json.dumps(payload))
        elif event["event"] == "speech_end":
            if self.error:
                await self.q.put(json.dumps({"kind": "error", "session": "s1", "code": "provider_timeout"}))
                return
            if self.stale:
                await self.q.put(json.dumps({"kind": "pcm", "session": "old", "turn": 1, "audio": "AQI="}))
            if self.final:
                await self.q.put(json.dumps({"kind": "transcript.final", "session": "s1", "turn": 1,
                                             "text": "Dijkstra algorithm", "detected": "hi-IN"}))
            if self.pcm:
                await self.q.put(json.dumps({"kind": "pcm", "session": "s1", "turn": 1,
                                             "audio": base64.b64encode(b"\x01\x02").decode()}))

    async def recv(self):
        if self.final_received:
            self.after_final.set()
        raw = await self.q.get()
        if json.loads(raw)["kind"] == "transcript.final":
            self.final_received = True
        return raw


def job():
    return {"id": "01", "condition": "on", "pcm": b"\x01\x02" * 10, "terms": ["graph"]}


class ReplayTests(unittest.IsolatedAsyncioTestCase):
    async def test_pacing_exact_bytes(self):
        class Sink:
            def __init__(self):
                self.sent = []
            async def send(self, data):
                self.sent.append(data)
        sink = Sink()
        elapsed = [0.0]
        async def sleep(dt):
            elapsed[0] += dt
        data = b"\x01\x02" * (2 * CHUNK_FRAMES + 10)
        ms = await pace_pcm(sink, data, clock=lambda: elapsed[0], sleep=sleep)
        self.assertEqual(b"".join(sink.sent), data)
        self.assertEqual([len(x) for x in sink.sent], [640, 640, 20])
        self.assertAlmostEqual(ms, 650 / 16)

    async def test_verified(self):
        ws = Socket(stale=True)
        r = await run_trial(ws, job(), timeout=0.1)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["transcript"], "Dijkstra algorithm")
        self.assertTrue(r["ack_verified"])
        self.assertEqual(r["ack_revision"], 1)
        self.assertEqual(r["stale_packets_seen"], 1)
        self.assertGreaterEqual(r["speech_end_to_pcm_arrival_ms"], 0)
        self.assertIsNone(r["ttfa_ms"])
        self.assertIsNone(r["cut_ms"])
        self.assertEqual([json.loads(x)["event"] for x in ws.sent if isinstance(x,str)],
                         ["language", "terms", "speech_start", "speech_end"])
        self.assertEqual(b"".join(x for x in ws.sent if isinstance(x,bytes)), job()["pcm"])

    async def test_ack_mismatch(self):
        r = await run_trial(Socket(ack="mismatch"), job(), timeout=0.1)
        self.assertEqual(r["status"], "error")
        self.assertFalse(r["ack_verified"])

    async def test_legacy_ack_unverified(self):
        r = await run_trial(Socket(ack="legacy"), job(), timeout=0.1)
        self.assertEqual(r["status"], "unverified_ack")
        self.assertIsNone(score_rows([r])[0]["on"])

    async def test_timeout_preserves_transcript(self):
        ws = Socket(pcm=False)
        async def deadline(awaitable, timeout, phase):
            if phase != "final_and_pcm":
                return await awaitable
            # No tiny real wall-clock deadline on ready / ack / pacing.
            # Observe consumer requesting the next message after parsing final,
            # then simulate only the final/PCM deadline. The watchdog is for
            # a broken test synchronization, not the measured replay deadline.
            await asyncio.wait_for(ws.after_final.wait(), 1)
            return await phase_deadline(awaitable, timeout, phase)
        before = asyncio.all_tasks()
        r = await run_trial(ws, job(), timeout=0.02, deadline=deadline)
        self.assertEqual(asyncio.all_tasks(), before)
        self.assertEqual(r["status"], "timeout")
        self.assertEqual(r["timeout_phase"], "final_and_pcm")
        self.assertEqual(r["transcript"], "Dijkstra algorithm")
        self.assertIsNone(r["ttfa_ms"])
        self.assertEqual(score_rows([r])[0]["status"], "timeout")

    async def test_pacing_timeout_does_not_invent_transcript(self):
        ws = Socket(pcm=False)
        async def stalled_sleep(_):
            await asyncio.Event().wait()
        async def deadline(awaitable, timeout, phase):
            if phase == "audio_pacing":
                return await phase_deadline(awaitable, timeout, phase)
            return await awaitable
        before = asyncio.all_tasks()
        r = await run_trial(ws, job(), timeout=0.02, deadline=deadline, sleep=stalled_sleep)
        self.assertEqual(r["status"], "timeout")
        self.assertEqual(r["timeout_phase"], "audio_pacing")
        self.assertIsNone(r["transcript"])
        self.assertNotIn("speech_end", [json.loads(x)["event"] for x in ws.sent if isinstance(x, str)])
        self.assertEqual(asyncio.all_tasks(), before)

    async def test_revision_required_for_verified_ack(self):
        class InvalidRevision(Socket):
            revision = None

            async def recv(self):
                data = json.loads(await super().recv())
                if data["kind"] == "ack":
                    data["revision"] = self.revision
                return json.dumps(data)
        for revision in (None, True, 1.0):
            with self.subTest(revision=repr(revision)):
                ws = InvalidRevision()
                ws.revision = revision
                r = await run_trial(ws, job())
                self.assertEqual(r["ack_revision"], revision)
                self.assertFalse(r["ack_verified"])
                self.assertEqual(r["status"], "error")

    async def test_unscoped_ack_cannot_verify_vocabulary(self):
        class NoSession(Socket):
            def __init__(self):
                super().__init__()
                self.sent_unscoped_ack = False
                self.after_ack = asyncio.Event()

            async def recv(self):
                if self.sent_unscoped_ack:
                    self.after_ack.set()
                data = json.loads(await super().recv())
                if data["kind"] == "ack":
                    data.pop("session")
                    self.sent_unscoped_ack = True
                return json.dumps(data)
        ws = NoSession()

        async def expire_after_drop(awaitable, timeout, phase):
            if phase != "ack":
                return await phase_deadline(awaitable, timeout, phase)
            task = asyncio.create_task(awaitable)
            try:
                await asyncio.wait_for(ws.after_ack.wait(), 2)
                return await phase_deadline(task, 0, phase)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        r = await run_trial(ws, job(), deadline=expire_after_drop)
        self.assertFalse(r["ack_verified"])
        self.assertEqual(r["timeout_phase"], "vocabulary_ack")
        self.assertEqual(r["stale_packets_seen"], 1)

    async def test_error(self):
        r = await run_trial(Socket(error=True), job(), timeout=0.1)
        self.assertEqual(r["status"], "error")
        self.assertIsNone(r["speech_end_to_pcm_arrival_ms"])

    def test_non_local_rejected(self):
        for url in ("wss://example.com/voice", "ws://localhost/other", "ws://localhost/voice?x=1"):
            with self.assertRaises(ValueError):
                local_endpoint(url)
        self.assertEqual(local_endpoint("ws://127.0.0.1:8000/voice"), "http://127.0.0.1:8000")

    def test_prepare_40_identical_audio_pairs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "mixed").mkdir()
            manifest = {"seed":42,"snr_db":10,"clips":[]}
            gloss = {}
            for q in bench.suite:
                p = root / f"mixed/{q['id']}.wav"
                with wave.open(str(p), "wb") as f:
                    f.setparams((1,2,16000,0,"NONE","NONE"))
                    f.writeframes(b"\x01\x00\x05\x00"*100)
                gloss[q["topic"]] = ["synthetic glossary"]
                manifest["clips"].append({"id":q["id"],"lang":q["lang"],"topic":q["topic"],
                    "split":"evaluation","consent_scope":"synthetic fixture",
                    "mixed_path":f"mixed/{q['id']}.wav","mixed_sha256":digest(p.read_bytes()),
                    "condition_order":["off","on"] if int(q["id"])%2 else ["on","off"]})
            m, g = root/"manifest.json", root/"glossary.json"
            m.write_text(json.dumps(manifest))
            g.write_text(json.dumps(gloss))
            jobs, provenance = load_workload(m,g,root)
            self.assertEqual(len(jobs),40)
            self.assertEqual(len(provenance["manifest_sha256"]),64)
            for i in range(0,40,2):
                self.assertEqual(jobs[i]["pcm"],jobs[i+1]["pcm"])
                self.assertNotEqual(jobs[i]["condition"],jobs[i+1]["condition"])
            original_gloss = gloss.copy()
            gloss.pop("graph")
            g.write_text(json.dumps(gloss))
            with self.assertRaisesRegex(ValueError, "missing exact suite topic keys: graph"):
                load_workload(m,g,root)
            g.write_text(json.dumps(original_gloss))
            (root/"mixed/01.wav").write_bytes(b"modified")
            with self.assertRaises(ValueError):
                load_workload(m,g,root)


if __name__ == "__main__":
    unittest.main()
