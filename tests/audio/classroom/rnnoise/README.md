# Phase 6 · RNNoise before Silero

**Keep experimental and off.** This build left every start/miss decision unchanged on 45 paired replays and increased median paired time to eligibility by 40.8 ms. Four of six tutor-only mixtures still triggered. Continue testing playback-reference echo rejection separately. A future post-decision ASR experiment would need recognition evidence and could not prevent an earlier interruption.

Local only on feature/classroom-audio, base and tested HEAD `65a3f4e89506eeee3b68f90d2a1bf99d25beac64` with the existing dirty checkout. No production imports, protocol changes, enrollment, uploads or provider calls. Close the page and stop the loopback server to turn off the entire experiment.

## Reproduce

From the checkout root in PowerShell, use Python 3.11+ and Node 22. The optional browser runner used Python 3.13.15, Playwright 1.63.0 and installed Google Chrome 159.0.8154.59 on Windows. For **check** and **run**, install Playwright in an isolated test environment with `python -m pip install playwright==1.63.0` and use the installed Chrome channel. No application dependencies changed.

```powershell
$lab = 'tests/audio/classroom/rnnoise'
node --test "$lab/stream.test.mjs"
python "$lab/lab.py" prepare
python "$lab/lab.py" check
python "$lab/lab.py" run
python "$lab/lab.py" serve
```

After setup, only **prepare** needs the network. The ignored `.cache/` holds local binaries, notices and public audio. A matching external SpeechBrain sample cache is reused if present. The script verifies the npm archive before extracting named members, pins SHA-256 for both runtime files and every audio clip, and fails on mismatches. The worker verifies both runtime hashes again before executing any package code. The local server has an explicit file allowlist. Run **check** for simulated faults only. **run** uses headless Chrome with a fake microphone and overwrites the ignored local `measurements.json` in this directory with summary and per-trial results. Save any earlier report elsewhere first. **serve** needs no Playwright. Visit [the lab](http://127.0.0.1:8112/) in Chrome. Keep it foregrounded. An explicit click enables the mic. Enhancement is a separate opt-in. Neither replay nor mic sends audio to the speakers. Stop clears the meters and closes the track. Re-enable after bypass to retry.

## Implementation and provenance

- [Jitsi @jitsi/rnnoise-wasm 0.2.1](https://github.com/jitsi/rnnoise-wasm/tree/cb529a59a8478fe604e57986fc96afdaecfa6fb7), async loader **12,265 B** plus WASM **112,141 B**, total **124,406 B**. The setup tarball is 1,436,285 B. This is the smallest suitable artifact checked. The same package's sync JS is 1,933,102 B and [Shiguredo 2025.1.5](https://github.com/shiguredo/rnnoise-wasm/tree/318dfdecdc2ddf3b33fe01a89ed8273ba0374ddc) bundles 4,827,304 B of JS. Jitsi deliberately retains an older async binary. Treat this as a legacy model with a maintenance risk. The size comparison does not imply equivalent suppression.
- Matched the async WASM SHA-256 against [its original Jitsi build](https://github.com/jitsi/rnnoise-wasm/tree/76193e87d99f1ae45b81ba2ba351ea6aa3c56b22). That build pins [Xiph 9acc1e5](https://github.com/xiph/rnnoise/tree/9acc1e5a633e0961a5895a73204df24744f199b6). Its [model arrays](https://github.com/xiph/rnnoise/blob/9acc1e5a633e0961a5895a73204df24744f199b6/src/rnn_data.c) contain 87,503 8-bit weights and biases embedded in WASM. No separate model file. Do not infer parity with the offline adapter or the newer sync build.
- No distribution of third-party files in source. For redistribution retain the [Jitsi Apache-2.0 license and earlier MIT notice](https://github.com/jitsi/rnnoise-wasm/blob/cb529a59a8478fe604e57986fc96afdaecfa6fb7/LICENSE), applicable notices and attribution, mark modifications, and reproduce [Xiph BSD-3-Clause](https://github.com/xiph/rnnoise/blob/9acc1e5a633e0961a5895a73204df24744f199b6/COPYING) copyright, conditions and disclaimer in source or accompanying binary materials. No endorsement. Setup saves LICENSE and COPYING. Keep audio local. Public inputs come from [SpeechBrain ASR test clips](https://github.com/speechbrain/speechbrain/tree/c672b6607d195b1fd2bf6e66c4b1eb281798bc02/tests/samples/ASR) and [TensorFlow Lite Micro testdata](https://github.com/tensorflow/tflite-micro/tree/main/tensorflow/lite/micro/examples/micro_speech/testdata) with exact hashes in lab.py. No captured classroom audio.
- Requires secure context or localhost, AudioWorklet, 16 kHz AudioContext, module workers, WASM, Web Crypto and blob module imports. Only desktop Chrome was verified. Existing local Silero v5.1.2 (2,327,524 B) and ORT Web 1.20.1 run unchanged. The production smoke test verifies their manifest. No runtime CDN.
- Chrome converts the requested mono mic track to the context clock. The page reports actual track settings where available, requests AEC and browser noise suppression, disables AGC, and shows dBFS relative to digital full scale. The floor is a rolling 10th percentile, sensitive to speech. The lag label is from replay.
- The silent tap returns at most eight outstanding blocks. At 16 kHz, 128-sample quanta feed a continuous 160-sample accumulator. A worker converts to 480 samples at 48 kHz with a 145-tap Blackman-windowed sinc interpolator, scales to PCM16 units, runs RNNoise, then filters and decimates by three. FIR histories and neural state span frames. One frame in flight, at most eight queued including that frame, one transferred response, synchronous consumption before buffer reuse. Init deadline 5 s and per-frame deadline 75 ms including queue time. Partial input is shorter than 10 ms. The comparison clips end on complete frame and window boundaries with trailing silence.
- A new session or toggle discards pending evidence and creates fresh state. Epoch, worker identity, session and sequence reject late replies. Disposal frees both PCM allocations and denoiser state or terminates a busy worker. On failure the live branch returns pending raw samples in order and remains in explicit bypass. An interrupted replay is invalidated and may retry up to three times. No splicing bypass into scored trials. Abrupt toggles and switching between delayed and raw waveforms could sound discontinuous. There is no playback mixer here.

## Measured evidence

45 × 1.6 s, 9,000 render blocks, 7,200 RNNoise frames and **2,250 scores per path**. Two independent instances of the unmodified production vad-worker.js, fresh state per trial, same real-time worklet signal. A lab decision rule follows the production neural defaults of two consecutive 512-sample scores ≥0.60 to start and eight ≤0.35 to release. No EchoGuard, production cut, adaptive fallback, actual loudspeaker, browser AEC on synthetic replay or identity inference. These are **Silero eligibility events**, separate from the 19 physical trials reported by the other session.

| Condition | Pairs | Original → enhanced | Evidence delay in ms, original → enhanced |
| --- | ---: | --- | --- |
| Tutor leakage | 3 | 3 → 3 false starts | — |
| Weak tutor leakage | 3 | 1 → 1 false start | — |
| Background conversation | 3 | 3 → 3 false starts | — |
| Fan, clapping, keyboard | 9 | 0 → 0 false starts | — |
| Simultaneous double-talk | 3 | 3 → 3 starts | 64/64/64 → 128/96/96 |
| Student after weak tutor | 3 | 2 → 2 new starts, 1 → 1 premature | 64/64/miss → 128/96/miss |
| Competing voice with target | 3 | 3 → 3 starts | 128/64/64 → 160/96/128 |
| Quiet speech | 3 | 2 → 2 starts | miss/64/256 → miss/96/384 |
| Short fragments | 3 | 3 → 3 starts | 64/64/64 → 128/96/256 |
| English command 1 | 3 | 3 → 3 starts | 64/320/320 → 320/320/352 |
| English command 2 | 3 | 2 → 2 starts | 96/160/miss → 96/192/miss |
| Clean speech | 3 | 3 → 3 starts | 64/64/64 → 128/96/256 |
| Noisy speech | 3 | 3 → 3 starts | 96/64/256 → 128/96/288 |

Seven false starts on 18 target-absent trials and one before target onset in 27 target-present trials. A premature start without another onset counts as a missed new onset too. Both paths missed three. Peaks across fan trials fell from 0.074 to 0.029 and keyboard from 0.115 to 0.065. Clap peaks rose from 0.038 to 0.060. Regular tutor leakage still peaked above 0.99 in every case. See per-trial probability distributions in the JSON.

Real human speech was digitally mixed. Each source starts at its first 10 ms block above 30% of clip RMS. Target is inserted at 320 ms. Stronger tutor mixtures use delayed copies at 31 and 73 ms with fan noise. Weak leakage begins 192 ms before target and uses one delayed reflection. Each overlap has a matched leakage-only control. Three target clips and three other-voice clips recur at different gains. Two short English commands repeat across three levels. Fragments last 150, 210 or 300 ms. Fan, keys and claps are seeded approximations. Speaker attribution is impossible from these scores. No consented physical double-talk or verified Hindi/Marathi command set was available. Small repeated fixtures cannot establish a classroom rate.

| Metric | Original | RNNoise |
| --- | ---: | ---: |
| Median evidence delay on sample clock | 64 ms | 128 ms |
| Median onset-block receipt to qualifying score | 60.8 ms | 131.0 ms |
| P95 onset-block receipt to qualifying score | 310.3 ms | 361.0 ms |
| Median final raw block receipt to score, all windows | 0.8 ms | 10.9 ms |
| Median Silero inference | 0.7 ms | 0.6 ms |
| Eligible ≥300 ms among 24 matched detections | 2 | 4 |

Paired wall-time increase was **40.8 ms median, 70.2 ms mean, 200.6 ms p95, 259.6 ms maximum**. Nearest-rank quantiles. Wall time starts at main-thread receipt of the block containing the target onset. Batched delivery can make it shorter than sample-clock evidence. The separate estimate combining sample-clock evidence with final-block-to-score time has medians 65.5 → 139.2 ms. None includes device capture, final decision return to the renderer or acoustic decay. No claim of calibrated interruption under 300 ms.

First local worker creation through verified WASM readiness took 22.2 ms in a fresh browser, subsequent median 17.4 ms. Across 7,155 warm frames excluding the first of each trial, worker compute including both filters took 0.30/0.80/1.70/4.70 ms median/p95/p99/max. All-frame compute RTF 0.04289. Round-trip minus compute averaged 0.171 ms including scheduling and timer quantization. Median complete-frame queue-to-return was 0.5 ms. Correlation found 13 ms signal lag on all three clean clips, including 3 ms measured for the filters alone. Neither throughput nor lag predicts the additional positive windows needed for eligibility.

Peak RNNoise queue 2/8, Silero 1/4 each. Zero final retries, dropped frames or windows. An earlier 39-pair development run encountered two 75 ms timeouts and retried both, with 16 discarded enhancement frames. Short runs do not guarantee stability. WASM linear memory stayed at 16 MiB through a separate 6,000-frame accelerated single-worker check. This excludes browser and JS heap growth.

## Checks and handoff

Six deterministic Node tests cover default off, timeout, order, filter delay and stopband, overflow, stale results and session isolation. Chrome exercised missing WASM, a changed embedded model byte, thrown worker error, stalled worker, fresh recovery, ten rapid toggles, reinitialization and a simulated track-ended event on a fake microphone. No hardware disconnect was performed.

The kit's ten existing commands passed, including production Chrome neural smoke, stress and classroom tests. Member 2 scope and whitespace checks passed. No Git writes. Contract v1 unchanged. Keep this experiment out of the production render and interruption paths.
