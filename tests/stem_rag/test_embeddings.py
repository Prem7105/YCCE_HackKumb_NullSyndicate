"""Phase 2 & 5 embedding asset, index integrity, and optional real-E5 checks.

Lexical retrieval never depends on these packages. Real intfloat/multilingual-e5-small
inference runs only when AAROH_E5_DIR points to a checksum-verified local snapshot
outside Git and numpy, onnxruntime, and tokenizers are installed.
"""

import importlib.util
import os
import socket
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from stem_rag import build_index, dense, lexical, retrieve, schema, warmup


def _req(query, language="en-IN", **changes):
    return {
        "v": 1, "query": query, "language": language, "domain_hint": None,
        "explicit_domain": None, "recent_concepts": [], "limit": 2, **changes,
    }


def _optional_e5_ready() -> tuple[bool, str]:
    missing = [m for m in ("numpy", "onnxruntime", "tokenizers") if not importlib.util.find_spec(m)]
    if missing:
        return False, f"optional packages unavailable: {', '.join(missing)}"
    e5_dir = os.getenv("AAROH_E5_DIR")
    if not e5_dir:
        return False, "AAROH_E5_DIR is not set"
    root = Path(e5_dir).expanduser()
    if not (root / "onnx" / "model.onnx").is_file() or not (root / "onnx" / "tokenizer.json").is_file():
        return False, "local onnx/model.onnx or onnx/tokenizer.json absent under AAROH_E5_DIR"
    return True, ""


class EmbeddingContractTests(unittest.TestCase):
    def test_pinned_model_metadata_and_prefixes(self):
        self.assertEqual(dense.REVISION, "614241f622f53c4eeff9890bdc4f31cfecc418b3")
        self.assertEqual(dense._MODEL, "ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665")
        self.assertEqual(dense._TOKENIZER, "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39")
        self.assertEqual(dense._WIDTH, 384)

        reviewed = schema.load_cards(include_ineligible=False)
        all_cards = schema.load_cards(include_ineligible=True)
        unreviewed_ids = {c["card_id"] for c in all_cards if not c["eligible"]}
        _, entries = lexical.corpus()
        indexed_ids = {e.card["card_id"] for e in entries}
        self.assertEqual(indexed_ids, {c["card_id"] for c in reviewed})
        self.assertFalse(indexed_ids & unreviewed_ids)

        for card in reviewed:
            text = dense.passage(card)
            self.assertTrue(text.startswith("passage: "))
            for lang in ("en-IN", "hi-IN", "mr-IN"):
                self.assertIn(card["sense_label"][lang], text)
                self.assertIn(card["definition"][lang], text)

    def test_corrupted_model_and_tokenizer_fail_checksum_and_keep_lexical(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            onnx_dir = root / "onnx"
            onnx_dir.mkdir()
            (onnx_dir / "tokenizer.json").write_bytes(b"corrupt-tokenizer")
            (onnx_dir / "model.onnx").write_bytes(b"corrupt-model")
            with self.assertRaisesRegex(ValueError, "checksum"):
                dense.Encoder(root)

            version = schema.corpus_version()
            dense.index_path(root, version).write_bytes(b"not-a-valid-npz")
            with (
                patch.dict(os.environ, AAROH_RAG_MODE="hybrid", AAROH_E5_DIR=tmp),
                patch.object(dense, "_index", None),
            ):
                self.assertEqual(warmup()["method"], "lexical")
                got = retrieve(_req("graph node"))
                with patch.dict(os.environ, AAROH_RAG_MODE="lexical"):
                    expected = retrieve(_req("graph node"))
                self.assertEqual(got, expected)
                self.assertEqual(got["method"], "lexical")

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "optional NumPy unavailable")
    def test_invalid_index_versions_shapes_dtypes_and_norms_rejected(self):
        import numpy as np

        cards = schema.load_cards()
        ids = tuple(c["card_id"] for c in cards)
        count = len(ids)
        unit = np.zeros((count, dense._WIDTH), dtype=np.float32)
        unit[:, 0] = 1.0

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = dense.index_path(root, schema.corpus_version())
            # Stale key / index version mismatch
            np.savez(path, key="aaroh-stale-version", ids=ids, vectors=unit)
            with self.assertRaisesRegex(ValueError, "Stale"):
                dense.read_vectors(path, ids)
            # Card ID order / corpus mismatch
            np.savez(path, key=path.stem, ids=tuple(reversed(ids)), vectors=unit)
            with self.assertRaisesRegex(ValueError, "Stale"):
                dense.read_vectors(path, ids)
            # Wrong embedding width
            np.savez(path, key=path.stem, ids=ids, vectors=np.ones((count, 128), dtype=np.float32))
            with self.assertRaisesRegex(ValueError, "format"):
                dense.read_vectors(path, ids)
            # Wrong dtype (float64 instead of float32)
            np.savez(path, key=path.stem, ids=ids, vectors=unit.astype(np.float64))
            with self.assertRaisesRegex(ValueError, "format"):
                dense.read_vectors(path, ids)
            # Non-unit norm
            bad_norm = unit.copy()
            bad_norm[0, 0] = 2.0
            np.savez(path, key=path.stem, ids=ids, vectors=bad_norm)
            with self.assertRaisesRegex(ValueError, "norms"):
                dense.read_vectors(path, ids)
            # Pickled object array rejected by allow_pickle=False
            np.savez(path, key=path.stem, ids=np.array(ids, dtype=object), vectors=unit)
            with self.assertRaises(ValueError):
                dense.read_vectors(path, ids)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "optional NumPy unavailable")
    def test_index_version_and_directory_switch_never_leak_stale_vectors(self):
        import numpy as np

        version, entries = lexical.corpus()
        ids = tuple(e.card["card_id"] for e in entries)
        vectors = np.eye(len(ids), dense._WIDTH, dtype=np.float32)

        with tempfile.TemporaryDirectory() as tmp_a, tempfile.TemporaryDirectory() as tmp_b:
            dir_a, dir_b = Path(tmp_a), Path(tmp_b)
            path_a = dense.index_path(dir_a, version)
            np.savez(path_a, key=path_a.stem, ids=ids, vectors=vectors)
            fake_index = dense._Index(dir_a.resolve(), version, ids, object(), vectors)
            with patch.object(dense, "_index", fake_index):
                with patch.dict(os.environ, AAROH_E5_DIR=tmp_b):
                    self.assertIsNone(dense.similarities("graph node", version))
                with patch.dict(os.environ, AAROH_E5_DIR=tmp_a):
                    self.assertIsNone(dense.similarities("graph node", "stem-v1-000000000000"))

    def test_build_index_fails_cleanly_without_e5_dir(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AAROH_E5_DIR", None)
            self.assertEqual(build_index.main(), 1)

    def test_real_e5_snapshot_smoke_when_staged(self):
        ready, reason = _optional_e5_ready()
        if not ready:
            self.skipTest(f"Real E5 validation skipped ({reason})")

        def deny(*args, **kwargs):
            raise AssertionError("network access during local E5 inference")

        with (
            patch.dict(os.environ, AAROH_RAG_MODE="hybrid"),
            patch.object(socket, "create_connection", side_effect=deny),
            patch.object(socket, "socket", side_effect=deny),
            patch.object(socket, "getaddrinfo", side_effect=deny),
            patch.object(dense, "_index", None),
        ):
            path = build_index.build(Path(os.environ["AAROH_E5_DIR"]))
            self.assertTrue(path.is_file())
            self.assertEqual(warmup()["method"], "hybrid")
            version, entries = lexical.corpus()
            scores = dense.similarities("FIFO queue exploring graph levels", version)
            self.assertIsNotNone(scores)
            self.assertEqual(set(scores), {e.card["card_id"] for e in entries})
            # Ensure concurrent offline calls stay consistent.
            queries = [_req("node", explicit_domain=d) for d in ("graph", "circuits", None)] * 4
            with ThreadPoolExecutor(max_workers=4) as pool:
                outputs = list(pool.map(retrieve, queries))
            self.assertEqual([o["status"] for o in outputs[:3]], ["resolved", "resolved", "clarify"])


if __name__ == "__main__":
    unittest.main()
