"""Build the optional external passage index with python -m stem_rag.build_index."""

import os
import sys
import tempfile
from pathlib import Path

from . import dense, lexical


def build(directory: Path) -> Path:
    directory = directory.resolve(strict=True)
    if any((parent / ".git").exists() for parent in (directory, *directory.parents)):
        raise ValueError("AAROH_E5_DIR must be outside Git")
    version, entries = lexical.corpus()
    path = dense.index_path(directory, version)
    ids = tuple(entry.card["card_id"] for entry in entries)
    if path.is_file():
        try:
            dense.read_vectors(path, ids)
            return path
        except Exception:
            # Rebuild a damaged file only on this explicit offline command.
            pass

    import numpy as np

    encoder = dense.Encoder(directory)
    texts = [dense.passage(entry.card) for entry in entries]
    vectors = np.vstack([encoder.encode(texts[i:i + 8]) for i in range(0, len(texts), 8)])
    with tempfile.TemporaryDirectory(dir=directory) as staging:
        temporary = Path(staging) / path.name
        np.savez(temporary, key=path.stem, ids=ids, vectors=vectors)
        dense.read_vectors(temporary, ids)
        temporary.replace(path)
    return path


def main() -> int:
    directory = os.getenv("AAROH_E5_DIR")
    if not directory:
        print("Set AAROH_E5_DIR to the local E5 snapshot outside Git.", file=sys.stderr)
        return 1
    try:
        path = build(Path(directory))
    except Exception as exc:
        print(f"Cannot build the local E5 index ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1
    print(f"Ready: {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
