"""CLI for redacted trial records. Not a live audio benchmark."""
import argparse
import json
from pathlib import Path
from .scorer import score_trials, identity


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def load_calibration(path):
    rows = read_json(path)
    if not isinstance(rows, list):
        raise ValueError("calibration must be a JSON array")
    result = {}
    for row in rows:
        key = identity(row)
        if key is None or key in result:
            raise ValueError("missing or duplicate calibration identity")
        result[key] = row
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", nargs="?", type=Path)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--calibration", type=Path, help="private, independently reviewed calibration manifest")
    args = parser.parse_args()
    if args.self_test == (args.trials is not None):
        parser.error("choose exactly one of --self-test or a trials file")
    try:
        if args.self_test and args.calibration:
            parser.error("--self-test cannot use a physical calibration manifest")
        calibration = load_calibration(args.calibration) if args.calibration else None
        report = score_trials(read_json(Path(__file__).with_name("trials.example.json") if args.self_test else args.trials), calibration=calibration)
        if args.self_test:
            m = report["by_source"]["synthetic"]
            assert m["detection_ms"]["samples_ms"] == [64, 72]
            assert m["false_accepts"] == 1 and m["acoustic_cutoff"]["n"] == 0
            assert m["software_cut_ms"]["n"] == 0
        data = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        if args.output:
            args.output.write_text(data+"\n", encoding="utf-8")
        else:
            print(data)
        return 2 if report["excluded_count"] else 0
    except (OSError, ValueError, KeyError, AssertionError) as exc:
        parser.exit(2, f"scoring failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
