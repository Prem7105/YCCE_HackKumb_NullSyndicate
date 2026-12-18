# Aaroh ED-02 | Classroom Speaker Verification & Noise Suppression Research

Isolated, local-only ML research experiments under `experiments/classroom_audio/` for Aaroh ED-02:
- **Phase 1:** Shadow-mode ECAPA-TDNN speaker verification (`speaker/`)
- **Phase 2:** Offline paired noise suppression & ECAPA impact benchmarking (`enhancement/`)

**Not integrated into the production speech pipeline; performs no production gating or user authorization.**

## Guided microphone check

Run from the repository root with the existing ML environment and cached weights.

```powershell
& ..\aaroh-ml-venv\Scripts\python.exe -B experiments\classroom_audio\speaker_lab.py
```

Open [the speaker check](http://127.0.0.1:8103/) in Chrome. Keep this tab in front.
The lab binds to loopback, disables model downloads and chooses CUDA when available.
The default cache is `..\aaroh-ml-cache\speechbrain`. Set `AAROH_SPEAKER_CACHE_DIR`
to use another approved cache outside Git.

1. Use a quiet room and the default microphone. The enrolling adult must explicitly
   opt in. A second consenting adult can opt in separately. Exclude anyone else
   from earshot. Choose **Start guided check** and allow microphone access.
2. Read each sentence at **Speak now**. Three clean, consistent four-second
   enrollment captures produce one temporary template. Failed segments are retried
   up to twice. Fresh prompts cover near speech, three short commands, distance
   and noise. Optional prompts cover the other adult speaking alone nearby and
   farther away, then both speaking together. The overlap flag comes from that
   prompt. It does not demonstrate automatic separation.
3. Skip any unavailable check during its countdown. Mark incorrect prompts by
   unchecking them before exporting the redacted JSON outside Git. The report
   preserves excluded attempts, the 22-field trial inside each check, and
   unmeasured playback fields as null. Use only included attempts for counts.
   The browser displays cosine scores locally and omits them from exports.
4. **Stop & delete enrollment** releases the mic and removes the temporary template
   or draft. Completion does the same. A disconnected tab loses its enrollment
   when the loopback stream closes. A two-minute inactivity timeout is the backstop.
   Stop the service with Ctrl+C. Neither the browser nor the service saves recordings.

The check uses 16 kHz mono samples. Active duration is an energy estimate, including
possible noise. Model time measures ECAPA inference. Total time runs from requesting
the clip through receipt of the local result, including collection and preprocessing
but excluding the countdown and model startup. RAM is the current Python working
set and GPU memory is peak allocated PyTorch CUDA tensors for the check. Uncertain
and insufficient-speech decisions count as abstentions. A single enrolled adult and
at most one other speaker give descriptive counts only. FAR and FRR remain null.
Neither the placeholder thresholds nor these trial results authorize users.

## 1. Architecture

```text
experiments/classroom_audio/
├── speaker/
│   ├── __init__.py       # Public exports (lazy ML imports only)
│   ├── _math.py          # Dependency-free finite float vector & percentile math
│   ├── extractor.py      # Lazy ECAPA-TDNN adapter + 16 kHz mono preprocessing
│   ├── enrollment.py     # Opt-in adult RAM-only temporary template lifecycle
│   ├── verification.py   # Shadow-mode cosine verifier + abstention/overlap rules
│   ├── calibration.py    # Leakage-free speaker split validator & threshold calibrator
│   ├── metrics.py        # FAR/FRR/abstention/coverage/latency & guarded EER metrics
│   └── trials.py         # Member-5-compatible 22-field redacted trial exporter
├── enhancement/
│   ├── __init__.py       # Public enhancement exports (lazy ML/DSP imports only)
│   ├── adapters.py       # Baseline, RNNoise (48 kHz + soxr), MetricGAN+ (16 kHz), DeepFilterNet stub
│   ├── metrics.py        # FFT/stdlib xcorr lag alignment, SNR, SI-SDR, speech distortion, RTF
│   ├── noise.py          # Deterministic classroom noise synthesis & exact-SNR mixing
│   └── benchmark.py      # Paired enhancement matrix + disjoint ECAPA verification impact
├── tests/
│   ├── test_speaker.py     # Phase 1 deterministic offline unit tests (14 tests)
│   └── test_enhancement.py # Phase 2 deterministic offline unit tests (6 tests)
├── smoke_ecapa.py              # Real ECAPA GPU/CPU smoke check using public samples
├── benchmark_denoise.py        # Real paired denoise + ECAPA impact runner (public samples)
├── requirements-speaker.txt
├── requirements-enhancement.txt
└── README.md
```

Optional ML libraries (`torch`, `torchaudio`, `speechbrain`, `numpy`) are imported lazily inside `ECAPAEmbeddingExtractor.ensure_loaded()`. Importing `speaker` or running `tests/test_speaker.py` requires only Python standard library.

## 2. Selected Model, Revision & License

- **Model:** [`speechbrain/spkrec-ecapa-voxceleb`](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb)
- **Pinned Immutable Revision:** `0f99f2d0ebe89ac095bcc5903c4dd8f72b367286`
- **License:** `Apache-2.0`
- **Native Audio Format:** `16000` Hz, mono (`hyperparams.yaml`: 80-bin `Fbank`, sentence-level mean normalization, `ECAPA_TDNN` `lin_neurons: 192`).
- **Verified Embedding Dimension:** `192` (empirically discovered at model warmup from `encode_batch` output shape rather than hardcoded).

## 3. Verified Environment & Dependency Versions

Tested in an isolated external virtual environment (`..\aaroh-ml-venv`, Python `3.11.18`, Windows x64) on an **NVIDIA GeForce RTX 4050 Laptop GPU** (Driver `581.86`, CUDA `13.0` driver):

- `torch==2.8.0+cu126` (`torchaudio==2.8.0+cu126`) — pinned `<2.9` because `speechbrain==1.1.2` invokes `torchaudio.list_audio_backends()`, which `torchaudio>=2.9` removes.
- `speechbrain==1.1.2` (`LocalStrategy.COPY` + `FetchConfig(revision=...)` used on Windows to avoid symlink privilege errors).
- `huggingface_hub==2.8.0`, `HyperPyYAML==1.2.3`, `soundfile==0.14.0`, `numpy==2.4.6`, `scipy==1.17.1`, `pytest==9.2.0`.

## 4. Environment Setup & Run Commands

Keep the virtual environment, pip cache, and Hugging Face / SpeechBrain weights strictly outside the repository:

```powershell
# 1. Create external Python 3.11 venv (example path outside repo)
py -3.11 -m venv ..\aaroh-ml-venv
$py = Resolve-Path ..\aaroh-ml-venv\Scripts\python.exe

# 2. Install CUDA 12.6 PyTorch (or --index-url https://download.pytorch.org/whl/cpu for CPU-only)
& $py -m pip install torch==2.8.0 torchaudio==2.8.0 --index-url https://download.pytorch.org/whl/cu126
& $py -m pip install -r experiments\classroom_audio\requirements-speaker.txt
& $py -m pip check

# 3. Deterministic offline self-test (no model download, no GPU, no ML deps required)
$env:PYTHONDONTWRITEBYTECODE = "1"
& $py -B -m unittest discover -s experiments\classroom_audio\tests -v
& $py -B -m pytest -p no:cacheprovider experiments\classroom_audio\tests -v

# 4. Real ECAPA-TDNN smoke test (caches kept strictly outside Git)
$env:AAROH_SPEAKER_CACHE_DIR = (Resolve-Path ..).Path + "\aaroh-ml-cache\speechbrain"
$env:HF_HOME = (Resolve-Path ..).Path + "\aaroh-ml-cache\hf"
& $py -B experiments\classroom_audio\smoke_ecapa.py --device cuda
& $py -B experiments\classroom_audio\smoke_ecapa.py --device cpu --local-files-only --skip-download

# 5. Phase 2 enhancement install & paired benchmark (keeps ECAPA stack intact)
& $py -m pip install -r experiments\classroom_audio\requirements-enhancement.txt
& $py -m pip check
& $py -B experiments\classroom_audio\benchmark_denoise.py --device cuda --compare-metricgan-cpu
```

## 5. Enrollment, Verification & Calibration

- **Enrollment (`enrollment.py`):** Requires explicit `consent_granted=True` and `adult_confirmed=True`. Validates audio duration, active speech duration, RMS, clipping, finiteness, and embedding dimension; checks pairwise cosine consistency across accepted segments; computes one L2-normalized centroid template in RAM and immediately wipes individual segment vectors. Repeated enrollment requires either explicit overwrite (`allow_reenroll=True`, atomically replacing the prior template) or raises/denies overwrite (`allow_reenroll=False`).
- **Verification (`verification.py`):** Computes unit-norm cosine similarity `dot(A, B) / (norm(A) * norm(B))` across five explicit states: `target`, `other`, `uncertain` (abstention band `reject_threshold <= sim < accept_threshold`), `insufficient_speech` (e.g., 64 ms / `< min_speech_duration_s`), and `model_unavailable`. Short commands (`< short_command_duration_s`) apply a conservative acceptance margin (`+short_command_accept_margin`). Flagged overlapping speech (`overlap_detected=True`) is never auto-accepted (`accepted=False`) because ECAPA-TDNN computes a single mixed utterance embedding and does not perform source separation.
- **Calibration (`calibration.py`):** `validate_speaker_splits` enforces strictly disjoint speaker IDs between calibration and held-out evaluation splits, disjoint segment IDs across enrollment and test, and dedicated held-out enrollment clips. Default thresholds (`accept=0.45`, `reject=0.25`) carry `calibrated=False`; `calibrate_thresholds` refuses to mark thresholds calibrated when speaker or trial counts are insufficient.

## 6. Privacy & Deletion Behavior

- `resolve_cache_dir` rejects any cache directory inside a `.git` working tree.
- `TemporaryEnrollmentStore` keeps templates strictly in RAM (`__repr__` redacts vector values) and overwrites buffers with `0.0` on `delete_template`, `reset_enrollment`, `cleanup_session`, `on_disconnect`, and `on_stop`.
- `trials.py` outputs the exact 22-field `fixtures/trials.json` schema (`v=1`), preserves `null` for unmeasured playback/acoustic fields, separates `rejected_packets` from `stale_rendered_samples`, and blocks export of embeddings, raw audio, names, or identity-linked scores.

## 7. Test Methodology & Actual Model Status

- **Synthetic self-tests (`tests/test_speaker.py`):** 14 deterministic unit tests covering identical/different/orthogonal embeddings, boundary & abstention rules, short-command margin, zero-norm/NaN/Inf/dimension errors, empty/silent/64ms/clipped inputs, inconsistent/poor enrollment, missing model fallback, repeated enrollment, RAM zeroization, session isolation, overlap rejection, split leakage enforcement, metric denominators, missing measurements, and redacted trial schema.
- **Real ECAPA-TDNN smoke test (`smoke_ecapa.py`, separate from synthetic tests):** Verified `speechbrain/spkrec-ecapa-voxceleb` (`0f99f2d0ebe89ac095bcc5903c4dd8f72b367286`) on public Apache-2.0 SpeechBrain audio (`spk1_snt1.wav` enrolled vs `spk1_snt2.wav` same-speaker and `spk2_snt1.wav` other-speaker):
  - **Embedding dimension verified:** `192`
  - **RTX 4050 CUDA (`cuda:0`):** cached cold-start `1142.2 ms`; warm inference `35.9 ms` (same) / `37.9 ms` (other), `p50=36.9 ms`; same-speaker cosine `0.7295` (`target`), other-speaker cosine `0.0761` (`other`).
  - **CPU (`cpu`):** cached cold-start `1270.4 ms`; warm inference `1187.5 ms` (same) / `833.1 ms` (other), `p50=1179.5 ms`; same-speaker cosine `0.7295`, other-speaker cosine `0.0762`.
  - **EER status:** `unavailable_insufficient_samples` (`1` genuine, `1` impostor public smoke pair — real multi-speaker classroom EER remains unmeasured pending consented adult evaluation data).

## 8. Known Limitations & Architectural Notes

1. **Why a backend speaker verification decision cannot undo an already accepted browser-side playback interruption:**
   In `static/audio.js`, when `AudioWorkletProcessor.process` accepts a speech onset (`applyDecision('start') -> startSpeech`), it **synchronously on the browser render thread** calls `cancelPlayback()` (clearing the queued tutor PCM buffer via `clearQueue()`), emits `playback.cut`, increments `this.turn`, emits `speech_start`, and immediately begins transmitting `mic` PCM frames over WebSocket. By the time a backend worker receives audio frames and computes an ECAPA embedding, local tutor playback has already been purged and bystander mic audio has already left the browser.
2. **Future feasibility of speaker-conditioned VAD (Phase 2+):**
   A production automatic classroom gate would require running speaker-conditioned VAD (or streaming speaker scoring) in a dedicated browser/local worker separate from both the audio render callback and `static/vad-worker.js` (Silero ONNX), paired with a **bounded local candidate audio buffer** (e.g., capped pre-roll/onset hold window) that delays `cancelPlayback()` and `mic` emission until the target score clears an empirically calibrated threshold—falling back cleanly on timeout/uncertainty to manual hold-to-talk rather than auto-accepting. Feature normalization must match enrollment exactly. Even then, single-mic overlapping speakers cannot be separated by ECAPA-TDNN alone and require separate target-speech extraction research (e.g., WeSep) before any multi-talker barge-in claim.
3. **Current Phase 1 limits:** Default thresholds are uncalibrated placeholders; CPU warm inference (~0.8–1.4 s) exceeds real-time barge-in budgets (<300 ms); short utterances (<0.5 s, including 64 ms VAD windows) lack reliable speaker identity; no noisy Hindi/Marathi classroom evaluation corpus has been collected yet.

---

## 9. Phase 2 — Offline AI Noise Suppression & Benchmarking

### 9.1 Candidate Model Selection & Compatibility

| Candidate | Source & Revision | License | Native Rate & Framing | Algorithmic Latency | ECAPA Venv Compatibility & Selection |
|---|---|---|---|---|---|
| **RNNoise (Selected Primary)** | `pyrnnoise==0.4.6` (`xiph/rnnoise` C core + `soxr==1.2.0` 16↔48 kHz HQ resampling) | `Apache-2.0` (`pyrnnoise`) / `BSD-3-Clause` (`xiph/rnnoise`) | `48000` Hz, `480` samples/frame (`10 ms` step) | `20.0 ms` (`320` samples @ 16 kHz, verified by xcorr) | **Compatible & Installed** alongside `torch==2.8.0+cu126` & `speechbrain==1.1.2`. CPU-only C library; `RTF = 0.079` (~12.6× faster than real time). |
| **MetricGAN+ (Offline Comparator)** | `speechbrain/metricgan-plus-voicebank` (`a196ce26b3bdace6fa1d819017584bdbcce462a8`) | `Apache-2.0` | `16000` Hz, `512`-pt STFT (`32 ms` win, `16 ms` hop), full-utterance BiLSTM | Non-causal full-utterance (`0` sample xcorr lag offline, unsuitable for streaming) | **Compatible & Installed** in ECAPA venv. Offline-only comparator: applies `normalize_wavs=True` peak scaling (`5.3–5.9×` gain), hurts SI-SDR (`-4.49 dB`) & degrades ECAPA speaker similarity. |
| **DeepFilterNet** | `deepfilternet==0.5.6` / `deepfilterlib==0.5.6` | `MIT` | `48000` Hz (`10 ms` hop, `~20–32 ms` lookahead) | `~20–32 ms` | **Excluded from shared ECAPA venv (Explicit `unavailable`)**: pins `numpy<2.0` & `packaging<24.0`, conflicting with `numpy==2.4.6` & `packaging==26.4`. Requires its own separate venv if evaluated later. |

### 9.2 Paired Benchmark Results (Public SpeechBrain ASR Clips, Seed `42`)

Measured across `3` clean target utterances (`spk1_snt3..5.wav`, avg `2.63 s` @ `16 kHz` mono) × `5` classroom noise types (`fan`, `keyboard`, `impulse_clapping`, `background`, `competing_speech` from `spk2_snt1.wav`) × `4` SNRs (`0, 5, 10, 20 dB`, `60` noisy clips + `3` clean clips per adapter):

| Adapter (Device) | Clean SI-SDR (dB) / Distortion | Noisy Aligned ΔSNR (dB) | Noisy ΔSI-SDR (dB) | ΔSI-SDR @ `0 / 5 / 10 / 20` dB | Xcorr Lag | Mean Proc / Inf (ms) | Mean RTF | Peak Mem (MB) | Clipped Samples |
|---|---|---|---|---|---|---|---|---|---|
| `baseline_passthrough` (CPU) | `100.0` / `0.000` | `+0.00` | `+0.00` | `0.00 / 0.00 / 0.00 / 0.00` | `0` (`0.0 ms`) | `7.26` / `0.00` | `0.0028` | `0.00` | `0` |
| `rnnoise` (CPU, `soxr` HQ) | `18.85` / `0.120` | **`+4.12`** | **`+3.78`** | **`+8.59 / +6.31 / +3.54 / -3.33`** | `320` (`20.0 ms`) | `208.59` / `194.14` (`1.37` resamp) | `0.0794` | `2.99` (Python traced) | `0` |
| `metricgan_plus` (`cuda:0` RTX 4050) | `11.45` / `0.278` | `-21.08` | `-4.49` | `-1.50 / -1.88 / -4.26 / -10.31` | `0` (`0.0 ms`) | `44.08` / `28.64` | `0.0168` | `40.82` (CUDA tensor) | `60` (`1`/clip @ `1.0`) |
| `metricgan_plus_cpu` (CPU) | `11.45` / `0.278` | `-21.08` | `-4.49` | `-1.50 / -1.88 / -4.26 / -10.31` | `0` (`0.0 ms`) | `73.96` / `62.20` | `0.0282` | `1.66` (Python traced) | `60` (`1`/clip @ `1.0`) |

- **RNNoise by Noise Condition (mean ΔSI-SDR / ΔSNR):** `impulse_clapping` `+6.48 / +6.60 dB`, `keyboard` `+5.14 / +5.34 dB`, `fan` `+4.43 / +4.67 dB`, `background` `+3.98 / +4.24 dB`, `competing_speech` `-1.14 / -0.24 dB` (confirms single-channel noise suppression cannot isolate overlapping speakers).
- **Why MetricGAN+ degraded SNR (`-21.08 dB`):** SpeechBrain's `SpectralMaskEnhancement.enhance_batch` invokes `resynthesize(..., normalize_wavs=True)`, which peak-normalizes every output to `max_abs = 1.0` (`gain_ratio = 5.3–5.9×` on `~0.18` peak input), blowing up unnormalized waveform error and hitting full scale (`>=0.999`) once per clip. Even under scale-invariant SI-SDR, MetricGAN+'s PESQ-driven spectral masking + noisy phase degraded SI-SDR (`-4.49 dB` noisy, `11.45 dB` clean).
- All adapters maintained `100%` output duration consistency (`duration_consistent_all: true`).

### 9.3 ECAPA-TDNN Speaker Verification Impact (Disjoint Enroll vs Eval)

Enrolled `spk1_snt1.wav + spk1_snt2.wav` (`spk1`) and evaluated on held-out `spk1_snt3..5` (same), `spk2_snt1..3` (other), `spk1_snt6[:11200]` (`0.70 s` short utterance), and `spk1_snt6 + spk2_snt4` at `0 dB` (overlap). Thresholds remain uncalibrated (`calibrated: false`; no FAR/FRR/EER claimed on 2 public speakers):

| Adapter | Same Clean Sim | Clean Emb Retention | Same `10 dB` Bg Sim | Same `0 dB` Bg Sim | Other Clean / `10 dB` Sim | Short (`0.7s`) Clean / `10 dB` | Overlap `0 dB` Raw / Flagged |
|---|---|---|---|---|---|---|---|
| `baseline_passthrough` | `0.7273` | `1.0000` | `0.5344` | `0.3302` | `0.0056` / `0.0431` | `0.4575` / `0.1304` | `0.4544` (`target` raw!) / `uncertain` (`accepted=False`) |
| `rnnoise` | `0.7046` | `0.9871` | `0.4832` | `0.2718` | `0.0208` / `0.0436` | `0.4198` / `0.1324` | `0.4170` (`uncertain`) / `uncertain` (`accepted=False`) |
| `metricgan_plus` (`cuda:0`) | `0.6720` | `0.9036` | `0.3664` | `0.2103` | `0.0126` / `0.0392` | `0.3690` / `0.0231` | `0.2864` (`uncertain`) / `uncertain` (`accepted=False`) |

**Key takeaway:** RNNoise preserves clean speaker identity well (`0.9871` retention vs `0.9036` for MetricGAN+), removes steady fan/keyboard/clap noise (`+4.0 to +6.5 dB` SI-SDR), yet slightly lowers noisy same-speaker cosine (`-0.051` at `10 dB`) by attenuating faint spectral harmonics—meaning enrollment and probe preprocessing must match, and thresholds must be calibrated on enhanced noisy classroom clips before any gating use.

### 9.4 Deployment Architecture Recommendation & Pre-VAD vs Post-VAD

- **Offline Evaluation Only (Current Phase 2):** `MetricGAN+` (non-causal BiLSTM, noisy-phase artifacts, peak normalization, degrades ECAPA similarity).
- **Backend Preprocessing (`Python`):** Useful only for **server-side STT transcription robustness** after capture has already been gated, and only if benchmarked on real Hindi/Marathi WER/term recall first (must not blindly replace raw audio before ECAPA unless enrollment uses the same denoiser).
- **Dedicated Browser Worker (`AudioWorklet` → Worker, e.g., RNNoise WASM, Future P2):** Most realistic real-time candidate (`BSD-3-Clause`, `10 ms` frame / `20 ms` algorithmic delay, lightweight GRU), **provided** `48 kHz` capture feeds RNNoise directly (or via matched `16↔48 kHz` resampling) in a worker *separate* from both the `AudioWorklet` render callback and Silero's WASM thread, so render deadlines (`128` frames / `8 ms` at `16 kHz`) never stall.
- **Browser Render Thread (`AudioWorkletProcessor.process`):** **Unsuitable** for neural denoisers (`RNNoise` / `DeepFilterNet` / `MetricGAN+`) due to deterministic real-time audio thread budget, allocation pauses, and `480`-sample framing mismatch vs `128`-frame worklet quanta.
- **Pre-VAD vs Post-VAD:**
  - **Pre-VAD denoising** runs *before* Silero VAD (and any future speaker gate) so fan/keyboard/impulse bursts are attenuated prior to onset detection—necessary if the goal is reducing false barge-ins. However, it adds `20 ms` algorithmic latency (`RNNoise`) plus resampling/worker IPC delay, and risks distorting brief consonant onsets or echo-reference phase (`PlaybackReference.likelyLeakage` in `static/audio.js`) unless echo cancellation executes cleanly beforehand.
  - **Post-VAD denoising** runs *after* `startSpeech()` accepts an utterance. **A post-VAD denoiser cannot prevent an already accepted local interruption**: `static/audio.js` synchronously calls `cancelPlayback()` (purging queued tutor PCM and emitting `playback.cut`) and emits `speech_start` + `mic` PCM at VAD acceptance before any downstream denoiser sees the utterance. Post-VAD denoising can only improve downstream backend ASR on already-captured turns.
