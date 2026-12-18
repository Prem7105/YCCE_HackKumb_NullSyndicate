"""Prepare and audit private ED-02 recordings. Never produces human recordings."""
import argparse
import hashlib
import json
from pathlib import Path
import wave

import numpy as np

import bench


def wav_metadata(path):
    path = Path(path)
    samples = bench.read(path)  # validates mono signed PCM16 16 kHz and non-silence
    with wave.open(str(path), "rb") as source:
        raw = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
    return {
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "bytes": path.stat().st_size,
        "duration_s": len(samples) / 16000,
        "clipped_samples": int(np.count_nonzero((raw == -32768) | (raw == 32767))),
    }


def required_text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing {label}; fill this from actual speaker consent and metadata.")
    return value.strip()


def prepare(root, metadata, output):
    """Verify consent/inputs, mix only into a fresh directory, emit private manifest."""
    root, output = Path(root).resolve(), Path(output).resolve()
    if output.exists():
        raise FileExistsError("Manifest output already exists; use a new path.")
    if (root / "mixed").exists():
        raise FileExistsError("Mixed directory already exists; use a fresh dataset root.")
    if not isinstance(metadata, dict) or not isinstance(metadata.get("clips"), list):
        raise ValueError("Expected manifest template object with clips.")
    clips = metadata["clips"]
    ids = [c.get("id") for c in clips]
    if len(ids) != 20 or set(ids) != bench.IDS:
        raise ValueError("Require 20 unique clip IDs matching suite.tsv.")
    by_id = {c["id"]: c for c in clips}
    noise_scope = required_text(metadata.get("noise", {}).get("consent_scope"), "noise consent scope/rights")
    noise_meta = wav_metadata(root / "noise.wav")
    if noise_meta["clipped_samples"]:
        raise ValueError("Noise recording contains clipped samples; re-record.")
    manifest = {
        "schema_version": 1,
        "candidate_sha": metadata.get("candidate_sha"),
        "seed": bench.SEED, "snr_db": 10, "sample_rate_hz": 16000,
        "channels": 1, "format": "PCM16", "measurement_source": None,
        "noise": {"path": "noise.wav", "consent_scope": noise_scope, **noise_meta},
        "clips": [],
        "limitations": "SNR from whole-clip mixing before quantization; no live provider measurements."
    }
    for q in bench.suite:
        cid = q["id"]
        c = by_id[cid]
        if c.get("lang") != q["lang"] or c.get("split") != "evaluation":
            raise ValueError(f"{cid}: language/split mismatch.")
        speaker = required_text(c.get("speaker_id"), f"{cid} pseudonymous speaker ID")
        consent = required_text(c.get("consent_scope"), f"{cid} consent scope")
        clean_path = f"clean/{cid}.wav"
        clean_meta = wav_metadata(root / clean_path)
        if clean_meta["clipped_samples"]:
            raise ValueError(f"{cid}: clipped recording; re-record.")
        manifest["clips"].append({
            "id": cid, "lang": q["lang"], "topic": q["topic"],
            "speaker_id": speaker, "split": "evaluation", "consent_scope": consent,
            "clean_path": clean_path, "mixed_path": f"mixed/{cid}.wav",
            "clean_sha256": clean_meta["sha256"], "clean_bytes": clean_meta["bytes"],
            "duration_s": clean_meta["duration_s"], "clean_clipped_samples": clean_meta["clipped_samples"],
            "condition_order": ["off", "on"] if int(cid) % 2 else ["on", "off"],
        })
    # Reuse the reviewed mixer, not a new method that changes the official suite.
    bench.mix(root / "clean", root / "noise.wav", root / "mixed")
    rng = np.random.default_rng(bench.SEED)
    noise = bench.read(root / "noise.wav")
    for clip in manifest["clips"]:
        mixed = root / clip["mixed_path"]
        meta = wav_metadata(mixed)
        if meta["duration_s"] != clip["duration_s"]:
            raise ValueError(f"{clip['id']}: mixed duration changed.")
        expected, offset, snr = bench.mix_arrays(bench.read(root / clip["clean_path"]), noise, rng)
        with wave.open(str(mixed), "rb") as stream:
            actual = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
        if not np.array_equal(expected, actual) or meta["clipped_samples"]:
            raise ValueError(f"{clip['id']}: mixed audio failed deterministic verification.")
        clip.update(mixed_sha256=meta["sha256"], mixed_bytes=meta["bytes"],
                    mixed_clipped_samples=meta["clipped_samples"],
                    noise_offset_samples=offset, pre_quantization_snr_db=snr)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path, help="Private directory containing clean/ and noise.wav")
    p.add_argument("--metadata", required=True, type=Path, help="Completed private copy of manifest template")
    p.add_argument("--output", required=True, type=Path, help="New private manifest file (never committed)")
    args = p.parse_args()
    metadata = json.loads(args.metadata.read_text(encoding="utf-8-sig"))
    report = prepare(args.root, metadata, args.output)
    print(f"Verified {len(report['clips'])} mixed clips; private manifest written to {args.output}.")
    print("Recording rights are user-attested, not independently verified. No live metrics measured.")


if __name__ == "__main__":
    main()
