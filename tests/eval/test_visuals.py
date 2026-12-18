"""Synthetic trace-only QA; no live performance claims."""
import unittest
from evaluation.visual_sync import analyze


def event(kind, turn=7, clause=1, time=0, clock="browser-1"):
    return {"kind": kind, "session": "synthetic", "turn": turn, "clause": clause,
            "time_ms": time, "clock_id": clock}


class VisualTests(unittest.TestCase):
    def test_synced(self):
        r = analyze([event("visual.expected"), event("playback.start", time=100),
                     event("visual.paint", time=120)])
        self.assertEqual(r["signed_skew_ms"], [20])
        self.assertEqual(r["p95_absolute_ms"], 20)
        self.assertEqual(r["missing_expected"], [])

    def test_stale_after_interrupt(self):
        r = analyze([event("playback.start"), event("vad.speech_start", turn=8),
                     event("visual.paint", time=12), event("playback.start", turn=8, time=40),
                     event("visual.paint", turn=8, time=55)])
        self.assertEqual(r["stale_paints"], 1)
        self.assertEqual(r["signed_skew_ms"], [15])

    def test_cut(self):
        r = analyze([event("playback.start"), event("playback.cut"),
                     event("visual.paint")])
        self.assertEqual(r["stale_paints"], 1)

    def test_duplicate(self):
        r = analyze([event("playback.start"), event("visual.paint", time=10),
                     event("visual.paint", time=30)])
        self.assertEqual(r["valid_samples"], 1)
        self.assertEqual(r["duplicate_paints"], 1)

    def test_missing(self):
        r = analyze([event("visual.expected"), event("playback.start")])
        self.assertEqual(len(r["missing_expected"]), 1)
        self.assertIsNone(r["p95_absolute_ms"])

    def test_different_clock(self):
        r = analyze([event("playback.start"), event("visual.paint", clock="server")])
        self.assertEqual(r["unknown_clock_comparisons"], 1)
        self.assertEqual(r["valid_samples"], 0)

    def test_early(self):
        r = analyze([event("visual.paint"), event("playback.start")])
        self.assertEqual(r["paint_before_start"], 1)

    def test_negative_calibrated_skew(self):
        r = analyze([event("playback.start", time=100), event("visual.paint", time=90)])
        self.assertEqual(r["signed_skew_ms"], [-10])
        self.assertEqual(r["p50_absolute_ms"], 10)

    def test_complete(self):
        r = analyze([event("playback.start"), event("playback.complete"), event("visual.paint")])
        self.assertEqual(r["stale_paints"], 1)


if __name__ == "__main__":
    unittest.main()

class SceneOracleTests(unittest.TestCase):
    def test_known_midpoint(self):
        from evaluation.scene_oracle import midpoint
        self.assertEqual(midpoint([2, 5, 8, 12, 16, 23, 38], 0, 6), (3, 12))

    def test_absent_target(self):
        from evaluation.scene_oracle import search
        self.assertIsNone(search([1, 3, 5], 4))

    def test_duplicates(self):
        from evaluation.scene_oracle import search
        data = [1, 2, 2, 2, 5]
        self.assertEqual(data[search(data, 2)], 2)

    def test_single(self):
        from evaluation.scene_oracle import midpoint
        self.assertEqual(midpoint([4], 0, 0), (0, 4))

    def test_malformed(self):
        from evaluation.scene_oracle import midpoint
        for values, low, high in [([2, 1], 0, 1), ([1], -1, 0), ([1], 0, 1), ([], 0, 0)]:
            with self.assertRaises(ValueError):
                midpoint(values, low, high)

    def test_old_clause(self):
        r = analyze([event("playback.start", clause=1), event("playback.start", clause=2),
                     event("visual.paint", clause=1, time=12)])
        self.assertEqual(r["stale_paints"], 1)
