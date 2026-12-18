# Integrated candidate checklist and evidence consolidation

## Earlier pre-integration snapshot (18 Dec 2026)

Superseded source observations: see candidate_handoff.md for the latest
immutable branch heads, timeout investigation and specific contract gaps.
The execution checklist below still applies.
No locked integrated candidate or real audio recordings were available at the
time of this preparation. Main was still on 74515fbd60e32651e174ced5537e69fb3ba907d1
when inspected. The following are READ-ONLY branch observations, not failures
from a merged live test:

- Core: 528b0000dc4717d5681b08a69908b96c6ca9a524. Terms ack returns confirmed
  terms/revision; backend first PCM is explicitly diagnostic, not audible TTFA.
  Session usage snapshot contains aggregate input/output/total and unknown
  counters, but the matched token scorer needs per-turn complete attempts
  including cancellations/retries, model/provider and usage. Request these
  from core/speech owners or collect equivalent verified logs.
- Speech: a5ab697127e419132533e0c8ac27ddfb2c543b87. glossary.json has circuits,
  graphs, calculus, signals. suite.tsv uses graph, complexity, circuits,
  algebra, calculus, signals, probability, ml. Obtain independently curated
  general topic terms for complexity/algebra/probability/ml and an explicit
  graph/graphs mapping from the speech owner; do not derive hints from targets.
  The runner checks exact topic keys and refuses an incomplete glossary.
- Console: 4bd4fd016332c51940100994609d28554d38ad56. HUD offers normalized
  visual-evidence.json export with browser clock and session/turn/clause IDs,
  compatible with visual_sync.py. The timestamp is a paint proxy/estimated
  output mapping; verify against real playback. Do not promote buffer
  estimates to official measurements.
- Duplex: 83f1f290070a0bcf180e2339cbd7e16515c9d060. Worklet has receipt/frame,
  queue and stale-packet stats; actual audible stale audio and cutoff still
  require independent observation/calibration.

## Execution after Prem supplies the locked candidate

1. Verify SHA and candidate environment, clean clone, install pinned
   dependencies and run all owner test suites. Confirm a live unseen question
   in each language. Record browser, device, audio route, RAM/GPU, provider
   config, network, cold start, exact commands and version outputs privately.
2. Obtain consented recordings and complete dataset manifest via recording.md.
   Use exact same mixed bytes in paired off/on trials; await confirmed terms.
   Preserve raw transcripts and failures. Run run_eval.py for transport
   diagnostics and separately collect calibrated live speaker-output timing.
3. Collect all 20 calibrated enabled TTFA values, and all interruption attempts
   early/mid/late in both languages, rapid double interrupt, VAD onset,
   old-output silence >=50ms and no late bleed. Capture actual rendered stale
   frames (not dropped packets). Use explicit timeouts/errors/nulls.
4. Record 2 minutes ambient and 2 minutes tutor playback background noise.
   Count false triggers and missed short corrections. Run extra network cases
   512/256/128kbps, +100ms RTT, jitter, 3-second outage, offline, logging failures
   and degraded modes honestly. Do not claim unsupported offline voice.
5. Export visual-evidence.json from the browser, validate normalized trace
   with evaluation.visual_sync, compare enabled/disabled dev questions and
   confirm correct frozen state and notes after interruption.
6. Run the separate 30-turn token protocol and review quality against both arms.
7. Copy release.example.json to evaluation/private/release.json. Populate rows
   with actual scorer input, interruptions with actual logged attempts, visual
   and tokens with summaries plus source="live" only when measured. Set flags
   only after real verification. Source references must resolve to private
   trace or approved summary evidence. Calibration reference is the external
   audio check; candidate SHA, manifest hash refer to the tested artifact.
   For each interruption include language hi/mr, phase early/middle/late,
   measured cut_ms, stale_frames, source loopback or validated_output_timestamp,
   silence_duration_ms and late_bleed. If not verified use null.
   Network cases: 512kbps, 256kbps, 128kbps, rtt+100ms, jitter, outage-3s, offline;
   status pass/fail/degraded/pending. Durations and false_starts for ambient
   and playback; correction attempted/missed counts. All required measurements
   stay pending until actually completed.
8. Run:
   
       python -m evaluation.release_check evaluation/private/release.json

   Exit 2 means incomplete/failed evidence; exit 0 only means complete for
   independent review. The checker cannot certify actual playback or
   identities. Team visual and token aspirations remain distinct from
   official latency cutoffs; network failures should be reported even if
   network test coverage is complete. Keep raw traces private and report
   actual coverage. Prem controls merge/tag/freeze; never tag from this branch.
