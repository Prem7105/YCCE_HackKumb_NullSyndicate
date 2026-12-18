# ED-02 | Sub-second vernacular voice STEM engine

**Null Syndicate · Aaroh · 18 Dec 2026 · Candidate offline verification**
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
On Windows, the integration checkout at
`764db13798e5127f005add4393bb651635ae55aa` passed 85 evidence, 79 core and
70 speech tests with zero failures or skips. The Node worklet regression and
all eight audio scripts passed. Core Session export reconciliation passed
with synthetic counts. The original timeout failure recurred once in 15
full-suite runs. An instrumented repeat stopped before `speech_end`, so the
mock server had no opportunity to send its final. The phase-aware fixture
now waits for the transcript before expiring the response deadline.
The updated evidence tests passed 85/85, including 9 importer tests, and
200/200 replay checks across 50 shuffled repetitions. The replay CLI reports
network PCM arrival. Audible TTFA requires calibrated output capture.

## Blockers and release limitations
The integration checkout has zero live samples. Provider credentials,
consented recordings and calibrated input/output capture were unavailable.
Latest Indic glossary covers all eight suite topics. Console can show a
terms update as confirmed when the acknowledgement omits revision and terms.
Private Core token snapshots can be captured from WebSocket messages until
Console exports them directly. See `evaluation/candidate_handoff.md` for the
reproduction, owner requests and live commands.

## Reproduction
From checkout root, using tested dependencies:
- python -m unittest discover -s tests/eval -v
- node test_audio.js
- python run_eval.py --help
- python bench.py score <recorded-results.json>
- python -m evaluation.release_check <private-release-evidence.json>

See evaluation/recording.md, replay.md, token_protocol.md and live_checks.md.
Windows QA used Python 3.11.9, NumPy 2.4.6 and Node 26.15.1. The pinned
integration checkout was clean. The final release tag remains Prem's decision.
