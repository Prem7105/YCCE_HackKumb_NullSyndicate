"""Synthetic fixtures only; validates preparation, not real speech performance."""
import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
import wave

import numpy as np

from evaluation.dataset import prepare, wav_metadata
import bench


def write_wav(path, data, rate=16000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", "NONE"))
        f.writeframes(np.asarray(data, dtype="<i2").tobytes())


class DatasetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        rng = np.random.default_rng(1)
        write_wav(self.root / "noise.wav", rng.integers(-2000, 2000, 4000))
        for q in bench.suite:
            write_wav(self.root / "clean" / (q["id"] + ".wav"),
                      rng.integers(-5000, 5000, 1600))
        self.metadata = {"noise": {"consent_scope": "synthetic test fixture only"},
                         "clips": [{"id": q["id"], "lang": q["lang"], "split": "evaluation",
                                    "speaker_id": "synthetic", "consent_scope": "synthetic test fixture only"}
                                   for q in bench.suite]}
        self.output = self.root / "manifest.json"

    def build(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return prepare(self.root, self.metadata, self.output)

    def test_full_private_manifest(self):
        report = self.build()
        self.assertEqual(len(report["clips"]), 20)
        self.assertEqual(report["seed"], 42)
        for clip in report["clips"]:
            self.assertAlmostEqual(clip["pre_quantization_snr_db"], 10)
            self.assertEqual(clip["mixed_clipped_samples"], 0)
            self.assertEqual(len(clip["clean_sha256"]), 64)
            self.assertEqual(clip["mixed_sha256"], wav_metadata(self.root / clip["mixed_path"])["sha256"])
        self.assertEqual(json.loads(self.output.read_text()), report)

    def test_missing_recording(self):
        (self.root / "clean/03.wav").unlink()
        with self.assertRaises(FileNotFoundError):
            self.build()
        self.assertFalse((self.root / "mixed").exists())

    def test_missing_consent(self):
        self.metadata["clips"][2]["consent_scope"] = None
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.output.exists())

    def test_language_mismatch(self):
        self.metadata["clips"][0]["lang"] = "mr"
        with self.assertRaises(ValueError):
            self.build()

    def test_invalid_rate(self):
        write_wav(self.root / "clean/01.wav", np.arange(100), rate=8000)
        with self.assertRaises(ValueError):
            self.build()

    def test_clipping(self):
        write_wav(self.root / "clean/01.wav", np.array([-32768, 32767] * 40))
        with self.assertRaises(ValueError):
            self.build()

    def test_no_overwrite(self):
        self.build()
        with self.assertRaises(FileExistsError):
            self.build()


if __name__ == "__main__":
    unittest.main()
