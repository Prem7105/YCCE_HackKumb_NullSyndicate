# ED-02 | Sub-second vernacular voice STEM engine

**Null Syndicate · Aaroh · Offline verification and live evidence status**
Member 05: Mayank Asutkar.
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

## Integration baseline — synthetic fixtures only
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

## Frontend release status
The integrated console requires an acknowledgement with the current session,
pending revision and matching term list before marking a vocabulary update
confirmed. Core now reports the request revision on vocabulary timeout and
interruption errors. The Indic glossary covers all eight suite topics.

Console displays aggregate usage. Capture private Core token snapshots from
WebSocket messages for per-attempt token evaluation. Use the same model
for both arms and report any model-changing fallback separately.

An exploratory live-provider probe using generated speech reached the ready
event and disconnected during the first utterance. It produced no completed
turn or calibrated latency result. End-to-end voice accuracy, acoustic cutoff,
paired term recall and token savings remain unverified. See
[frontend QA](docs/frontend_design_qa.md) for the probe and browser checks,
and [the integration handoff](evaluation/candidate_handoff.md) for the
historical baseline findings and live commands.

## Reproduction
From checkout root, using tested dependencies:
- python -m unittest discover -s tests/eval -v
- node test_audio.js
- python run_eval.py --help
- python bench.py score <recorded-results.json>
- python -m evaluation.release_check <private-release-evidence.json>

See evaluation/recording.md, replay.md, token_protocol.md and live_checks.md.
The integration baseline above used Python 3.11.9, NumPy 2.4.6 and Node
26.15.1 on Windows.
