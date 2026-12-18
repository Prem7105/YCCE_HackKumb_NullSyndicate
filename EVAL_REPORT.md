# ED-02 | Sub-second vernacular voice STEM engine

**Null Syndicate · Aaroh · 18 Dec 2026 · Pre-integration evidence status**
Member 05: Mayank Asutkar. Remaining member names, final tag (planned
ed02-final) and resolved candidate SHA pending Prem's release.
Repository: https://github.com/Prem7105/YCCE_HackKumb_NullSyndicate

## Data and splits
Fixed suite: 20 questions (10 Hindi, 10 Marathi), 25 annotated English technical
targets. Consented recordings, classroom noise, private SHA-256 manifest, speaker
split and sizes are pending. Intended mixer seed 42; whole-clip 10 dB SNR
before PCM rounding. Keep tuning and judge inputs separate. Provider results
may be nondeterministic.

## Official results — not yet measured
| Metric | Gate / baseline | Observed |
|---|---|---|
| TTFA p50/p95, 20 enabled trials | <900 / <1500 ms | Pending |
| Worst interruption / count | <300 ms each | Pending |
| Stale rendered frames | 0 | Pending |
| Raw term recall off/on | 25 targets, paired | Pending |
| Noise false starts/min, missed corrections | Low | Pending |
| Synced visual p95 absolute skew | Team target <=100 ms | Pending |
| Token savings on separate 30-turn workload | Team aspiration >=50% | Pending |
| Network recovery / offline capability | Tested modes only | Pending |

## Offline verification — synthetic fixtures only
85/85 Python evidence tests passed on the evidence snapshot and the
read-only source overlay; starter Node worklet regression passed. Actual
Core Session export smoke passed with synthetic counts. The initial 79-test
suite passed 30 times; a controlled 40 ms pacing delay reproduced the
reported timeout/null-transcript symptom. The new phase-aware test isolates
the post-final deadline and checks early-timeout cleanup. See
evaluation/candidate_handoff.md for exact source SHAs and compatibility
limitations; full Core/Speech app import tests are blocked here by missing Pint.
Strict thresholds, missing evidence, duplicate IDs, noisy audio math, paired
byte identity, vocabulary ack, retry accounting and stale visual events were
checked. None proves live speech accuracy, physical playback, real API cost
or stage latency. The replay harness reports network PCM arrival, never
audible TTFA or synthetic playback receipts.

## Blockers and release limitations
No integrated candidate, real recordings, paired provider traces, calibrated
audible timings or token ablation received in this pre-integration run.
Latest Indic glossary covers all eight suite topic keys. Console full token
snapshot export and independent calibrated output/VAD timing remain pending;
see evaluation/candidate_handoff.md for owner requests and exact commands. Final hardware, browser,
provider versions, cold starts, memory, failure cases, source traces and
actual performance must be filled after testing the locked candidate.

## Reproduction
From checkout root, using tested dependencies:
- python -m unittest discover -s tests/eval -v
- node test_audio.js
- python run_eval.py --help
- python bench.py score <recorded-results.json>
- python -m evaluation.release_check <private-release-evidence.json>

See evaluation/recording.md, replay.md, token_protocol.md and live_checks.md.
Local QA environment: Python 3.12, NumPy 2.3.5, Node 24 (Linux); final stage
Python 3.11/device check pending. Final candidate clean-clone verification
and resolved immutable SHA remain Prem's release handoff.
