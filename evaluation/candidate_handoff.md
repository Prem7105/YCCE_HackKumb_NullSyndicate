# Member 5 — integrated-candidate handoff

## Immutable source snapshot, 18 Dec 2026

| Reference | SHA |
|---|---|
| main | 74515fbd60e32651e174ced5537e69fb3ba907d1 |
| feature/core | d2a5eeefd23112562b35c4736943c34df6472b26 |
| feature/duplex | 13b568e30556be74a616f682f7d8fab36d030920 |
| feature/indic | b5ed078815baf86d59cdccc00965badc3c222833 |
| feature/console | 2527e840a0b5e183c5294eff25928c7e3f2b1fb7 |
| feature/evidence (before this fix) | 7e6e23aefa1019412879a7c1911f6635268cd23b |

Read-only temporary overlay: Evidence starter snapshot plus changed Core,
Duplex, Indic and Console source/test files retrieved by immutable SHA.
Large neural model/runtime assets, requirements and owner README changes
were not overlaid. This is **not** a merged candidate or complete clean clone.
Git HTTPS certificate chain prevented direct clone; do not disable TLS.
Pint was absent and fetching its dependency timed out. Core app imports
therefore failed for 10 test modules (32 discovered, 22 passed, 10 import
errors); Speech had 64/68 pass, 4 import errors due to Pint. Neither is a
product failure finding. Actual Core Session/contract code was importable,
and its export was checked directly with the unchanged ablation scorer.
Node worklet entrypoint and seven standalone audio test scripts passed;
browser neural-smoke not run (model assets and Chromium needed). JS syntax
checks passed for audio/main/hud/visuals. Latest glossary contains all
eight exact suite topic keys; previous glossary blocker is superseded.
No live providers, audio or actual browser output were exercised.

## Timeout investigation and regression

Old 79-test evidence suite passed 30 complete repetitions. Prem's exact
spontaneous failure did not recur here. A 40 ms injected pacing delay with
the original 20 ms test timeout reproduced the same status=timeout,
transcript=null: ready and ack occurred, speech_start was sent but
speech_end was never sent. The mock produces its final only on speech_end.
This demonstrates an earlier phase can expire under scheduling delays;
the historical failure's exact phase is not independently known.
No shared state was found (each socket and isolated async loop is fresh).
Fix: phase-aware injectable deadline, unchanged live timeout defaults;
regression synchronizes on the consumer awaiting the message after the
final, then exercises the real asyncio timeout only for final/PCM. Separate
test blocks pacing and verifies no fabricated transcript, no speech_end
and no leaked consumer. Replay timeout results now identify timeout_phase.
Ready requires session ID, and a vocabulary ack must identify the session
and exact revision before recall is verified. After the fix: 85/85 evidence
tests in both snapshots (0 failed/skipped); 9/9 importer tests; 100 repeat
runs of both timeout tests (200/200) and 30 full suites (2550/2550).

## Compatibility matrix and owner actions

- Core / Indic: ready, speech_start/end, raw final event text, session/turn IDs,
  contextual vocabulary confirmation, revision and actual terms, provider
  registration and per-turn ledger/flat attempt exports are present in
  pinned sources. Headless replay sends explicit boundaries (not VAD).
  Core Session smoke validates actual snapshot structure, cancellation,
  retries, failure, partial totals, verified bypass, repeated turn IDs
  across sessions, model changes and unequal model rejection. Live provider
  acknowledgement/raw term quality remains unverified.
- Core: TOKEN_EVAL_MODE=baseline forces chat/full context and optimized allows
  local commands. Native provider logs are present. Actual app integration
  tests require Pint and remaining requirements; rerun on candidate.
  Public failure packet does not correlate a vocabulary failure by revision:
  keep only exact confirmed acknowledgements as success. Prem: expose
  revision on terms failure or retain a private correlated diagnostic.
- Duplex: start/complete/cut with session, turn, clause, frame/offset;
  firstSilentSample, lastNonSilentSample, onset/detection and cumulative
  rendered sample stats are present. Not proof of audible silence.
  Member 2: export old-turn rendered samples after cutoff by turn/clause,
  actual sample rate and independently calibrated VAD wall-clock marker.
  Reproduce by speaking over ongoing audio, injecting late old-turn PCM,
  checking the old ID never renders after the cutoff; rejected packets
  must not be treated as rendered stale frames. Test with physical capture.
- Console: Save Visual exports normalized events and monotonic browser
  time is represented as time_ms with clock_id, including rAF paint
  proxy and output timestamp estimates. Export shape matches visual_sync.
  No proof of physical paint/output without calibration. Reproduce export
  gap: receive snapshot, click Save (session.json), inspect JSON: HUD saves
  numeric event log and aggregate usage, not token_ledger/token_attempts.
  Member 4: add a private token-only snapshot export containing session,
  revision, evaluation_mode, token_ledger and token_attempts (one latest
  snapshot per session), and raw output timestamp snapshots
  (contextTime, performanceTime, sampleRate, baseLatency, outputLatency)
  around VAD start/end, first output and cutoff. Do not include notes,
  transcript text, secrets or expected answers in that export. Until then
  capture snapshot state via DevTools Network > WS > Messages, copy only
  the listed fields into private JSON; keep one final snapshot per session.
  Missing timing or exports remain unknown, not a pass.

## Exact candidate preparation (Prem supplies immutable SHA)

From a clean approved clone, not an active teammate worktree:

    git fetch origin
    git worktree add --detach ../aaroh-candidate <FULL_INTEGRATED_SHA>
    cd ../aaroh-candidate
    git rev-parse HEAD
    git status --short
    python -m venv .venv

Activate .venv/Scripts/Activate.ps1 on Windows or source .venv/bin/activate
on Bash. Install candidate requirements, then:

    python -m pip install -r requirements.txt
    python -m unittest discover -s tests/eval -v
    python -m evaluation.check_core_export
    python -m unittest discover -s tests/core -v
    python -m unittest discover -s tests/speech -v
    node test_audio.js
    node tests/audio/neural-smoke.js "<path to Chromium executable>"

Use private environment variables SARVAM_API_KEY; for Gemini set
CHAT_PROVIDER=gemini and GEMINI_API_KEY. Same model/settings per token
arm; optional CHAT_MODEL/TTS_SPEAKER. Never put credentials in logs.
Confirm Python 3.11 as requested, pinned dependencies, stage hardware,
actual browser audio sample rate, network, microphone and audio route.
Use wired audio where possible. Launch:

    python -m uvicorn app:app --host 127.0.0.1 --port 8000

Open local browser at http://127.0.0.1:8000. Verify an unseen live question
in Hindi and Marathi, no voice notes. Record actual pass/fail separately
from code tests. Stop server before switching token arm.

## Dataset and paired recognition

Obtain explicit consent for recordings AND cloud processing; use
pseudonyms and rights-cleared classroom noise without identifiable speech.
Prepare consented 16kHz mono signed PCM16 clean/01.wav through clean/20.wav
and noise.wav. Copy manifest.example.json to private/recordings/metadata.json
and fill metadata; record candidate_sha. From checkout root:

    python -m evaluation.dataset --root evaluation/private/recordings --metadata evaluation/private/recordings/metadata.json --output evaluation/private/recordings/manifest.json
    python run_eval.py --input evaluation/private/recordings/manifest.json --root evaluation/private/recordings --glossary glossary.json --dry-run
    python run_eval.py --input evaluation/private/recordings/manifest.json --root evaluation/private/recordings --glossary glossary.json --output evaluation/private/replay-01 --confirm-consent
    python bench.py score evaluation/private/replay-01/score-input.json --source live

Use exactly the same noisy bytes at seed 42/10 dB in each off/on pair,
counterbalanced order, 40 diagnostic sessions. Review glossary independently
before freezing. Never derive keyterms from answer targets. Measure recall
on 25 annotated terms in raw finals; keep timeouts, partial failures and
unconfirmed vocabulary visible. Actual playback timing stays null here.

## Physical output, cutoff and visual measurements

Equipment: stage laptop and browser, wired speaker/headset, audio recorder
or second laptop with synchronous multichannel interface, close speaker
mic/line-out capture, separate learner mic channel, independent calibrated
timing reference for VAD decision, consented controlled classroom noise,
and optionally optical capture of screen refresh for physical visual sync.
A line-out capture validates electrical delivery, not acoustic speaker
silence unless calibrated against acoustic output. Do not use a marker
sent through the same queued playback path as the only VAD time origin.

Record a shared capture timeline and an independent VAD event marker or
calibrated host-clock-to-recorder mapping with synchronization anchors
before and after the run. Quantify offset, drift and uncertainty; preserve
raw timestamps and capture sample rate. If the VAD event cannot be mapped
to the capture clock, mark cutoff/TTFA pending. Record candidate onset,
accepted VAD decision and browser receipt separately; candidate-to-silence
and physical learner onset-to-silence are useful additional diagnostics.
Use exact worklet frame+offset and sample rate. For output frames:
performanceTime + 1000 * ((frame+offset)/sampleRate - contextTime)
is the browser output estimate; do NOT apply it blindly to microphone
onset and claim an independent physical VAD timestamp.

For each enabled utterance measure VAD speech_end to first **meaningful
audible tutor audio**, not filler, PCM arrival or worklet receipt.
Aim for all 20 observed TTFA samples. Report p50/p95, missing attempts,
and upper uncertainty near strict gates. For interruptions in both
languages, early/middle/late (three trials each recommended = 18), start
while old reply is actually audible; measure accepted VAD speech_start
to first continuous old-output silence of >=50 ms. Validate silence
threshold against a separate quiet baseline and known active reply; isolate
old output from learner/noise and identify next turn boundaries. Observe
for later bleed (at least 500 ms when possible, through old stream retirement
and next response; ambiguous samples remain unknown). Count actual old-turn
rendered samples after cutoff and check late bleed; do not substitute stale
packets dropped. Log all attempts, not just successes. Report worst case
and uncertainty, fail >=300 ms or any stale bleed. Rapid double interrupts,
2 min ambient/2 min playback false-start windows, short corrections,
10 dB stress room and network cases per live_checks.md. Real acoustic test
not possible with prerecorded headless replay alone.

Copy capture.example.json per attempt into evaluation/private/capture/.
Fill actual synchronized references, sample indices, source, uncertainty
and status; leave missing fields null. Compute milliseconds as
1000 * (end_sample - VAD_event_sample) / capture_sample_rate.
For visual sync save visual-evidence.json and run:

    python -m evaluation.visual_sync evaluation/private/visual-evidence.json

Label output timestamp and paint proxy as estimates. Calibrate when claiming
physical audio/visual sync. Preserve stale paints/missing clauses.

## Token ablation and final consolidation

Run the frozen separate workload in both arms, using the same provider/
model/hardware/settings/rubric, restart server with TOKEN_EVAL_MODE=baseline
then optimized, counterbalance session ordering. See token_protocol.md.
Map actual session and turn IDs, record independent quality grade and route.
Supply one latest Core snapshot per runtime session and use --core-snapshots
to reconcile the per-turn and flat ledgers; partial record stays unknown.
No mixed provider/model savings; separate diagnostics. Do not derive totals
from input+output or add cached/reasoning counts again.

Copy release.example.json into evaluation/private/release.json. Populate
only observed fields and source references. Use capture log to fill actual
ttfa_ms, interruption cut_ms, stale_frames (use consistent rendered
frame/sample units), silence_duration_ms, late_bleed and calibration
reference. Use loopback or validated_output_timestamp only when actually
calibrated; otherwise source pending. Include all required network,
noise, visual and token coverage, leave blocked fields null.

    python -m evaluation.release_check evaluation/private/release.json

Exit 2 = incomplete/failed; exit 0 = evidence complete for review, not
independent judge certification. Publish only anonymized summaries in
EVAL_REPORT.md after review. All raw data under evaluation/private/ stays
out of Git. No credentials, personal speech recordings or raw private
transcripts in commits.

## Windows verification of Prem's integration branch

Tested the clean detached commit `764db13798e5127f005add4393bb651635ae55aa`
from `integration/ed02-tw-word`. It contains these fetched branch tips:

| Ref | SHA |
|---|---|
| main | `74515fbd60e32651e174ced5537e69fb3ba907d1` |
| feature/core | `4344ecce49b5fd37ef9c006ef4fbb6323dfc3c49` |
| feature/duplex | `13b568e30556be74a616f682f7d8fab36d030920` |
| feature/indic | `b5ed078815baf86d59cdccc00965badc3c222833` |
| feature/console | `7f7daf24a290826cc37b798b0ee2dac0c512e953` |
| feature/evidence at candidate build | `60e9507254fc06beb0bc7a7bbb2ba2206a046a0f` |

On Windows, Python 3.11.9 with the candidate dependencies ran all 85 evaluation,
79 core and 70 speech tests with zero failures or skips. `node test_audio.js`
and all eight audio scripts passed, including the local WASM/model smoke test.
`node --check` passed for `static/{main,hud,notes,visuals,audio,vad-worker}.js`.
These were offline checks. The earlier Pint and model-asset limitations applied
to the separate source overlay, where the Windows checks also subsequently
passed (84 evaluation, 65 core, 68 speech tests and the audio suites).

The original `7e6e23a` evidence suite reproduced the reported assertion on one
of 15 unforced full-suite runs on Windows. An instrumented run reproduced it
with `language`, `terms`, and `speech_start` sent and `speech_end` still absent.
A separate 45 ms delay injected into PCM pacing under the original 20 ms budget
reproduced that upload timeout. The phase-aware fixture at `60e9507`
removes that race by waiting for the synthetic final before expiring the
response deadline. The live deadlines are unchanged. This follow-up applies
the same synchronization to the unscoped-ack test and rejects Boolean and
floating-point revisions. Diagnostic rows preserve the received revision.
The follow-up evidence suite passed 85/85, and 200 replay checks passed in
50 shuffled repetitions of upload timeout, response timeout, unscoped ack
and successful replay.

**Member 4** can reproduce a remaining UI evidence gap on this candidate.
After sending `terms` with revision 4 and `["flux"]`, feed the console a mock
`{"kind":"ack","event":"terms","session":"<current session>"}`. Running the
candidate's actual `ack` handler in a Node fixture returned
`{"termsConfirmed":true,"label":"Confirmed · flux"}`. Require an explicit
matching integer revision and an explicit confirmed terms array before showing
Confirmed. Respond to an explicit empty array as a confirmed clear. The HUD
still exports aggregate metrics, so privately copy the wire `ack`, raw final
and snapshot fields for evidence. Core's public failure code remains useful,
but failures without a revision should stay uncorrelated unless the private
capture can associate them to the actual pending request.

For acoustic capture, use an independent synchronized recorder or interface,
a reference mic for the learner and a mic at the listening position. Before
trials, capture a shared timing pulse, measure channel offsets and set the
threshold from the measured noise floor. Record physical speech end and
first audible output on the same sample clock for TTFA. Record physical
speech onset and sustained old-output silence for cutoff, with accepted VAD
timestamps stored separately. Keep at least 50 ms of verified continuous
silence and enough post-cut capture to detect late bleed. A wired loopback
requires a measured acoustic offset before it can support an audible claim.
For physical display timing, use a time-aligned camera or photodiode. The
browser animation-frame and audio output-clock fields remain diagnostic.

No `SARVAM_API_KEY`, optional `GEMINI_API_KEY`, consented dataset or calibrated
capture setup was available in this workspace. The internal microphone and
speaker are detected. Live sample count is zero, and all acoustic, provider
and quality measurements remain pending for this commit.
