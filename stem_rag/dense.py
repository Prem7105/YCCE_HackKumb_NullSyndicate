"""Opt-in local intfloat/multilingual-e5-small, using NumPy, tokenizers and ONNX Runtime.

AAROH_E5_DIR points to an external snapshot containing onnx/model.onnx and
onnx/tokenizer.json. Only build_index writes vectors. No Hub or model code loader.
"""

import hashlib
import os
import threading
from dataclasses import dataclass
from pathlib import Path

# LFS SHA-256 values for the two files at this immutable upstream revision.
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
_MODEL = "ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665"
_TOKENIZER = "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"
_PREPROCESSING = "e5-v1-label-definition-3locales-512"
_WIDTH = 384


def index_path(directory: Path, version: str) -> Path:
    key = hashlib.sha256(f"{REVISION}:{version}:{_PREPROCESSING}".encode()).hexdigest()
    return directory / f"aaroh-{key}.npz"


def passage(card: dict) -> str:
    parts = [card["sense_label"][lang] + " " + card["definition"][lang]
             for lang in ("en-IN", "hi-IN", "mr-IN")]
    return "passage: " + " ".join(parts)


def _pool(hidden, mask):
    import numpy as np

    counts = mask.sum(axis=1, keepdims=True)
    if (counts <= 0).any():
        raise ValueError("Empty E5 token sequence")
    sums = np.where(mask[:, :, None].astype(bool), hidden, 0).sum(axis=1)
    means = sums / counts
    norms = np.linalg.norm(means, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or (norms <= 0).any():
        raise ValueError("Invalid E5 embedding")
    return (means / norms).astype(np.float32)


class Encoder:
    def __init__(self, directory: Path):
        model = directory / "onnx" / "model.onnx"
        tokenizer = directory / "onnx" / "tokenizer.json"
        for path, digest in ((tokenizer, _TOKENIZER), (model, _MODEL)):
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError("E5 snapshot checksum mismatch")

        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(tokenizer))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("<pad>"), pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        self.model = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])

    def encode(self, texts: list[str]):
        import numpy as np

        tokens = self.tokenizer.encode_batch(texts)
        inputs = {
            "input_ids": np.asarray([t.ids for t in tokens], dtype=np.int64),
            "attention_mask": np.asarray([t.attention_mask for t in tokens], dtype=np.int64),
            "token_type_ids": np.asarray([t.type_ids for t in tokens], dtype=np.int64),
        }
        feed = {item.name: inputs[item.name] for item in self.model.get_inputs()}
        hidden = self.model.run(None, feed)[0]
        return _pool(hidden, inputs["attention_mask"])


def read_vectors(path: Path, ids: tuple[str, ...]):
    import numpy as np

    with np.load(path, allow_pickle=False) as data:
        if data["key"].item() != path.stem or data["ids"].tolist() != list(ids):
            raise ValueError("Stale E5 index")
        vectors = data["vectors"]
    if vectors.shape != (len(ids), _WIDTH) or vectors.dtype != np.float32:
        raise ValueError("Wrong E5 vector format")
    if not np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-5):
        raise ValueError("Invalid E5 vector norms")
    vectors.setflags(write=False)
    return vectors


@dataclass(frozen=True)
class _Index:
    directory: Path
    version: str
    ids: tuple[str, ...]
    encoder: Encoder
    vectors: object


_index: _Index | None = None
_loading = threading.Lock()


def _asset_directory() -> Path | None:
    value = os.getenv("AAROH_E5_DIR")
    if value:
        try:
            return Path(value).expanduser().resolve()
        except (OSError, ValueError, RuntimeError):
            return None
    return None


def warmup(version: str, entries: tuple) -> bool:
    """Publish only a complete snapshot. Queries never wait on this lock."""
    global _index
    directory = _asset_directory()
    if not directory:
        return False
    with _loading:
        if _index and (_index.version, _index.directory) == (version, directory):
            return True
        try:
            root = directory
            path = index_path(root, version)
            if not path.is_file():
                return False
            ids = tuple(entry.card["card_id"] for entry in entries)
            vectors = read_vectors(path, ids)
            encoder = Encoder(root)
        except Exception:
            # Optional native runtimes have their own import and asset errors.
            # A failure is reported as lexical, never as a successful warmup.
            return False
        _index = _Index(directory, version, ids, encoder, vectors)
        return True


def similarities(query: str, version: str) -> dict[str, float] | None:
    index = _index
    if not index or index.version != version or index.directory != _asset_directory():
        return None
    try:
        import numpy as np

        vector = index.encoder.encode(["query: " + query])[0]
        scores = np.dot(index.vectors, vector)
        if np.isfinite(scores).all():
            return dict(zip(index.ids, scores.tolist(), strict=True))
    except Exception:
        # A native inference failure affects this call only.
        return None
    return None
