import copy
import tempfile
import unittest
import wave
from pathlib import Path
import numpy as np
import bench


def rows():
    return [dict(id=q["id"], off=" ".join(q["terms"].split(";")),
                 on=" ".join(q["terms"].split(";")), ttfa_ms=700,
                 cut_ms=None, stale_frames=0, status="ok") for q in bench.suite]


def attempts():
    return [{"attempt_id": "a1", "cut_ms": 120, "stale_frames": 0, "status": "ok"}]


class ScoreTests(unittest.TestCase):
    def test_complete(self):
        report = bench.score(rows(), attempts(), source="synthetic")
        self.assertEqual(report["ttfa"]["gate"], "pass")
        self.assertEqual(report["interruptions"]["gate"], "pass")
        self.assertEqual(report["recall"]["on"]["hits"], 25)

    def test_missing_id(self):
        with self.assertRaises(ValueError):
            bench.score(rows()[:-1])

    def test_duplicate_id(self):
        data = rows()
        data[-1]["id"] = "01"
        with self.assertRaises(ValueError):
            bench.score(data)

    def test_pending_blank_template(self):
        result = bench.score(bench.template())
        self.assertEqual(result["ttfa"]["gate"], "pending")
        self.assertEqual(result["interruptions"]["gate"], "pending")
        self.assertIsNone(result["recall"]["on"]["percent"])

    def test_strict_median(self):
        data = rows()
        for r in data:
            r["ttfa_ms"] = 900
        self.assertEqual(bench.score(data)["ttfa"]["gate"], "fail")

    def test_strict_p95(self):
        data = rows()
        for r in data[-2:]:
            r["ttfa_ms"] = 1500
        self.assertEqual(bench.score(data)["ttfa"]["p95_ms"], 1500)
        self.assertEqual(bench.score(data)["ttfa"]["gate"], "fail")

    def test_strict_cutoff(self):
        a = attempts()
        a[0]["cut_ms"] = 300
        self.assertEqual(bench.score(rows(), a)["interruptions"]["gate"], "fail")

    def test_missing_interruptions(self):
        self.assertEqual(bench.score(rows())["interruptions"]["gate"], "pending")

    def test_multi_interrupt_worst(self):
        a = attempts() + [{"attempt_id": "a2", "cut_ms": 350, "stale_frames": 0}]
        result = bench.score(rows(), a)["interruptions"]
        self.assertEqual(result["worst_ms"], 350)
        self.assertEqual(result["gate"], "fail")

    def test_stale_rendered(self):
        data = rows()
        data[0]["stale_frames"] = 1
        self.assertEqual(bench.score(data, attempts())["interruptions"]["gate"], "fail")

    def test_invalid_latency(self):
        for bad in [-1, float("inf"), float("nan"), True, "0.7 s"]:
            with self.subTest(bad=bad):
                data = rows()
                data[0]["ttfa_ms"] = bad
                with self.assertRaises(ValueError):
                    bench.score(data)

    def test_timeout(self):
        data = rows()
        data[0].update(status="timeout", ttfa_ms=None)
        result = bench.score(data)["ttfa"]
        self.assertEqual(result["gate"], "fail")
        self.assertEqual(result["n"], 19)
        self.assertEqual(result["failures"], ["01"])

    def test_missing_latency(self):
        data = rows()
        data[0]["ttfa_ms"] = None
        self.assertEqual(bench.score(data)["ttfa"]["gate"], "pending")

    def test_whole_tokens(self):
        self.assertIn(bench.norm("Big-O"), bench.norm("BIG O."))
        self.assertNotIn(bench.norm("stack"), bench.norm("stacked"))
        self.assertIn(bench.norm("binary search"), bench.norm("Binary-search"))

    def test_null_cut(self):
        a = attempts()
        a[0]["cut_ms"] = None
        self.assertEqual(bench.score(rows(), a)["interruptions"]["gate"], "pending")

    def test_duplicate_attempt(self):
        with self.assertRaises(ValueError):
            bench.score(rows(), attempts() * 2)

    def test_no_double_count(self):
        data = rows()
        data[0].update(cut_ms=100, stale_frames=3)
        self.assertEqual(bench.score(data)["interruptions"]["known_stale_frames"], 3)
        with self.assertRaises(ValueError):
            bench.score(data, attempts())

    def test_legacy_complete(self):
        data = rows()
        data[0]["cut_ms"] = 100
        self.assertEqual(bench.score(data)["interruptions"]["gate"], "pass")


class NoiseTests(unittest.TestCase):
    def test_seed_snr_and_peak(self):
        rng = np.random.default_rng(7)
        x = rng.normal(size=16000) * 100
        x -= x.mean()
        n = rng.normal(size=4000) * 100
        a, i, snr = bench.mix_arrays(x, n, np.random.default_rng(42))
        b, j, _ = bench.mix_arrays(x, n, np.random.default_rng(42))
        self.assertEqual(i, j)
        self.assertAlmostEqual(snr, 10, places=8)
        np.testing.assert_array_equal(a, b)
        self.assertLessEqual(np.max(np.abs(a)), 30000)

    def test_silent_segment(self):
        with self.assertRaises(ValueError):
            bench.mix_arrays(np.arange(100), np.zeros(100), np.random.default_rng(42))

    def test_wav_validation(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "test.wav"
            with wave.open(str(p), "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", "NONE"))
                w.writeframes(np.arange(100, dtype="<i2").tobytes())
            with self.assertRaises(ValueError):
                bench.read(p)


if __name__ == "__main__":
    unittest.main()
