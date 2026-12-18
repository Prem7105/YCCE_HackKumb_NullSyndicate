# Member 5 — Classroom evidence | Phase A initial handoff

Target branch: feature/classroom-eval. Pinned base:
65a3f4e89506eeee3b68f90d2a1bf99d25beac64.
GitHub compare verified the remote feature branch is identical to that base;
main is 11 commits ahead. No remote mutation or local Git commit occurred.

## Built

Offline scorer and CLI (standard library only), exact synthetic kit trial
fixture, and 20 unit tests. This is an isolated additive payload, not a
Git checkout. The Windows C: drive was not accessible and direct Git clone
failed certificate validation. An independent subset of base files was
materialized through the GitHub connector and verified against their Git blob
hashes. Existing work was not changed. Python 3.12.16 and Node 24.24.0 were
available; Python 3.11 and exact requirement installation remain unverified.

## Reproduce from repo root after applying only these new owned files

    python -m evaluation.classroom --self-test
    python -m unittest discover -s tests/classroom_eval -v
    python -m unittest discover -s tests/eval -v
    python -m evaluation.check_core_export
    node tests/frontend/design_smoke.js --static-only

For real redacted records:

    python -m evaluation.classroom path/to/trials.json --output path/to/report.json

Use `--calibration path/to/private-reviewed-manifest.json` only with
independently reviewed physical evidence. The manifest is an array keyed by
sha, run_id, trial_id; each row supplies reviewed, clocks_aligned,
tutor_signal_identified, capture_consent, post_cut_checked, capture_ref,
uncertainty_ms, silence_duration_ms and late_bleed. Keep it outside Git.
The scorer cannot authenticate a capture or certify that the manifest is true.
This version assumes explicitly supplied session IDs in one run must match; if
a team run spans sessions, split run IDs or agree on the contract before use.
The same-clock digital fields are additive (clock_id, silence_clock_id,
tutor_playback_active); absent evidence leaves the digital cutoff null.
A trial with invalid chronology or duplicate identity is counted as excluded,
not silently dropped. CLI exits 2 on excluded rows; a successful CLI processing
exit is NOT an evaluation acceptance gate. Complete official cutoff coverage
is not inferred by this scorer; observed failure is reported, otherwise
unverified. The existing release checker remains authoritative for official
coverage. Nearest-rank uses ceil(p*n/100), 1-based.

## Results (19 December 2026)

| Check | Passed | Failed | Skipped |
|---|---:|---:|---:|
| New classroom unit tests | 20 | 0 | 0 |
| Legacy evaluation subset (verified base blobs) | 85 | 0 | 0 |
| Core export smoke (synthetic) | 1 | 0 | 0 |
| Static frontend smoke | 6 | 0 | 1 (browser-only group) |
| Self-test | 1 | 0 | 0 |

Initial static smoke failed once because three CSS files were missing from the
partial local reconstruction; after retrieving and verifying those exact blob
files the identical smoke passed. This was a setup issue, not a product defect.
Full checkout, full core/speech/frontend suites, actual browser/audio hardware,
original official recording corpus, physical acoustic measurements and final
integration are pending. Scope verified manually against owned path list;
the original Git scope checker requires a checkout and has not passed here.

Supplied **synthetic** fixture: 2/2 valid, detection [64,72] ms,
nearest-rank p50=64 ms, p95=72 ms, one bystander false acceptance in one other
attempt, zero false rejects among one target attempt, zero calibrated
observations. Cutoff and audible TTFA remain unverified. One rejected-packet
counter of 5 is not stale rendered PCM. One zero stale observation does not
establish zero stale output in real trials.

## Next

1. Obtain full pinned checkout and run actual scope guard and all legacy
   suites; do not alter main or unreviewed remote branches.
2. Add held-out 20 contrast pairs x three language forms (120 prompts), context
   and visual oracle fixtures, privacy-preserving scoring.
3. Add deterministic noise matrix and speaker evaluation with proper private
   duration denominators; separate physical and synthetic evidence.
4. Validate official scoring, calibration and token/visual comparisons using
   the existing loaders and actual integrated candidate. Do not claim provider
   timing or hardware pass from mocks.

No keys, recordings, answer keys or production changes in this payload.
Proposed final commit subject when authorized: Evaluate classroom.

## Phase B — Meaning, language and context evidence (offline)

Added evaluation/classroom/meaning.py, evaluation/classroom/context.py and
tests/classroom_eval/test_meaning_context.py. The independently authored
private manifest has 20 contrast pairs × 2 meanings × 3 language forms = 120
text prompts, plus six ambiguity and six Romanized controls (132 total).
Development: 60; held out: 72 including controls. Pair-level split ensures
translations of one pair remain together. Languages: en-IN 42, hi-IN 45,
mr-IN 45. There are no participant recordings; speaker holdout is pending.
These data are an evaluation-side proposal, not a reviewed judge dataset.
Prompts and evaluator answer labels live outside the repo and must never be
added to RAG cards or shared with feature authors.

Run privately:

    python -m evaluation.classroom.meaning PRIVATE_MANIFEST.json
    python -m evaluation.classroom.meaning PRIVATE_MANIFEST.json --observations PRIVATE_OBS.json --review-registry PRIVATE_REGISTRY.json --output PRIVATE_REPORT.json

Observations are an array of case_id, outcome (ok/error/timeout/cancelled),
response (the v1 retrieval dict) and optionally reviewed_reply_language
(en-IN/hi-IN/mr-IN, only after independent language review). Registry contains
sense_map rows {domain,production_sense,evaluator_sense,reviewed:true} and
cards rows {card_id,domain,sense,source_id,source_label,source_url,text,reviewed:true}.
No implicit mapping: M3 identifiers must be reconciled by independent review;
source metadata/text must match the reviewed card. An unsupported expected
sense is counted as an abstention/miss rather than a successful answer.
An ambiguous request resolved confidently without clarification is wrong for
this rubric. No response or mapping is unverified rather than zero recall.
The output redacts question and answer text; each metric shows true, false,
unverified and reviewed denominator. Only release aggregate summaries.

The context oracle check_step(case,observation) accepts independent expectations
and captured before/after native snapshots: operation, session, expected_active_id,
expected_language, expected_scene/expected_code, preserve field list and optional
require_peer. Captures provide before/after, effects counts for idle selection
(speech_turns_allocated/audio_replays/synthetic_receipts), contextual error, UI
active ID after rejected event, and optional peer_before/peer_after. It tests v1
public fields, revisions, exact code lines and active line, same-domain restoration,
language-only preservation, stale/busy/wrong-session/delayed events, notes/viva,
reset/disconnect and peer state. The test doubles are synthetic, not production
events. No physical visual/audio synchronization claimed. Adapt actual exports on
the integrated SHA and report field gaps to M1/M4. No attempt at live RAG, no
credentials used, no model assets loaded.

Results: 22 new unit tests, 42 total classroom tests pass, 85 legacy evaluation
tests pass on hash-verified baseline subset, 1 Core importer smoke passes, static
frontend 6 pass with 1 browser-only group skipped; self-test passes. Manifest
validation passes, empty-observation dry-run reports 132 missing observations
and no verified accuracy. No measured recall/accuracy, actual context behavior,
or speech results. The full checkout/Git scope guard still requires the real
checkout. Next: Part 3 — reproducible noise mixer and speaker-scoring evaluation.

## Phase C — Noise, speaker and classroom microphone safety (offline)

Implemented the extended deterministic matrix, independent speaker/recognition
scorers and observed-effect hold oracle:
- evaluation/classroom/noise.py
- evaluation/classroom/speaker.py
- evaluation/classroom/recognition.py
- evaluation/classroom/hold.py
- tests/classroom_eval/test_noise_speaker_hold.py

The official 10 dB workload and bench.mix are unchanged. The extra matrix uses
whole-clip speech/noise energy, DC-centred noise, uniform shared gain to a peak
of 30000, PCM16 rounding, fixed keyed seed 42 offset (stable by clip and noise
type, identical across SNRs), and exact mixed WAV hash. Mix once, replay the same
file in all experimental arms; do not remix on the fly. Clean reference plus
20/10/5/0 dB per six noise types (fan, typing, classroom, echo, competing voice,
overlap). Post-quantization SNR is an estimate against the separately known
scaled clean reference, not physical room SNR; report reference samples
outside PCM16 if destructive interference requires it. Rights/consent is a user
attestation, not authentication. Store input spec, WAVs and manifests privately.

    python -m evaluation.classroom.noise PRIVATE_SPEC.json NEW_PRIVATE_OUTPUT_DIR

Spec: source synthetic or consented_recording; clips array of clip_id, path,
lang, device_route and consent_scope (required for consented recordings);
noises object keyed by all six names, each path and applicable consent_scope.
Synthetic category names are mathematical comparators and not real speech or
ambient recordings. Preserve actual per-condition recordings and routes for live
runs; an echo mix is not a calibrated acoustic echo cancellation measurement.

Synthetic generated matrix (2 non-speech tone clips, 6 synthetic disturbances,
4 SNRs + clean): 50 cases (48 noisy, 2 clean). Regenerated twice, all manifest
entries and WAV hashes identical, no clipped output samples, maximum absolute
pre-quantization SNR error 3.56e-15 dB and post-quantization estimated error
0.00003265 dB. Zero live recognition/speaker trials. No source material or audio
files in the delivery archive.

    python -m evaluation.classroom.speaker REDACTED_TRIALS.json PRIVATE_RUN_MANIFEST.json --output PRIVATE_REPORT.json
    python -m evaluation.classroom.recognition PRIVATE_CASES.json PRIVATE_OBS.json --arms off on --output PRIVATE_REPORT.json

Speaker rows extend frozen trials with mode (normal/hold/shadow/automatic),
lang locale, optional short_command, playback_cut, echo_present,
shadow_decision, shadow_decision_ms, reset_count, score_timeout_count. Actual
accepted decision and shadow prediction are separate. Null means unobserved or
abstained; target/other abstention counts remain explicit, and rates use all
attempts with that truth class. Short-command misses count explicit false
decisions; unknowns listed, never treated as success. Echo playback cuts and
bystander cuts count only confirmed playback observations. Continuous-run
manifest is an array keyed by sha and run_id with source, mode, lang,
device_route, valid_duration_s, coverage_complete, false_starts, bystander_cuts.
Duration must be measured and positive; event counters nullable. Rates include
only completely covered runs with the respective counter; condition-only
breakdown never invents a duration. Mixed-SHA aggregation prohibited. Never
attribute prevention to a shadow prediction. No model/biometric collection.

Recognition private case rows: case_id, wav_sha256, reference, terms. Observation
rows: case_id, arm, wav_sha256, outcome (ok/error/timeout/cancelled),
raw_transcript and corrected_transcript (nullable, separate). A mismatched hash,
missing row or invalid transcript remains visible. WER is whitespace-token
Levenshtein, CER is NFC/casefold Unicode-codepoint Levenshtein (normalized spaces
included); punctuation retained. Technical-term recall uses Unicode word
boundaries and the private annotated term list. Empty transcript is a measured
miss, null is unmeasured. Descriptive per-arm summaries may have unequal
coverage: do not compare as paired improvement absent complete comparable
pairs. Original bench remains official.

Hold check_hold(case, observation) consumes actual state captures and isolated
counter deltas. Case operation, session, request_seq where applicable,
open_turn_before, queued_tutor_audio, press_ack_pending. Observation before,
after (v1 classroom.state), effects counts new_turns, mic_pcm_samples,
pre_press_pcm_samples, speech_ends, playback_cuts, rendered_tutor_samples,
stale_rendered_samples; for timeout/reconnect/lost focus explicit input_connected,
ui_protected; timeout restart_required; pending press release_sent_immediately.
Explicit scenarios closed input, delayed score, fallback while closed,
release, duplicate release, busy, stale/wrong-session, timeout, reconnect and
lost focus. Missing counters are unverified; no production worklet is modified.
The oracle's fail-closed input_gap/fallback cases are for scenarios where hold
is intended to be closed; do not generalize these fixtures to ordinary mode.
Observed worklet timestamps are not acoustic silence.

Results: 26 newly added Phase C tests, 68 total classroom tests passing;
85 legacy evaluation tests pass on pinned hash-verified baseline subset,
Core export smoke passes, frontend static 6 pass/1 browser group skipped,
scorer self-test and meaning manifest validation pass. 50 synthetic matrix
cases generated twice with identical hashes. Actual microphone/speaker
classification, raw recognition, classroom controls, provider performance and
physical acoustic measurements unverified. Full pinned checkout and actual
scope checker pending as before. Next: Part 4 calibrated timing/official suite
compatibility.

## Phase D — Calibrated acoustic and official paired benchmark (offline)

Added evaluation/classroom/acoustic.py, evaluation/classroom/official.py and
tests/classroom_eval/test_acoustic_official.py. Original bench.py, suite.tsv,
evaluation.dataset, release_check and replay are unchanged. Run actual official
suite only on a pinned reviewed candidate with consent and stable settings.

### Practical physical recording procedure (not yet performed)

1. Obtain participant consent; use a quiet controlled room before repeating in
   the auditorium. Record candidate SHA, OS/browser/provider/model/voice/VAD
   settings, audio interface, input/output rates, routes, AEC/noise suppression
   state and device details. Keep private recordings outside Git.
2. Use an external multichannel recorder/audio interface with a shared sample
   clock: one close microphone next to the tutor speaker for real emitted
   sound, one participant microphone/reference for identifying interruption,
   and ideally a wired tutor line-out/reference for recognizing tutor-only
   waveform. A line-out alone excludes speaker/room delay and is not proof of
   audible timing. Disable automatic processing on external measurement
   channels (not necessarily the app's mic). If the tutor cannot be isolated
   from student voice reliably, mark acoustic measurement unavailable; do
   not treat a mixed microphone RMS drop as tutor silence. Record echo and room
   tail, inspect capture for clipping, and account for path delay.
3. Generate >=3 synchronized reference markers spanning each run (beginning,
   during and end), with independently logged monotonic event times and
   corresponding exact capture frame positions. A hardware shared-clock marker
   channel or validated loopback synchronization bridge may be used. Measure
   marker/capture path latency separately and include its uncertainty. A marker
   planned by setTimeout but not observed on both clocks is not alignment.
   Confirm monotonicity, calibration residuals, drift and offset; reject
   extrapolation. Validate marker alignment and tutor signal threshold through
   recorded samples and an independent observer. Do not subtract unmeasured
   baseLatency/outputLatency or equate browser getOutputTimestamp() with actual
   speaker output. A validated output timestamp requires external validation,
   including actual acoustic delay, on the same setup and configuration.
4. From the capture, preserve the physical speech onset and accepted
   vad.speech_start timestamp separately; for TTFA capture vad.speech_end to
   first sustained tutor signal. Use a private isolated tutor-output acoustic
   channel (not unreviewed mixed audio), normalized PCM16 mono 8 kHz or higher.
   Preserve original multichannel evidence outside the repo. Annotate start,
   threshold, output activity, observation end and post-cut interval manually.
   Require at least 50 ms quiet, monitor >=500 additional ms and inspect the
   entire supplied remaining interval through the end of the canceled output
   for bleed; do not confuse next-turn playback with old output. If a signal
   is already quiet just before accepted VAD, do not infer a zero cutoff.
5. Use the following CLI. Its 5 ms RMS blocks and 10 ms sustained first-audio
   criterion introduce a documented resolution component in the uncertainty.
   Use the beginning of the first qualifying block as the reported onset or
   silence. This is threshold-dependent; manually confirm weak tails and
   short first sounds. The alignment fit uses a 5000 ppm drift sanity bound
   and max residual + declared path/marker uncertainty + block width/sample
   resolution. This is not a statistical confidence interval.
   Keep each attempt's full raw capture and SHA, private analysis spec hash,
   attempted/failed IDs and exact event trace for audit.

    python -m evaluation.classroom.acoustic PRIVATE_TUTOR_CAPTURE.wav PRIVATE_SPEC.json --output PRIVATE_ANALYSIS.json

Private spec fields: source physical or synthetic, mode ttfa/cutoff,
measurement_source loopback or validated_output_timestamp (only after real
external acoustic verification), candidate_sha, attempt_id, session, turn,
anchors array of {event_ms,capture_frame}, path_uncertainty_ms,
anchor_uncertainty_ms, threshold_rms, silence_duration_ms >=50,
bleed_monitor_ms >=500, observation_end_ms, vad_end_ms (TTFA) or
accepted_vad_ms (cutoff), optional physical_onset_ms before accepted VAD,
isolation_reviewed, threshold_reviewed, capture_consent, acoustic_output,
echo_reviewed, reviewed (all independently verified before true).
The analyzer stores capture/spec SHA and identity fields. A nonphysical,
clipped, short or unreviewed trace leaves measured_ms null. Exit 2 on
unverified analysis; 0 only indicates supplied evidence passed structural
checks, not actual unaided physical verification.

### Official paired workload

Use evaluation/recording.md, evaluation/live_checks.md, evaluation.dataset
and original suite exactly. Obtain 20 consented Hindi/Marathi recordings
(10 each; 25 distinct annotated terms) and noisy environment rights. Prepare
the original 10 dB whole-clip mixture via the unchanged dataset tool and
record checksum. Do not substitute the extended synthetic matrix. Repeat
identical mixed WAV bytes in both arms; await acknowledged confirmed term
lists and matching session/revision before recording/passing audio.
Alternate order as prescribed in manifest. Keep shared settings identical,
including provider/model, VAD, speaker, cache policy, network/route.
Shared settings hash excludes only keyterm arm toggle, arm ordering, session ID.
Preserve raw final STT apart from corrected text and explicit timeout/error/
interruption statuses. Retries must be retained in private logs rather than
replacing a failed planned attempt. Run live mic separately from replay; the
official wrapper intentionally refuses to promote replay to live evidence.
Transport replay may still report diagnostic recall and first PCM separately.

    python -m evaluation.classroom.official PRIVATE_DATASET_MANIFEST.json PRIVATE_EVIDENCE.json --output PRIVATE_SCORE.json

Private evidence fields: source live/replay/synthetic, candidate_sha,
manifest_sha256 (actual file SHA-256), turns array, interruptions array,
interruption_plan array, rapid_double_interruption_reviewed.
Turn records: attempt_id, session, turn, id (official question ID), arm off/on,
sequence (observed order), status ok/pending/timeout/error/interrupted,
candidate_sha, wav_sha256, settings_sha256, requested_terms, confirmed_terms,
revision, ack_revision, ack_session, ack_before_audio, raw_transcript,
corrected_transcript, stale_frames (actual rendered stale sample frames, not
packet drops), acoustic (the acoustic analysis bound to this attempt). Empty
raw transcript remains incomplete under original bench convention. Only the
on arm contributes to official audible TTFA and its stale-observation gate.
Never derive confirmation from expected hints. Plan interruption attempt
IDs before capture, cover both languages × early/middle/late plus explicitly
reviewed rapid double interruption groups. Plan row attempt_id, language,
phase, optional rapid_group. Interruption observation includes the plan
identity, attempt_id/session/turn, status, candidate_sha, accepted_vad_verified,
tutor_playback_active, stale_frames, acoustic. Use separate isolated attempts
and unique session/turn IDs, not the same turn as a TTFA attempt. Rapid double
review must confirm actual rapid successive cuts on device in trace, not just
two labels. A known bad measured cutoff >=300 ms, late bleed, stale frames,
or explicit timeout/error fails. Unknown stale observations, incomplete
coverage or uncertainty crossing a threshold with a nominal sub-threshold
value blocks a pass. Report nearest rank and legacy linear percentiles
separately; require both percentile conventions including uncertainty for a
conservative promotion. The original 25-term recall is computed by bench only
from valid paired raw STT. No numeric recall threshold is specified by kit;
coverage and measured recall are separate. The full original release_check
remains required (noise windows, visual sync, token ablation, network, clean
checkout, unseen microphone trials).

### Verification and blockers

19 new tests, 87 classroom total pass. The initial cutoff-boundary test used
an impossible physical-onset-to-silence duration shorter than accepted-VAD
cutoff; validator correctly rejected it. Corrected the synthetic fixture
chronology, preserved first failure log, rerun passed. Acoustic CLI synthetic
90 ms candidate returns exit 2, measured acoustic null; original bench CLI
bridge verified 20 questions/25 terms and returns exit 2/unverified for
synthetic-only evidence. No official acoustic samples or live recognition.
Legacy evaluation 85 pass (verified base subset), Core export 1 pass,
frontend static 6 pass / browser-only 1 skip, scorer self-test passes.
All physical-labelled unit records are fabricated validation fixtures; never
use their pass path as release evidence.

Blockers: actual locked integrated SHA, consented 20 real utterances plus
rights-cleared noise, enrolled/consented participant(s), a real external
recorder/synchronized reference marker channel and tutor isolation, independent
calibration and source review, live service credentials configured privately,
and full local pinned checkout. No host device is available here, and no audio
recording or API calls were performed. Next: Part 5 token/visual evaluation.

## Phase E — Token utilization and visual synchronization (offline)

Added evaluation/classroom/tokens.py, evaluation/classroom/visual.py and
tests/classroom_eval/test_token_visual.py. Existing attempt_import,
token_eval, visual_sync and all production files are unchanged. The new token
wrapper uses the real Core snapshot importer and the existing 30-turn
workload/scorer (10 local, 10 conceptual, 5 viva, 5 notes; three logical
sessions), rather than reimplementing provider usage math. Tests exercise
actual pinned Core Session objects with manufactured totals, not calls to
Sarvam or any other provider.

### Matched token ablation

1. Freeze the same candidate SHA, workload file bytes, inputs/order, three
   logical sessions in each arm, provider, model, hardware, common settings
   (excluding only deliberate baseline/optimized routing changes), cache
   policy, rubric and independent quality review. Use fresh runtime sessions.
   Record actual order and cache handling. The extra input manifest checksum
   should cover input files, preprocessing and order; never derive from real
   tokens. Do not infer requests from local answer text.
2. Build original baseline and optimized templates via token_eval.template
   (see evaluation/token_protocol.md), populate statuses, actual routes,
   elapsed time, independent grade; leave attempts null for importer. Capture
   latest finalized Core snapshot per runtime session and flat attempt export
   inside that snapshot (including retries/failures/cancellations). Do not
   double-append provider records. The Core ledger is bounded, so collect each
   session before opening unrelated sessions. Map each workload ID to actual
   session and turn, complete=true only after closure and reconciliation.
3. Private evidence object for each arm: candidate_sha, arm, source
   synthetic/live, common_settings_sha256 (same settings_hash as original arm
   template), cache_policy, input_manifest_sha256, run_id (unique per arm),
   capture_complete_reviewed, quality_reviewed_independently, mapping array
   (workload_id,session_id,turn_id,complete), snapshots array with session,
   revision, evaluation_mode, token_ledger, token_attempts. Three logical
   sessions must not merge/split, runtime turn order must increase as in
   frozen workload. No runtime session reuse between arms. Unmapped Core
   ledger rows or duplicate/foreign snapshots rejected; isolate the workload
   before exporting. Capture attestations are operator-reviewed, not proof
   of live activity. Preserve incomplete attempts in aggregate diagnostics,
   not as verified bypass. Mixed-model fallback separately summarized, with
   no comparable savings result. Missing totals remain null; cached/reasoning
   are subcounts, never added to provider total. Failed/completion-regressed
   turns and unreviewed quality block the verified savings goal. Even if both
   arms fail the same turns, do not certify successful workload completion.
   The original scorer separately reports costs when supplied; extra TTS/STT
   requests and costs must be measured and reported separately.

    python -m evaluation.classroom.tokens --workload evaluation/token_workload.example.json --baseline PRIVATE_B.json --optimized PRIVATE_O.json --baseline-evidence PRIVATE_B_EVIDENCE.json --optimized-evidence PRIVATE_O_EVIDENCE.json --output NEW_PRIVATE_REPORT.json

Exit 0 means supplied reviewed live evidence was comparable, not independent
proof. Synthetic or incomplete evidence exits 2. The >=50% savings criterion
is a separate team aspiration. The output includes the original comparison
when comparable and sanitized aggregate model/attempt diagnostics even if a
comparison is blocked.

### Visual playback/paint oracle

Export existing save visual evidence, preserving raw normalized event order,
session, turn, clause, clock_id, source, time_ms (see static/hud.js). No change
to the browser exporter. Separate private predeclared plan rows:
{session,turn,clause,paint_required,context_revision?}. Required paint is for
a clause intended to be displayed; suppressed if it must never be shown
(e.g. canceled before it becomes visible); do not infer expectations from
observed paints. Do not mark legitimate pre-cut delivered frames suppressed.
Use a capture adapter for context revision on visual.paint (old HUD lacks
this field: optional expected revision becomes unverified unless actual field
captured). Capture session.reset/disconnect explicitly; after reset/reconnect
use a distinct trace epoch/session rather than guessing a reset boundary.
Checks: stale/foreign session, stale turn and clause, post-cut/complete paint,
paint before start, duplicate paints, missing expected/required paint,
unexpected suppressed paint, stale/missing revisions and clock/source mismatch.
Duplicate terminal server/browser notifications are diagnostic; do not count
them as new physical cuts. Existing visual_sync output retained as comparator.

Physical synchronization needs synchronized capture of actual displayed scene
(e.g. external high-frame-rate camera/photodiode linked to known visual marker)
and actual tutor speaker audio on a common calibrated clock. Record actual
clause identity, expected revision, visible/audible timestamp, uncertainty and
raw capture/calibration SHA-256 privately. Screen capture/rAF or software speaker
timestamp alone is not physical skew. Each physical row: session,turn,clause,
candidate_sha,source physical,reviewed,clocks_aligned,display_identified,
tutor_identified,capture_consent,capture_sha256,calibration_sha256,clock_id,
visible_ms,audible_ms,uncertainty_ms. A matching observed paint is required.
The signed difference is visible minus audible; report absolute p50/p95
nearest-rank; conservative physical goal upper bound p95 <=100 ms only when
complete, reviewed live source, no stale/race defects. Legacy proxy linear
percentiles remain separate. Missing fields and hardware are unverified.
Do not claim optical/audio verification from a synthetic source.

    python -m evaluation.classroom.visual --trace PRIVATE_TRACE.json --plan PRIVATE_PLAN.json --physical PRIVATE_CAPTURE_ROWS.json --candidate EXACT_SHA --source live --output NEW_PRIVATE_VISUAL_REPORT.json

Exit 2 for unverified physical goal, 1 when observed live gate fails, 0 for
complete structurally reviewed live evidence. Actual physical claims require
independent capture review. Raw reports with runtime identities stay private;
publish only reviewed redacted aggregate summaries.

### Verification and current state

23 new unit tests (110 total classroom) passed using verified pinned baseline
modules via PYTHONPATH. Actual Core Session fixture 30 baseline + 30 optimized
turns with 3 sessions per arm: manufactured total 3000 vs 600 tokens
(80% synthetic savings), 10 optimized verified local no-request turns within
fixture, cached/reasoning not double-counted. Unknown counts, mixed fallback,
partial logs, retries, cancellations, errors, input/cache mismatch, capture
attestation, quality regression tested. No provider calls or actual token
measurements. Separate normalized visual fixture 55 ms rAF/output mapping
proxy, zero physical visual samples. Stale/interrupted/cross-session/revision
and uncertainty checks tested. Both synthetic wrapper CLIs exit 2 as intended,
live results remain null. 85 legacy evaluation tests, Core export smoke,
6 frontend static checks, scorer self-test pass; browser-only group skipped.
Full checkout/true scope guard pending. Next: Part 6 integrated candidate
regression and final readiness checks, subject to actual reviewed SHA.

## Phase F — Provisional integration regression (19 December 2026, IST)

**Not an integrated acceptance pass.** Remote main and
integration/blush-classroom both pointed to
79698be0fffbc4def805f2f360600035d481a025. The feature/classroom-eval
branch remained at 65a3f4e89506eeee3b68f90d2a1bf99d25beac64. The
candidate was 11 commits ahead of the pinned base, with 13 changed UI paths
only. Context memory, STEM retrieval, classroom audio and several fixes
diverge; their code is not in this candidate. No branch was modified.

| Branch | Exact observed SHA | Candidate relation |
| --- | --- | --- |
| feature/context-memory | 077df05d98706f720160af991e3c8ba2c325624e | diverged |
| feature/stem-rag | 5e1a979532a7f11e22fbc38d2c8f7aba30978fe4 | diverged |
| feature/classroom-audio | da9b82e4acc4293a47564e16eb92ceb335c91f22 | diverged |
| feature/context-ui | 3b1291f18055310d39a91df50d41dc6697684fd0 | candidate ahead |
| feature/context-ui-polish | 122df5b6dec364bc1a0ae92842032486f0028421 | candidate behind |
| fix/context-routing | 6b5e76e3683bc8e6b6936dc210118353398e49c8 | diverged |
| fix/domain-safety | dc1765894ae252c2a619a575bb0ad4309a18db29 | diverged |
| fix/frontend-recovery | cda10bd2262fc2f1b77ab78cd7e4ebba3a9a5226 | candidate behind |
| fix/handsfree-audio | 921ca54c1e5a478b06baba3d282b2ce85443810c | diverged |
| fix/retrieval-quality | b7dd437685a997d25e459ba5664f4741690b400d | diverged |

Recovered 116 exact Git blobs in a new isolated source snapshot, including
known test paths and all 31 changed paths since earlier snapshot 33392d3.
Each fetched blob matched its Git SHA. Not a complete clone, no Git metadata;
test inventory is based on that older snapshot and compare delta. The six
available model files separately matched the verified manifest's byte
counts and SHA256. WASM binary was missing. Python 3.12, Node 24; Windows
PowerShell/Python 3.11 launcher tests could not run. Installed declared Pint
0.25.2 and socksio 1.0.0 into private dependency directory, not production.

| Suite | Passed | Failed | Skipped | Exit |
| --- | ---: | ---: | ---: | ---: |
| Classroom independent | 110 | 0 | 0 | 0 |
| Core (final rerun) | 109 | 0 | 5 | 0 |
| Speech (rerun) | 70 | 0 | 0 | 0 |
| Legacy evaluation | 85 | 0 | 0 | 0 |
| Importer focused repeat (subset of above) | 9 | 0 | 0 | 0 |
| Frontend Python routes (rerun) | 2 | 0 | 0 | 0 |
| Core export synthetic | 1 | 0 | 0 | 0 |
| Node audio scripts (script-level) | 8 | 0 | 0 | 0 |
| Static UI smoke | 6 | 0 | 1 | 0 |
| Classroom frontend VM fixtures | 47 | 0 | 0 | 0 |
| Physical/live trials | 0 | 0 | unverified | not run |

Initial core/speech/frontend module errors: missing Pint; initial core rerun
15 error records due to missing socksio on environment SOCKS proxy. After
installing those dependencies, repeat suites passed without any product
edits. Raw failing logs preserved. Browser fixture exited 1 at Chrome
availability assertion (system executable missing, shell wrapper returns 127).
Neural browser smoke exited 1 at file preflight (missing WASM; initial run
also missing license files). These are environment blocks, not product
assertion failures. Real browser checks, inference and 5 Windows launcher
checks remain pending. No calibrated data was collected.

Commands from candidate root with local dependency path supplied as needed:

    python -m unittest discover -s tests/core -v
    python -m unittest discover -s tests/speech -v
    python -m unittest discover -s tests/eval -v
    python -m unittest discover -s tests/frontend -v
    python -m unittest discover -s tests/eval -p test_attempt_import.py -v
    python -m evaluation.check_core_export
    node test_audio.js
    node tests/audio/cancellation.js
    node tests/audio/clauses.js
    node tests/audio/frames.js
    node tests/audio/neural.js
    node tests/audio/resilience.js
    node tests/audio/stress.js
    node tests/audio/vad.js
    node tests/frontend/design_smoke.js --static-only
    node tests/frontend/classroom/run.js
    node tests/frontend/classroom/browser.js /path/to/working/chromium
    node tests/audio/neural-smoke.js /path/to/working/chromium

For classroom tests add the additive Member 5 payload at the approved paths
in a separate test checkout, then run classroom discovery. In this source
snapshot the evaluator path was supplied via PYTHONPATH and no production
file was altered.

### Reproducible integration gaps (not defects attributed to unmerged code)

- Prem/context-memory owner, P0: fake recognition + real backend WebSocket
  returned ready.features = {"modes":true,"hints":true}, no context_v1;
  Session().snapshot() has no context. UI hides its topic panel in this case.
  Expected for integrated build: ready.features.context_v1, validated
  session/turn/context revision snapshot; context.select with exact IDs,
  stale/busy errors and confirmed restored state. No genuine context on/off
  or A-B-A tests can pass as integrated feature evidence here.
- Audio owner, P0: using tests/audio/fixture.js send classroom.query,
  then classroom.set with v=1 seq=1 mode=hold held=false. Actual production
  worklet returns zero classroom.state receipts to both. Expected:
  versioned ACK, correct mode/held/seq/status, closed capture until accepted,
  exactly-once release, no stale reactivation. VM frontend assertions only
  cover mocked ACKs. Normal legacy playback tests pass; actual hold and
  speaker gate remain unavailable on this snapshot.
- Retrieval owner, P0: candidate is 4 commits behind the diverged stem-rag
  branch; no integrated RAG implementation present. Need actual reviewed
  candidate with off/lexical/hybrid paths, source IDs, confidence fallback,
  and no confident wrong sense. Private meaning matrix cannot establish
  retrieval quality without actual outputs.
- Console owner/Prem, P1: candidate lacks descendant UI polish and recovery
  branch changes; request exact reviewed combination, rerun browser fixture.
  Not a claim that those branches have failed.

Native/Indic adapters, token imports, legacy failure/cancellation/stale and
session-isolation cases are exercised by successful offline suites. Classroom
context on/off, RAG off/lexical/hybrid, normal/hold integrated behavior,
speaker shadow/auto, real multilingual provider evaluation and concurrent
classroom session tests are still blocked. Existing mock fixture passes
cannot cover them. True kit scope guard requires a Git checkout; manual
allowlist inspection only. No stage/commit/push/merge.

**Next:** Prem supplies exact reviewed integrated candidate SHA and assures
context/RAG/audio/UI contracts present. Repeat Part 6 on exact checkout,
run actual kit scope guard, full browser/launcher and hardware checks,
then Part 7 final evidence. Existing Part 1–5 code is ready for review,
not production certification. Preserve raw data locally and obtain consent.

## Phase G — Final independent evidence and publication review

19 December 2026 (IST). Final independent handoff prepared. Ref recheck:
main and integration/blush-classroom still 79698be0fffbc4def805f2f360600035d481a025;
feature/classroom-eval still 65a3f4e89506eeee3b68f90d2a1bf99d25beac64.
The 110 classroom tests and scorer self-test were rerun against the exact
verified candidate subset and exited 0. All 116 candidate blob hashes
reverified; all 19 evaluator/test files match their Phase E SHA256 hashes.
One documentation file was extended. All 20 payload files are in the allowed
paths. The actual kit Git scope guard and staged diff check are blocked
because this is not a complete Git clone; no staging was performed.

Deliverables contain only the owned source/tests/synthetic example/document,
redacted aggregate checkpoints and diagnostics. Private answer keys, audio,
credentials, provider records and raw human transcripts are excluded.
The final independent review is complete; integrated acceptance and publication
are not. Do not enable experimental flags, modify production code, or replace
the official release checker based on this evidence.

Proposed final commit when explicitly authorized: **Evaluate classroom**.
Use the actual dedicated feature/classroom-eval checkout, verify pinned base
and remote history, check existing status, copy only the approved payload,
rerun all checks and the kit scope guard. Inspect the actual diff before
staging these exact owned paths. If appropriate stage and commit once after
approval; push only with explicit authorization, using a normal push.
Never force-push or merge; Prem owns integrated candidate assembly.
Rollback before publication: preserve the payload and leave the isolated
snapshot unused. No runtime configuration or server changes to roll back.

Final release verdict: NOT VERIFIED. Obtain reviewed integrated SHA, real
browser/model assets, consented Hindi/Marathi noisy corpus and calibrated
speaker capture, actual paired retrieval/token/visual/recognition evidence,
then rerun the existing release gate. Keep invalid and missing samples
explicit. The report is a handoff, not certification of ED-02 latency gates.
