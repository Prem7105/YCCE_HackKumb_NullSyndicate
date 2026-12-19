"""Frozen one-pass audit. Use the saved predictions for any further analysis."""
import argparse
import csv
import hashlib
from pathlib import Path
from types import SimpleNamespace

from .evaluation import EXPECTED, prepare, baseline

FILES = {
    "classifier.py": "c4eef8ba9b0ae7a07940da0a2c2cb312ead29dec6dd3edef046a3fb9dbdacb7a",
    "patterns.py": "e7dd5bc34984dd9372791fcb5db6e4a830069f05f39008aaf8873f51a37b6722",
    "vocabulary.py": "8699b0b8d003280a7ffec5e30bde5871638b6aca0f00e8296482213aef4d4c22",
    "redirects.py": "58551440d58c71be9c0fd5b83eee478f2082914a3528cc748ee1fbb550bb43d0",
    "fresh.tsv": "70fafe6341520ed7e0e59e3fc1148c086b14f663168c8a8c35fd39f4a64a6007"
}
ROOT = Path(__file__).parent


def verify():
    for name, expected in FILES.items():
        data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Frozen input changed: {name}")


def capture(output):
    verify()
    from .classifier import decide
    with (ROOT / "fresh.tsv").open(encoding="utf8") as source:
        rows = [SimpleNamespace(**r) for r in csv.DictReader(source, delimiter="\t")]
    with output.open("x", encoding="utf8", newline="") as target:
        writer = csv.writer(target, delimiter="\t", lineterminator="\n")
        writer.writerow(["id", "language", "group", "expected", "baseline", "v2", "part_ok"])
        for i, row in enumerate(rows, 1):
            expected = "ALLOW" if row.group == "asr" else EXPECTED[row.group]
            old = baseline(*prepare(row))
            new = decide(*prepare(row))
            ok = row.group != "mixed" or row.stem_part == new.stem_part
            writer.writerow([i, row.language, row.group, expected, old, new.decision, int(ok)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, help="New TSV path. Never overwrites recorded predictions.")
    capture(parser.parse_args().output)
