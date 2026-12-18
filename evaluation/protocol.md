# Aaroh ED-02 evidence protocol (Member 05)

Status: protocol prepared; live results pending. Keep private recordings, raw
traces and participant identifiers outside Git (evaluation/private/ or clean/).
Never use evaluation inputs as runtime answers, tune on the scored set, or
substitute a synthetic result for a microphone measurement.

## Recording and paired recognition

- Freeze the supplied suite.tsv: 20 IDs, 10 hi, 10 mr, 25 unique target terms.
- Obtain consent and use pseudonymous speaker IDs; prefer at least four consenting
  speakers. Record clean/01.wav through clean/20.wav and noise.wav, mono PCM16
  at 16000 Hz. Noise must not contain identifiable private speech.
- Fill manifest.example.json as a private copy with sizes, durations, SHA-256,
  source, consent scope and separate dev/evaluation split. No public audio
  unless rights and consent permit it. Document permitted spelling variants
  before testing; default matching is normalized whole English tokens.
- Run python bench.py mix (seed 42, 10 dB whole-clip SNR before quantization).
  Set --output to a fresh directory for a new run. Inspect for clipping and
  truncated utterances. Preserve identical mixed bytes for both conditions.
- Use fresh benchmark sessions, alternate off/on order by ID, wait for vocabulary
  acknowledgement and use a general topic glossary, not the answer labels.
  Keep device, network policy, provider models and language mode fixed.
- Save the raw final transcript (not LLM-corrected) for both conditions. Null
  means missing; an empty transcript is treated as missing by the starter-compatible scorer.
  Document no-response and empty-final errors separately. Review extra terms as
  potential false positives. Recall uses 25 target occurrences; report coverage
  separately if incomplete.

## Measurement and trace contract

For each candidate store candidate SHA, device, browser, provider settings,
audio route, connection mode, session/turn/clause IDs, monotonic clock ID, voice
boundary, playback timestamps, output calibration and timing source.
For every enabled trial set status ok only after it completes, or timeout/error
if it fails. Leave unmeasured values null. Use TTFA from speech_end to first
meaningful audible output; record endpoint detection delay separately.
For interruptions record every attempt in a separate JSON array (example below);
set all legacy row cut_ms fields null when supplying that array.

    [{"attempt_id":"int-01","cut_ms":null,"stale_frames":null,"status":"pending"}]

Cutoff is speech_start to old audio silence (at least 50 ms continuous silence,
plus check for late return). Count rendered stale samples/frames separately
from dropped obsolete network packets. Coordinate calibrated browser output
time and external loopback with member 02. Compare only timestamps on the same
monotonic clock after calibration; do not use queue estimates as audible times.
If unavailable keep measurement pending. Test early/mid/late, both languages,
rapid double interruption and delayed network. Count failures and all attempts.
The official cut threshold is strictly less than 300 ms; p50 and p95 TTFA
strictly less than 900 and 1500 ms. Partial percentiles are diagnostic only.

Use python bench.py score <private-results.json> --interruptions
<private-interruptions.json> --source live (one line). This scores supplied rows;
it cannot verify your measurement provenance. Exit 0 means all numerical
checks and paired coverage complete, 1 means timing/stale failure and 2 means
pending/incomplete. A numeric pass does not alone establish stage readiness.

## Noise, recovery and token comparison

Record 120 seconds of ambient noise and another 120 seconds with tutor speech;
report false VAD starts/min and missed short corrections. On a separate dev
set test 512/256/128 kbps, +100 ms RTT, jitter and 3-second outage on actual
upstream WAN; a browser-only limiter may not affect provider traffic. Record
recovery, lost turns and late playback. Test offline with network disabled
and report actual capability; text-only is partial fallback.

For efficiency compare same model/configuration and a separate 30-turn workload
(10 local commands/value edits, 10 conceptual follow-ups, 5 viva, 5 notes/revision).
Alternate baseline/optimized order, record correctness, input/output/provider
total usage, retries, cancellations and excluded speculation; missing usage is
unknown, not zero. Avoid double-counting cached/reasoning subcategories.
Token savings = 100*(baseline total - optimized total)/baseline total.
Bypass rate = 100*turns with no LLM request/all turns. Report billing and
list-price estimates separately. No savings claim with unmatched workloads.

## Freeze and release
Member 05 tests the integrated candidate supplied by Prem. Keep exact tested SHA,
software versions, raw private logs and permitted sanitized summaries. Repeat
affected tests after any behavioral change. Record actual coverage, limitations
and failed inputs. Prem owns integration, final tag and release; no evidence
branch alone can establish live success.
