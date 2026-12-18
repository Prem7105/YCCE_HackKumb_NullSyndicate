# Classroom hold-to-talk v1

## Local physical validation dashboard

From the checkout root run `node tests/audio/classroom/dashboard/server.js`
and open [the audio lab](http://127.0.0.1:8102/) in Chrome. Stop a foreground
server with Ctrl+C. The server binds only to loopback and serves a fixed
list of files, with no upload endpoint. It uses the existing duplex worklet,
Silero worker and local ONNX assets. No provider or API key is involved.
Use headphones for setup or a comfortable speaker volume for echo testing.
Only include participants who consent.

Start microphone grants access to the chosen device. The stream stays
disabled until the v1 handshake succeeds. In hold mode the pre-gate waveform
and RMS remain live after the closed ACK so you can challenge the worklet
gate with real sound. The page discards mic packets. Stop releases the track,
worker and context. Stop before changing the input or output selection.
Chrome may reveal device names only after permission. Without output routing
support, select the speaker in the operating system.

Pick a guided condition and its requested mode, then begin. Playback requires
a completed local speech turn. If prompted, say a short warm-up sentence and
pause or release **before** starting the measured attempt. The tutor clip is
original text synthesized in memory by Windows System.Speech. If unavailable,
choose a permitted local speech file. Only its first channel and up to 45 s
are used. Flush sends the existing provider-failure command and cancels the
current generation. Another completed turn is required before replay.
Test failure terminates the live worker and reports a bridge error. Retry
neural explicitly requests a fresh epoch. Reconnect replaces the whole
session. The page starts no test automatically.

Confirm the actual stimulus and review label before finishing each trial.
The automatic labels compare detected starts with one expected student start,
two for rapid interruptions and none for nonstudent trials. They do not
identify speakers. Mark mistakes manually or exclude an invalid attempt.
Mixed or unknown stimuli are unscored by default. Repeat a step as needed.
The table shows the 12 most recent attempts. All saved trials remain in
memory, up to 500. Export before reloading.

- Trials JSON uses the M5 v1 array with separate event IDs for rapid attempts.
  It retains invalid rows, null missing measurements and a dirty run marker
  where applicable. Downloaded files belong outside the checkout.
- Details JSON retains per-trial conditions, processing settings, relative
  durations, fallbacks, decision frames and cut observations. CSV combines
  timings with review fields. Trial-level totals repeat on multi-event rows.
  No audio, device names, session IDs, transcripts or embeddings are exported.
- The report excludes invalid trials. Median averages the central pair for
  even counts. P95 uses nearest rank. Worst is the largest signed value.
  Detection is candidate to accepted frame. Software cancellation is first
  silent sample minus accepted frame. Browser estimates add base and output
  latency when available. Negative software deltas are preserved.
- A pass-through worklet after the production renderer retains only two
  seconds of nonzero flags. It counts nonzero samples over the 1,024 frames
  (64 ms) starting at cut frame plus offset. A missing observation stays
  null. Only verified zero-residue cuts enter cut timing summaries. This
  check has no visibility into the speaker or room. All calibrated acoustic
  fields remain null.

Run `node tests/audio/classroom/dashboard/check.js` for reporting and tap
tests. Run `node tests/audio/classroom/dashboard/smoke.js` on Windows with
Chrome and a local system voice for the isolated browser check. It uses a
fake capture device and synthesized input with muted output. Those runs
provide no physical classroom evidence.

### Phase 7 physical retest

Keep the original 19-trial export. Use a fresh tab at
[127.0.0.1:8102](http://127.0.0.1:8102/) with the same laptop, speaker
volume, tutor clip and microphone position throughout. Choose **Hands-free**,
**Neural · Silero** and **EchoGuard**. Start the microphone and wait for
**Ready** and the open gate acknowledgement. Record one attempt per row.
Use **Begin trial** and **Finish trial** for each. Select conditions directly
from the menu. Keep unexpected starts and misses in the report.

| Guided trial | Action | Expected result |
| --- | --- | --- |
| Silent room | No speech or typing for 10 s | No starts |
| Fan noise | Fan on, no speech for 10 s | No starts |
| Tutor speaker echo | Stay silent through playback and 4 s afterwards, even if cut | No starts or cuts |
| English interruption | During playback say “Wait, please explain that again” | One start and one cut |
| Hindi interruption | During playback say “रुकिए” | One start and one cut |
| Marathi interruption | During playback say “थांबा” | One start and one cut |
| Other speaker · closed hold | Switch to hold, wait for **Hold · closed**, leave the button up while a consenting person speaks | Tutor continues, no starts |
| Release while speaking | Hold and speak for 1 s, release mid-sentence and continue speaking | One start, one cut, immediate end and no restart |

Before the first playback, say “Ready for the next lesson” outside a trial
and wait for speech to end if turn zero is shown. Begin starts tutor audio.
Use the short commands above in place of the longer Hindi and Marathi
prompts. If playback stops before you speak, label the false start.
Stop the mic and save **Details JSON** and **Trials JSON** outside the
checkout. Check fallback count, effective settings, starts, cuts and stale
samples. A missing stale count is unmeasured. Repeat only a compromised
attempt or an observed failure that needs confirmation.

### Evidence and diagnostics

The original dirty physical export contains 27 false activations, one miss,
zero fallbacks and three cuts with zero observed stale samples. Trial 15
used neural VAD, EchoGuard, browser echo cancellation and noise suppression,
48 kHz capture and no auto gain. The first reported probability was 0.802.
Frame 7545216 was both acceptance and the first silent output frame. The
second start (0.605) followed 3.24 s later without a second cut. The old
dashboard sampled the latest available worker score. Neither score proves
the sound source. The 50–51 ms output estimates exclude room measurements.
No new physical result is included here.

The worklet now retains 500 ms of searchable rendered PCM (previously 150 ms).
At 16 kHz, 8,192 signed 16-bit samples share the original 16 KiB ring budget.
The 16-point coarse search, local refinement and reuse of a verified lag
remain bounded. Gain, variation and independent residual checks still apply.
A neural window may include a pause if at least one block matches and every
unmatched block is below both 0.003 RMS and the energy onset threshold.
Each window needs its own evidence. No playback lockout or change to the
96 ms score deadline was introduced.

The adaptive floor learns after 120 ms of eligible idle input. Loud noise at
startup or after reconnect can cross onset before the floor can learn.
The single-peak impulse test also admitted longer clap bursts. Adaptive
onset now excludes blocks of at least 64 samples with absolute adjacent
sample correlation below 0.2 (normalized by block energy). This preserves
the existing floor, configured thresholds, fixed mode and neural scores.
Unvoiced consonants may also have low correlation. The short tests below
cannot establish recall across languages or rooms.

Details JSON retains effective browser settings and a bounded echo summary
per trial. Peaks and the strongest absolute correlation use the existing
250 ms stats polls and can miss short events. Match and broadband counts
use differences of session counters since the last pretrial poll. They
are unavailable across reconnection. Start diagnostics use the final
input block of the deciding neural window or adaptive decision block.
They include mic RMS, previous rendered block RMS, aligned reference RMS,
lag in samples, signed correlation, fitted residual RMS, echo reason,
tail, floor, thresholds and acceptance reason. Window veto and probability
belong to the scored window. A local fit is an estimate, including when
rejected. Null means unavailable. No audio is logged. The M5 v1 rows
remain unchanged.

### Phase 7 paired replay

From the checkout root in PowerShell, run the optional fetch once if the
ignored WAV cache is absent. All subsequent replay runs are offline.

```powershell
& .\tests\audio\classroom\echo\fetch.ps1
node tests/audio/classroom/echo/replay.js --check
node tests/audio/classroom/echo/replay.js --held --check
node tests/audio/classroom/development.js
node tests/audio/stress.js
node tests/audio/classroom/run.js
```

Recordings by the [Free Spoken Digit Dataset contributors](https://github.com/Jakobovski/free-spoken-digit-dataset/tree/26eb9aaf76e81b692f806f9140c2d2777410d7a1)
under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
English digits 2, 5 and 7 are interpolated from 8 to 16 kHz and scaled,
concatenated and mixed in memory. Development uses Jackson and Nicolas,
index 12, seed 42. Held-out uses Theo and George, index 2, seed 731,
different interior delays and noise levels. The recording set is small.
No audio is included in reports. Local Silero WASM runs through the worker
bridge with replies before the next 128-frame block. Worker scheduling and
browser processing are excluded. Echo comes from actual worklet output,
including zeros after a cut. The input path is simulated.

Both builds were dirty at `65a3f4e8` on Node 22.18.0. The pre-change
worklet SHA-256 was `cf97d7a3ce2d1974bcea29aa0956a5d85728aed2310f529b9dfdcdae60e5c09a`.
The tested revision was `b54717aed86e228eb9d5840c27b6653fa338b1b608882d1012a13b5cec2f6d54`.
The same harness ran against both, including an in-memory rerun of the
hash-verified original. Commands above exercise the current files.

**Recorded speech with simulated leakage** · Each set contains 44
no-student paths including one fan mixture. Rates use the full scheduled
95.880 s development and 85.216 s held-out timelines, including tails.
Each cell shows before → after.

| Set and detector | False cuts | False starts | Starts/min | Intended cuts | Detection median / P95, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development adaptive | 21 → 4 | 22 → 4 | 13.77 → 2.50 | 14 → 14 | 40 / 40 unchanged |
| Development neural | 24 → 5 | 25 → 5 | 15.64 → 3.13 | 14 → 14 | 64 / 64 unchanged |
| Held-out adaptive | 23 → 4 | 24 → 4 | 16.90 → 2.82 | 14 → 14 | 40 / 40 unchanged |
| Held-out neural | 24 → 5 | 25 → 5 | 17.60 → 3.52 | 14 → 14 | 64 / 64 unchanged |

Excluding the fan path, neural echo-only cuts fell from 23 to 4 per 43
in each set. Adaptive counts are unchanged by that exclusion. Previously
a drained queue also produced one start per set and detector without a cut.
The revised guard handled the direct paths from 10 to 500 ms, volume changes,
pauses and drain. Both detectors still cut on reflections, reverberation,
low-pass filtering and mild distortion. Neural also cut on echo plus fan.

Each detector on each set retained 3/3 normal commands, 3/3 quiet commands,
6/6 double-talk attempts (three quiet) and 2/2 successive interruptions,
zero misses, fallbacks and stale output samples. A hit requires a cut
after clip injection through clip end plus 96 ms and no earlier equivalent
echo-only trigger. Candidate-to-accept time excludes the wait for a
candidate. From file start, held-out median / P95 remained 88 / 280 ms
adaptive and 64 / 192 ms neural. These are software offsets.

**Synthetic input only** · Per set, 32 two-second cases exercised quiet,
fan, rising broadband noise, keys, claps, startup, reconnect and sustained
noise. Adaptive starts/min fell from 30 to 0 in development and 33.75 to
0.94 held-out (one sustained-noise start). Eight additional two-second
cases per set with a rising tonal fan or ringing keys still triggered
adaptive on every attempt (30/min both builds). Neural had zero starts on
these synthetic batches. In the separate 96-trial synthetic suite, adaptive
still missed the quiet proxy and 24 ms burst. Neural retained both.
Closed hold stayed at zero starts. Real classroom performance remains open.

**Callback cost** · Back-to-back Node stress runs, 5,000 measured callbacks
per case at 16 kHz, 128 frames, in microseconds. No 8 ms overruns in this
pair. The wider delay search increases cost on misses above onset.

| Path | Median | P95 | P99 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Verified echo | 2.2 → 2.6 | 4.6 → 4.9 | 5.4 → 5.6 | 65.6 → 71.3 |
| Double-talk | 14.7 → 51.0 | 27.3 → 68.5 | 40.8 → 116.2 | 232.9 → 1011.3 |
| Neural input | 1.4 → 1.6 | 9.2 → 9.7 | 14.1 → 13.0 | 353.4 → 145.0 |
| Invalidate playback | 26.8 → 69.7 | 37.1 → 100.3 | 67.0 → 180.6 | 342.0 → 481.2 |

Timings vary with scheduling. Separate double-talk runs peaked at
6,356.3 µs before and 1,123.2 µs after. These are observed maxima only.
The classroom sweep reached four outstanding windows and 960,000 queued
samples, with zero stale samples across 1,024 seeds. Queue and clause
entry limits remain 8,192 each. The two 600 s simulated hold batches
reported 4,513,856 and 4,515,608 post-GC heap bytes for the Node process.

## Member 4 integration

Use the existing duplex AudioWorkletNode MessagePort. After `session.init`, send
`{"kind":"classroom.query","session":"S"}` with the live session ID in place of
`S`. Intercept `classroom.state` in the existing worklet handler before turn
filtering. Keep the VAD bridge and playback handlers installed. Classroom
messages stay local and never go to `/voice`.

A fresh worklet replies with
`{"kind":"classroom.state","session":"S","v":1,"seq":0,"mode":"normal","held":false,"status":"ready"}`.
Without any handshake it runs ordinary hands-free VAD.

Send absolute settings, for example
`{"kind":"classroom.set","session":"S","v":1,"seq":1,"mode":"hold","held":false}`.
Each valid request receives the same state shape as the query reply, with the
request sequence and **effective** mode and held flag. A query reads the
current settings and last consumed sequence without changing them.

| Example seq | mode | held | Effect when accepted | Example turn |
| --- | --- | --- | --- | --- |
| 1 | hold | false | Close capture and discard mic history | 0 |
| 2 | hold | true | Arm fresh VAD. Only confirmed speech can cut playback | 0, then 1 on speech |
| 3 | hold | false | Release immediately. End any open utterance once | 1 |
| 4 | normal | false | Restore hands-free detection when idle | 1 |

Use positive, strictly increasing safe integers per session. Invalid sets,
wrong sessions and duplicate or older sequences receive no ACK. Only the three
mode/boolean combinations above are valid. A mode change during speech returns
`busy` with unchanged settings and consumes its sequence. Retry with a higher
sequence after speech ends. Release uses `hold,false` even if another mode
was requested. It never waits for idle.

- Serialize configuration. Send release with a higher sequence immediately on
  button up, key up, cancellation, focus loss or lost pointer capture, even
  with a press ACK outstanding. Ignore obsolete replies and validate session,
  version, sequence, status and both effective settings before updating the UI.
- Hide or disable the option if discovery fails. Never show Protected while
  awaiting confirmation. For a selected hold mode, mute or disconnect the
  **input** before setup and on reconnect until `hold,false` is confirmed.
  Leave the output connected. On missing control ACK stop capture safely
  and require explicit restart. A newly created node defaults to normal.
  Rebinding the same processor retains hold mode, clears held and resets seq to 0.
- Natural VAD end consumes the press. The physical flag stays `held:true`,
  but capture is locked. Use the existing `speech_end` to indicate that another
  utterance requires release then press. Repeating `held:true` cannot rearm it.

## Audio boundaries

The worklet processes a release between render blocks. Active speech emits
one `speech_end` with `decisionFrame` equal to that boundary, even if input is
absent. Release before confirmation produces no speech events. Only post-press
samples can enter the pre-roll, neural windows and mono PCM16 stream. Closed
input still updates level diagnostics. Rendering, EchoGuard playback history,
clause receipts, provider-failure flush and the audio clock continue independently.

Previously submitted windows require a fresh worker epoch. Unsubmitted partial
windows are discarded locally. The existing adaptive fallback applies while
loading or after a timeout, subject to the same gate. At 16 kHz each neural
window spans 512 samples. An outstanding unscored window older than 1,536
samples triggers `score-timeout` even during an input gap. A later input block
after a gap starts fresh evidence. Use `playback.stats` for pending windows,
score age, fallback reason and packet counts. Frame positions use the actual
AudioContext rate and block sizes. The browser requires a 16 kHz context.

Run `node tests/audio/classroom/run.js` from the repository root. Synthetic
tests compare individual rendered samples and mic history, including five
late packets after a cut. These checks measure software behavior only.
Hold mode cannot distinguish speakers while pressed.

## Phase 2 baseline

Before the reliability changes, the worklet assembled 512 samples, transferred
the window via the browser to a single serial WASM worker, then consumed ordered
scores on the next capture block. The worker loads and warms the model before
readiness. It carries 64 samples of context and a recurrent tensor per epoch.
The worklet allows four outstanding windows. The bridge tracks eight and the
worker queues at most four behind inference. Epoch, sequence and window bounds
must match. Three consecutive scores consumed more than 64 ms late cause
`persistent-lag`. Beyond 96 ms the detector rejects a delivered `late-score`
or times out the pending window. Adaptive energy runs alongside neural VAD.
Retry requires an explicit neural configuration after failure.

Direct-port reproductions at 16 kHz before changes:

- A valid immediate score followed by 125 missing 128-frame blocks triggered
  `score-timeout`, exactly like a lost reply. Consumption required microphone
  input, but the timeout continued on the output clock.
- Alternating 400 input blocks with 400 missing blocks during initialization
  produced 399 worker resets over 6.4 seconds and no five-second timeout.
  Recovery after just one partial window also reset a ready worker.
- Twenty short press/release cycles without a full window produced zero resets.
  Closing after a submitted window correctly resets recurrent state.

These are synthetic reproductions. The earlier physical timeout has no paired
input, worker and bridge trace that would identify its cause.

## Reliability and diagnostics

On missing input the detector discards replies already received. It continues
to check the oldest unanswered window. Recovery discards the local partial
window, resets the worker if it received audio and leaves an in-progress
initialization deadline intact. The three baseline cases now give one fresh
epoch without fallback for a timely reply, an unchanged timeout for a lost
reply, and one initialization timeout with zero resets under intermittent
input. Short partial windows stay in neural mode. The lag thresholds, VAD
thresholds, 200 ms pre-roll and explicit retry policy are unchanged.

The existing on-demand `playback.stats` reply includes the following fields.
No extra polling is needed. Missing timings are null.

| Fields | Interpretation |
| --- | --- |
| `workerInitMs`, `initRoundTripSamples` | Worker-local load and warmup time for this readiness event, then worklet elapsed frames from init/reset to ready. A warm reset may take almost no time. |
| `workerQueueMs`, `inferenceMs` | Worker time from event handler to inference, then serial inference duration for the last consumed score. Scheduling before the handler runs is outside both intervals. |
| `scoreDeliveryAgeSamples`, `scoreAgeSamples` | Last consumed window's age on worklet receipt and its age now, both measured from its end frame. Neither alone measures inference. |
| `pendingWindows`, `droppedWindows`, `rejectedScores`, `effectiveMode` | Current epoch queue and detector state. |
| `maxPendingWindows`, `staleScores`, `timeoutCount`, `retryCount` | Session peak depth, rejected expired or obsolete scores, init/score timeouts and explicit neural restarts after failure. |
| `lastFailureReason`, `lastFailureAgeSamples`, `lastFailurePending`, `timeoutDuringGap` | Last failure code and oldest pending age/depth before cleanup. The flag describes the last score timeout only. These survive switching to adaptive. |
| `resetCount`, `lastResetReason`, `inputDiscontinuities` | Session neural resets for session binding, classroom or input gap, and resumed input gaps while capture was open. |
| `classroomMode`, `held`, `micOpen` | Selected mode, physical press and effective capture permission. |

### Playback timing and Member 4 handoff

The current browser records `pcm.first` **after** base64 decode and port
transfer. For a live trace, pair the first PCM packet and `first` by current
turn. Store only bounded aggregate intervals. Use `performance.now()` at
WebSocket handler entry, decode start/end, immediately after the first port
post and upon entry to the `first` handler. The post-to-handler interval
includes outward scheduling, buffered media, render scheduling and return
delivery. For neural diagnosis, time the browser's window forward and score
return by epoch and sequence, clearing pending timestamps on reset/stop.
Forward the worker objects intact. Add the numeric and boolean stats above
to the browser's allowlists if exporting them. No protocol change is required.

On the audio clock, `firstQueuedFrame` marks acceptance of nonempty PCM,
`firstRenderFrame` the first sample written, and `firstSample` the first
sample above the existing absolute 0.003 threshold, equal to `first.frame +
first.offset`. Subtract frame positions and divide by the context rate.
`leadingSamples` counts below-threshold PCM before that crossing. Any excess
in the render-to-first frame delta is unqueued silence. An already audible
turn uses `playback.start` for later clauses and never repeats `first`.

Sample `ctx.currentTime` at post and callback for block-resolution comparisons
with the worklet frames. Keep wall intervals separate. A zero-frame delta
can still include scheduling time. A callback can arrive before the sample's
offset would play. Neither notification nor a hardware timestamp estimate
establishes acoustic onset. The earlier 114.8 ms median cannot be decomposed
without the original media and event timing.

### Reproduction

- `node tests/audio/classroom/run.js` runs deterministic port, playback and worker failure tests.
- `node --expose-gc tests/audio/classroom/profile.js` profiles two simulated ten-minute batches, including structured-clone transfers and heap snapshots. Use `node tests/audio/stress.js` for correlation and queue invalidation costs.
- `node tests/audio/classroom/chrome.js "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"` runs 20 muted synthetic cases with the real worklet and local model. Idle uses closed capture, neural uses silent input. Decode time covers all chunks. Arrival is simulated at the start of decoding. Each chunk size and lead pair runs once per mode, so the probe does not rank the two modes.

## Phase 3 validation

The worklet applies a validated score's constraint on adaptive evidence at
receipt. A worker failure before the next render could previously erase the
score, allowing an onset after 8 ms of new sound or an end after 16 ms of new
silence in the regression cases. They now require 40 and 240 ms respectively.
Only the render path decides speech from VAD. The 96 ms age limit still applies.
Member 4 should preserve score/error order and the immediate release path.

`node tests/audio/classroom/run.js` includes both fallback regressions and
1,024 seeded sequences with simulated worker replies. To reproduce one seed,
run `node tests/audio/classroom/adversarial.js 42`. Each sequence runs six
rounds. The harness compares every output sample against an independent
tutor timeline, tags presses with distinct PCM and checks receipts per
session and turn. A session replacement abandons its open turn. The test
deliberately withholds scores to exercise fallback, so its timeout counts
cannot estimate real-world failure rates.

### Member 5 development evidence

Run `node tests/audio/classroom/development.js --export` with Node 22 from
the checkout root. The test uses the local Silero model and production
worker inference, delivering each result before the next simulated block.
It compares 16 identical synthetic signals across adaptive and neural VAD
with hands-free, pressed and closed gates. Each 1.024 s trial starts with
128 ms of tutor playback. No public or microphone audio is included.

The ignored directory `tests/audio/classroom/development/<run_id>/` contains
the v1 array `results.json` and a separate `session-manifest.json` with
timing, seed, environment and file hashes. The SHA identifies HEAD. A
`dev-dirty-` run includes uncommitted work and must stay separate from
candidate evidence. Identical reruns verify existing files byte for byte.

- Group by detector and the gate prefix in `condition`. The first accepted
  turn is the outcome. A closed gate deliberately blocks even target signals.
- `lang=und` denotes no language. Harmonic bursts represent target, other
  and overlap conditions. Silence means no voice stimulus, including noise.
  SNR and acoustic fields remain null. No speaker identification is tested.
- Stale samples are counted after a cut, with null when no cut occurred.
  The energy detector confirms at block end and cancels that same block
  from its start. Keep its signed −128-frame software offset as a diagnostic.
  Neural confirmation uses the start of the render block. Neither timing
  represents acoustic silence.

## Phase 4 personalized VAD experiment

**Production remains unchanged.** Use the existing hold-to-talk control for
noisy rooms. No enrollment UI, speaker model, feature flag or speaker message
exists in the production path. The following prototype lives only in
`tests/audio/classroom/`. It begins disabled. The only playback interruption
it demonstrates runs inside a disposable Node fixture with synthetic audio.

### Where a future decision would fit

`Duplex.capture` gathers energy and Silero evidence. A future opt-in gate
would intercept a proposed start **before** `applyDecision` calls
`startSpeech`. That call cancels the queue, issues a cut receipt, advances the
turn and emits onset history. Waiting until the browser receives `speech_start`
or a server result would be too late. Keep rendering tutor samples and
recording the EchoGuard reference throughout verification. Keep the existing
96 ms score deadline independent of any speaker deadline.

Start local collection at the first eligible candidate sample, concurrently
with VAD. A future implementation would need an onset marker or a bounded
copy from eligible history. The production 200 ms pre-roll alone cannot
retain a 296 ms candidate. Never prepend history from a closed gate, a
previous candidate or a previous session. An accepted prefix covers
`[onset, commitFrame)`. Start live PCM at `commitFrame` and bypass ordinary
pre-roll for those same samples. Keep one speech lifecycle and one cut.

### Test-only scheduler and mock adapter

The prototype preallocates one 4,800-sample mono PCM16 buffer (9,600 bytes).
The owner supplies contiguous blocks and absolute 16 kHz frame positions.
It ticks the deadline even without input and cancels on end, release, a gap
or a change of turn. One pending job is allowed. The mock's `request(key)`
receives only session, epoch, turn, candidate number, onset and deadline.
`cancel(key)` is best effort. The owner calls `decide` with the matching
IDs, a decision, overlap status and its own local arrival frame. These are
in-process test calls, outside the frozen v1 port contract.

| Event | Transition and effect |
| --- | --- |
| Enable or reconnect | Awaiting enrollment. Clear data and advance epoch. |
| Explicit adult consent and compatible mock enrollment | Ready. No features or templates are created. |
| New eligible onset | Candidate. Buffer only this utterance. |
| VAD confirmed and collection complete | Verifying. Continue buffering while waiting. |
| Target with overlap explicitly false | Target pending. Only an unexpired, contiguous boundary in the same session and turn may commit once. The synchronous local sink borrows the prefix, then the buffer is wiped. |
| Other | Discard. Rearm only for a fresh utterance. |
| Uncertain or possible overlap | Discard. Offer manual hold. |
| Unavailable, input discontinuity or worker failure | Manual fallback. A failed worker invalidates enrollment. |
| Deadline reached, including during collection | Timed out. Discard and require manual action or explicit retry. |
| Delete or stop | Invalidate pending and staged decisions, wipe the buffer and forget enrollment. Stop returns to disabled. |

The caller owns turn updates, manual controls and fresh-onset detection.
Run `node tests/audio/classroom/personalized.test.js` for playback, races and
storage checks. The suite also runs from `node tests/audio/classroom/run.js`.

### Eligibility simulation

Run `node tests/audio/classroom/personalized-latency.js`. Assume block-aligned
onset, 128 frames per block (8 ms), two 32 ms positive neural windows, 8 ms
for their final score and 8 ms each way for speaker dispatch and return.
Let B round up to the next block boundary, retaining exact multiples.
Eligibility in ms is `B(max(B(collection), B(64 + scoreDelay)) + outbound +
inference + inbound)`. The table gives theoretical eligibility even where
the scheduler would already have discarded the candidate at 300 ms.

| Collection / inference (ms) | 10 | 20 | 40 | 80 | 150 | 300 | 1200 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 64 | 104 | 112 | 128 | 168 | 240 | 392 | 1288 |
| 128 | 160 | 168 | 184 | 224 | 296 | 448 | 1344 |
| 256 | 288 | 296 | 312 | 352 | 424 | 576 | 1472 |
| 500 | 536 | 544 | 560 | 600 | 672 | 824 | 1720 |
| 1000 | 1032 | 1040 | 1056 | 1096 | 1168 | 1320 | 2216 |

12/35 combinations finish strictly below 300 ms. With a 60 ms neural score
delay and 16 ms each way, 8/35 qualify (64 or 128 ms collection with 10–80 ms
inference). Both scenarios omit device buffering, acoustic tails, onset
uncertainty and cold startup. A 296 ms result leaves only 4 ms of margin.

### Future work and owners

- **Antigravity** should keep ECAPA in local shadow evaluation. The current
  extractor and verifier require at least 500 ms, excluding every qualifying
  cell. Even the reported 36.9 ms GPU and 1179.5 ms CPU warm medians omit
  collection. Two example similarities cannot establish thresholds or
  speaker accuracy. Evaluate a short-window speaker-conditioned detector
  with disjoint speakers, bystanders, short commands, noise and overlap.
  Map insufficient speech to uncertain and model unavailable to unavailable.
  Never treat an uncalibrated shadow match as an interruption decision.
- **Enrollment** would require explicit opt-in by consenting adults, multiple
  clean consistent segments, matching model revision, preprocessing, 16 kHz
  mono input, feature dimensions and L2 normalization on both sides. A
  192-dimensional ECAPA vector cannot be assumed compatible with another
  detector. Keep temporary templates in worker RAM only. Erase on deletion,
  disconnect or stop. Never log audio, features or embeddings, send them
  externally or use speaker similarity for identity authorization.
- **Member 4** should keep v1 hold available and preserve immediate release.
  No UI or bridge changes are requested now. A separately approved browser
  experiment would use a dedicated local worker, a bounded transferable
  buffer pool, explicit cancellation and a watchdog. Avoid sharing Silero's
  serial inference queue. Never forward candidate data to the backend.
- **Prem** must approve a separate versioned interface before integration.
  Require consent and deletion checks, calibration and abstention evidence,
  hardware-specific scheduling measurements and calibrated acoustic cut
  trials before considering automatic interruption. Continue manual hold
  whenever evidence, enrollment or worker readiness is missing.

## Offline speaker and enhancement experiments (Phase 1 & Phase 2)

See [experiments/classroom_audio/README.md](../experiments/classroom_audio/README.md)
for module layout, pinned external environment setup (`requirements-speaker.txt`,
`requirements-enhancement.txt`), privacy guarantees and full benchmark tables.
**Production remains unchanged**: optional ML packages are lazy-loaded only by
research scripts, caches stay outside the repository, RNNoise stays experimental
and disabled, ECAPA stays shadow-only and personalized VAD stays test-only.

- **Phase 1 speaker verification (`experiments/classroom_audio/speaker/`):**
  Adapter for `speechbrain/spkrec-ecapa-voxceleb` (`Apache-2.0`, revision
  `0f99f2d0ebe89ac095bcc5903c4dd8f72b367286`, verified `192`-dim output,
  `16 kHz` mono), opt-in adult RAM-only enrollment with zeroization on
  delete/reset/disconnect/stop, shadow-mode cosine verifier (`target`, `other`,
  `uncertain`, `insufficient_speech`, `model_unavailable`) that rejects
  overlapping speech conservatively, leakage-free split validation, metric/EER
  guards and a 22-field redacted M5 `trials.json` exporter.
  Real-model public smoke test (`smoke_ecapa.py`): `cuda:0` (RTX 4050) cached
  cold-start `1142.2 ms`, warm `p50=36.9 ms`; `cpu` cached cold-start
  `1270.4 ms`, warm `p50=1179.5 ms`; same-speaker cosine `0.7295`,
  other-speaker `0.0761` (uncalibrated placeholder thresholds; real classroom
  EER `unavailable_insufficient_samples`).
- **Phase 2 noise suppression (`experiments/classroom_audio/enhancement/`):**
  Compares unchanged `16 kHz` baseline, `RNNoise` (`pyrnnoise==0.4.6` /
  `xiph/rnnoise` `BSD-3-Clause`, `48 kHz` + `soxr==1.2.0` HQ resampling,
  `20.0 ms` xcorr lag, `RTF=0.0794` CPU), `MetricGAN+`
  (`speechbrain/metricgan-plus-voicebank`, `Apache-2.0`, rev
  `a196ce26b3bdace6fa1d819017584bdbcce462a8`, non-causal offline comparator)
  and `DeepFilterNet` (`MIT`, explicitly `unavailable` in the ECAPA venv due to
  `numpy<2.0` / `packaging<24.0` conflict).
  Across 60 paired public SpeechBrain mixtures (`0/5/10/20 dB`, 5 classroom noise
  types, seed `42`), RNNoise improved aligned SNR by `+4.12 dB` and SI-SDR by
  `+3.78 dB` (`+8.59 / +6.31 / +3.54 / -3.33 dB` by SNR; `-1.14 dB` on
  competing speech) with `0` clipped samples, while MetricGAN+ degraded SI-SDR
  (`-4.49 dB`) and clipped `60/60` clips due to `normalize_wavs=True` peak
  scaling (`5.3–5.9×`). Both slightly lowered noisy same-speaker ECAPA cosine.
  Post-VAD denoising cannot prevent an already accepted local cut because
  `startSpeech` cancels playback synchronously at onset acceptance; any future
  denoiser for false-start reduction must run pre-VAD in a dedicated worker
  separate from the `AudioWorklet` callback and Silero's serial queue.
- **Browser RNNoise experiment (`static/classroom-audio/rnnoise/` & `tests/audio/classroom/rnnoise/`):**
  Optional `@jitsi/rnnoise-wasm 0.2.1` (`Apache-2.0` / `BSD-3-Clause`) pre-Silero
  lab (default off, loopback port `8112`). In 45 paired 1.6 s headless Chrome
  replays, it left start/miss counts unchanged, increased median wall time to
  Silero eligibility by `+40.8 ms` (`13 ms` clean signal lag including `3 ms`
  polyphase filter delay), and still triggered on 4/6 tutor-only mixtures.

## Integration status and evidence boundaries

- **Production features ready for integration:** Classroom hold-to-talk
  (`classroom.query` / `classroom.set` / `classroom.state` v1 MessagePort
  protocol in `static/audio.js`), EchoGuard 500 ms packed PCM16 reference and
  broadband burst gating, Silero worker gap/timeout reliability fixes plus
  on-demand `playback.stats` / `speech_start.diagnostics` telemetry, and the
  local validation dashboard (`tests/audio/classroom/dashboard/server.js`,
  port `8102`).
- **Contract checks against sibling branches (read-only):**
  - `origin/feature/context-ui` (`static/classroom-ui/classroom.js`,
    `static/main.js`): sends `classroom.query` after `session.init`, sends
    increasing `seq` `classroom.set`, handles `classroom.state` before turn
    filtering and keeps `/voice` free of classroom control packets. M4 may keep
    its existing `HUD.detail` scalar allowlist; `diagnostics` on `speech_start`
    and `playback.stats` are strictly additive.
  - `origin/feature/context-memory` (`contracts.py`): `WORKLET_KINDS`,
    `CLIENT_EVENTS`, and `SERVER_KINDS` remain preserved; no backend wire changes
    are required for hold-to-talk.
  - `origin/feature/classroom-eval`: exports from `dashboard/trials.js`,
    `development.js`, and `speaker/trials.py` match the frozen 22-field
    `fixtures/trials.json` (`v=1`) schema with `null` preserved for unmeasured
    acoustic and playback fields.
- **Evidence boundary:** All 19 prior physical trials remain dirty/unverified
  legacy baseline observations with no new physical microphone/speaker trials
  added in this sprint; no Phase 7 physical improvement or `<300 ms` calibrated
  acoustic interruption is claimed. All unit, replay, dashboard Chrome, RNNoise
  WASM, ECAPA, and enhancement runs in this branch are synthetic, public-clip
  replay, or local-lab experimental measurements.

### Final reproduction commands

```powershell
node test_audio.js
foreach ($s in 'cancellation','clauses','frames','vad','neural','resilience','stress') { node "tests/audio/$s.js" }
node tests/audio/classroom/run.js
node tests/audio/classroom/dashboard/check.js
node --test tests/audio/classroom/rnnoise/stream.test.mjs
node tests/audio/neural-smoke.js "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
node tests/audio/classroom/chrome.js "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
node tests/audio/classroom/dashboard/smoke.js
node tests/frontend/design_smoke.js --static-only
python -B -m unittest discover -s experiments\classroom_audio\tests -v
```

## Hands-free fault investigation · frozen da9b82e

Keep the classroom demo on manual hold. This branch adds measurement tools
and offline experiments only. No filter is connected to production. Do not
infer physical performance from the simulated results below.

### Physical evidence and next capture

The earlier laptop report records seven speech cuts in 14 usable tutor-only
replies (50%, approximate Wilson 95% interval 26.8–73.2%). The three batches
had 2/4, 3/5 and 2/5 cuts. Five decisions reported independent energy and
two lacked a reference. The report does not map these labels to individual
trials. No per-cut recording or time-aligned trace was available to establish
whether a bystander, echo, or other sound caused any specific cut. A missing
reference in a neural evidence window need not mean the queue was empty
when the decision arrived. The shortest reply ran for 55 ms, shorter than
two neural windows. Inspect pre-playback evidence before attributing it to
the tutor. No new physical trials were possible on the headless test host.

For a new run start the existing dashboard server and open
http://127.0.0.1:8102/#echoTrace=1 in a fresh tab. The fragment opts in
to extra **Details JSON** fields. The lab retains up to 64 recent status
polls per trial and the latest preceding poll at each accepted onset.
Use sessionIndex (local ordinal) plus turn and frame to align events.
Never compare frames across sessions. residualEnergyFraction is squared
residual RMS divided by squared mic RMS and is null without a valid fit.
scoreDecisionAgeSamples is the worklet decision boundary minus the end
of neural evidence. The existing 250 ms polls are approximate snapshots,
not exact measurements of the acceptance block. No new worklet messages,
recordings, identifiers or changes to the evaluation export are required.

Record the Git SHA, Chrome version, effective capture constraints, mic
distance, speaker volume and enhancement settings privately. Repeat the
original conditions first. Use six batches of five tutor-only trials with
spoken playback. Run the multilingual command group twice plus at least
two further commands, varying timing, distance and volume. Include quiet
speech and rapid restarts. Cover 10 room noise trials, 10 bystander trials
with consent and 10 repeated interruption/recovery trials. Export before
reload. Keep all exclusions, separate exposure times and inspect each cut.
No model variant in this directory is approved for laptop deployment.
Even 0 cuts in 30 independent trials has a one-sided 95% upper bound
around 9.5%. For a bound below 5%, at least 59 independent zero-cut trials
are needed under the same conditions.

### Reproduction in PowerShell

Use Node 22+ and a separate checkout of the [FSDD public recordings](https://github.com/Jakobovski/free-spoken-digit-dataset)
by the FSDD contributors (CC BY-SA 4.0). No recordings are redistributed.
The playback signals are resampled and mixed in memory.

```powershell
git clone https://github.com/Jakobovski/free-spoken-digit-dataset.git ../fsdd
git -C ../fsdd checkout --detach 26eb9aaf76e81b692f806f9140c2d2777410d7a1
$dir = 'tests/audio/classroom/echo'
& "./$dir/fetch.ps1"
foreach ($m in '0','1','nlms','window') {
  $env:ECHO_PROBE = $m
  node -r "./$dir/probe.js" "$dir/replay.js" --check
  node -r "./$dir/probe.js" "$dir/replay.js" --held --check
  node -r "./$dir/probe.js" "$dir/matrix.js" ../fsdd/recordings | Set-Content -Encoding utf8 "../matrix-$m.json"
}
foreach ($m in '0','window') {
  $env:ECHO_PROBE = $m
  node -r "./$dir/probe.js" "$dir/matrix.js" ../fsdd/recordings --blind | Set-Content -Encoding utf8 "../blind-$m.json"
}
Remove-Item Env:ECHO_PROBE
node "$dir/summarize.js" ../matrix-0.json ../matrix-1.json ../matrix-nlms.json ../matrix-window.json
node "$dir/summarize.js" ../blind-0.json ../blind-window.json
```

The test preload wraps the fixture before it constructs a real worklet.
0 profiles the current detector. 1 fits a second delay or saturation term.
nlms constrains seven adaptive taps around an estimated lag and freezes
updates on strong residuals. window tests a blockwise residual check on
the 32 ms of existing evidence. Its long lag search is for offline analysis
only. All variants keep the original worker, thresholds and two-window rule.

Each matrix run uses 150 distinct English digit files for the tutor, 150
distinct student files and 50 seeded noise-only cases. The first 75 pairs
and next 75 pairs use disjoint speakers. The additional blind set uses the
remaining two speakers. Neither trial count represents independent people.
Looping a digit within a trial supplies a continuous playback challenge.
Delay varies from 10 to 500 ms. Digital reference scale runs from 0.2 to
0.8. The SNR controls set echo relative to added white noise before student
insertion. No added white noise does not imply a clean acoustic path.
Each run covers 526.4 seconds of simulated input, including 225.6 seconds
per paired arm. Playback stops on a cut, so these are not speaker exposure
durations. An interruption is credited only within the target interval
plus 96 ms, with no earlier or simultaneous activation in the matched
tutor-only control. An uncredited case may be ambiguous or premature.
Insertion latency starts at the inserted file boundary, including leading
silence. Internal delay starts at the detector candidate. Neither measures
physical onset or audible cutoff. Quantiles are P50/P95/P99/max.

### Results on the frozen worklet

Existing development + held-out replay, 88 echo trials per detector.
Baseline neural 10 cuts, adaptive 8. Second-term probe 9 and 6. NLMS
9 and 7. Window 9 and 8. All retained 28/28 genuine cases per detector
with 64 ms neural median and P95. Window raised held-out neural median
clip-to-decision from 64 to 92 ms, despite unchanged internal delay.

Expanded neural stress matrix, 150 controls and 150 paired targets per
configuration, plus 50 noise-only trials. The 150 targets include difficult
double-talk. These are stress results, not estimates of classroom rates.

| Probe | False cuts | Credited targets | Internal ms | Insertion ms | Callback P95/P99 µs |
|---|---:|---:|---|---|---|
| Original | 131 | 66 | 64/64/64/64 | 80/176/192/192 | 70/602 |
| Second term | 129 | 69 | 64/64/64/64 | 80/176/192/192 | 90/610 |
| NLMS | 129 | 68 | 64/64/64/64 | 80/176/192/192 | 118/717 |
| Window | 121 | 86 | 64/64/64/64 | 80/192/208/208 | 195/1985 |

Window reduced false cuts 7.63% relative. One credited case was delayed
32 ms. Its cut counts versus original by added noise setting were 15 vs
17 of 35 without added white noise, 25 vs 31 of 31 at 20 dB, 25 vs 27
of 28 at 10 dB and 28 vs 28 of 28 at both 5 and 0 dB. Second term and
NLMS had no reduction on the 75 held-out controls. Tonal noise remains
a known weakness for adaptive mode in the original replay.

On the separate blind set, window reduced cuts from 132 to 122 of 150
(7.58% relative) and increased credited targets from 87 to 103 of 150.
Three previously credited responses were delayed. Worst insertion delay
rose from 204 to 240 ms. Do not deploy. All expanded runs recorded zero
noise-only starts, stale samples, input gaps, worker drops and fallbacks,
with same-block software cuts on credited targets. The fixture delivers
scores by the next block. This does not test a real worker deadline.

Node process peak RSS for the first four runs was 636/620/676/597 MiB
including ONNX, profiling buffers and fixtures. Node callback maxima were
39.55/13.67/10.84/24.22 ms under shared host load. Both blind runs had
outliers above 100 ms. These wall times include scheduling pauses and
cannot establish hardware safety against the 8 ms render budget. The
extra per-instance typed arrays are 512 bytes for the second term, 56
for NLMS or 2048 for window. No production overhead was introduced.

Prior physical prompts included English, Hindi, Marathi and Hindi-English
code switching. No new multilingual, speaker verification or calibrated
acoustic results are available for these candidates. Do not infer speaker
identity from a VAD score. The reported 42 ms output estimate remains
separate from physical silence. Keep RNNoise and ECAPA out of this path.
