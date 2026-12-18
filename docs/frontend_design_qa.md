# Aaroh frontend redesign — Member 5 QA handoff

Date: 18 Dec 2026. Scope: QA and accessibility only. **Not final release sign-off.**
No live credentials, microphone, recordings or real token/latency measurements
were used in this review.

## Source and environment

| Ref | Exact SHA |
|---|---|
| Shared base (matches kit) | `764db13798e5127f005add4393bb651635ae55aa` |
| Shell source / full offline regression | `a3d691e80a9e757c8c1061cb10ce60322cee5856` |
| Learning CSS / focused QA recheck | `d508cdc387c3f10ca75ab8b7bc1a284b3f49e9c6` |
| Latest shared source / focused QA recheck | `f5af0cabc0f933e8e3c57bfe8310b8c16f2816b0` |

The second SHA adds Prem's design tokens, shell/layout and skip link. The
next commits add design-learning.css and design-visuals.css respectively,
still unlinked from index.html.
Other component styles are not linked yet; the full redesign has not been
announced as final. The QA commit adds only tests/frontend/ and this document.
The repository's stylesheet and script references, IDs, learning states, and
voice/telemetry contracts are the baseline, not the style reference's sample
marketing content. Recheck the approved final shared SHA after all owners
land changes.

Isolated source snapshots retrieved at the exact SHAs using the authenticated
GitHub connector (direct Git HTTPS failed certificate validation; never disable
TLS). 96 text paths were retrieved from the integration snapshot and the three
shell changes overlaid. Neural runtime/model binaries were not downloaded.
This is not a full Git clone. The later learning and visual stylesheets were overlaid separately for focused QA. No production files were edited or committed.

Linux executor: Node 24.24.0, Python 3.12.16, FastAPI 0.141.1, Uvicorn 0.52.1,
WebSockets 16.0, HTTPX 0.28.1, NumPy 2.3.5, SymPy 1.14.0. Pinned Pint 0.25.2
and existing HTTPX SOCKS extra (socksio 1.0.0) installed in an isolated
dependency directory; no new repository dependency. Runtime Pydantic 2.13.4
differs from requirements.txt's 2.14.4; that pin was unavailable from the
executor package source. Repeat on Prem's exact Python 3.11/pinned environment.
Chromium launcher exists but real executable is missing. Cloud browser
could not connect to the executor loopback server. Browser name/version,
screenshots, viewport observations and physical microphone are **unverified**,
not simulated passes.

## Baseline inventory and short parallel checklist

- Read DESIGN.md and 05_QA_Accessibility.md from the supplied team kit.
- Existing source: index.html, styles.css, main.js, hud.js, visuals.js,
  notes.js, audio.js, vad-worker.js. Shell adds design-tokens.css.
- 62 pre-existing IDs preserved (including go, mute, stop, mode, hint,
  log, card, panel, preview, levels, ttfa, cut, save, saveVisual). The tests
  check all baseline IDs, duplicates, literal JS references, local stylesheet
  and script references, native control semantics, and initial hidden/disabled
  state. Do not rename or remove dynamic hooks even if a component is restyled.
- Existing infrastructure: `node test_audio.js`; tests/audio standalone
  worklet suites and Chromium neural-smoke.js; Python tests/core (FastAPI
  TestClient with mock providers), tests/speech, tests/eval.
- New tests avoid dependencies: Node stdlib + native Chromium DevTools
  protocol (Node 22+), and existing FastAPI TestClient for actual static routes.
  The optional browser branch starts a read-only localhost static harness,
  not the backend. Alternatively supply --url to check an already running
  real app's idle UI; no fake data is injected into that app. No external
  calls, real mic, API keys or network-dependent visuals are introduced.

| Owner | Parallel checks before final merge |
|---|---|
| Prem (shell) | Load all owner styles without 404s, skip link/focus, responsive grid, keyboard, modal at 200%, contrast, stylesheet order, pinned setup. |
| Member 2 (visuals) | Long formula/code and 16-item array at narrow width; paused/interrupted scene stays frozen; stale old-turn scene rejected; no heavy motion. |
| Member 3 (notes/viva) | Empty/populated notes, native print/PDF with Devanagari, all modes and hint disabled/enabled rules, teach-back confirmation/receipt ordering. |
| Member 4 (transcript/controls) | Long mixed-language transcript while scrolled up, jump to latest, start/reconnect/error/end, controls visible and keyboard reachable at 360px, labels and HUD export. |
| Mayank (QA) | Re-run harness and all mock tests on final immutable SHA, manual browser and device checklist, separate physical/live measurements. |

## Test results on production SHA a3d691e80a9e757c8c1061cb10ce60322cee5856

| Check | Pass | Fail | Skip | Notes |
|---|---:|---:|---:|---|
| Node static design smoke | 5 | 1 | 1 | Label defect QA-01; browser group skipped. Same source defect also present at original base. |
| FastAPI static route tests | 2 | 0 | 0 | Actual GET / and all linked styles/scripts, audio.js and vad-worker.js returned 200 and expected content types. |
| Core mock/offline suite | 79 | 0 | 0 | Existing dependencies supplied; no live providers. |
| Speech mock/offline suite | 70 | 0 | 0 | No live providers. |
| Evidence suite | 85 | 0 | 0 | Offline fixtures only. |
| Actual Core export smoke | 1 | 0 | 0 | Synthetic token counts, not live results. |
| Node audio entry + seven standalone scripts | 8 | 0 | 0 | Synthetic worklet, mocked neural score and stress tests; not physical microphone. |
| Chromium neural-smoke | 0 | 0 | 1 | Missing Chromium executable and neural binaries in this source snapshot. |
| Rendered browser QA | 0 | 0 | 1 | No reachable browser; all individual browser checks below remain unverified. |

On both later SHAs listed above, only an unlinked stylesheet was added;
static smoke was repeated on each (5 pass, 1 fail, 1 skip) and FastAPI routes
repeated on each (2 pass). Full offline results are from the shell SHA,
not another full run.

Python total (Core + Speech + Evidence + new route tests): **236/236 passed**.
An initial Core run hit missing Pint and then SOCKS dependencies; an initial
Speech run hit missing Pint. After installing the already-declared requirements
in the isolated target, the suites above passed. Do not infer the unavailable
Pydantic pin or final clean-machine setup is validated.

Source token contrast calculations (solid RGB pairs only, not rendered UI):
ink/paper 19.05:1, graphite/paper 6.99:1, iris-blue/paper 5.02:1,
iris-blue/sky 4.65:1, white/charcoal 16.88:1, disabled graphite/disabled
surface 4.63:1. Check actual computed colors, gradients, overlays, interactive
states and focus indicators in a real browser; a source calculation is not a
full contrast/accessibility certification.

## Prioritized issues and release blockers

| ID / priority | Observation | Reproduction and expected fix | Owner |
|---|---|---|---|
| QA-01 / P1 | **Confirmed source defect**: benchmark file input `#clip` has no associated label, aria-label or aria-labelledby specifying WAV purpose. Present in all four inspected SHAs. | Run node tests/frontend/design_smoke.js --static-only; label assertion fails. Open Settings > Benchmark on any viewport; inspect the chooser's label in the accessibility tree. Associate a specific visible label (e.g. label for="clip") or accessible name including benchmark WAV purpose, preserve ID and state. | Member 4 (settings/controls), coordinate Prem if markup owned by lead. |
| QA-02 / P1 | Source accessibility risk: `closeSession` writes the actual error reason to `#activity`, which has no live region. `#status` announces Offline but does not convey the reason. Screen-reader behaviour not verified. | Deny mic permission or trigger connection failure; without moving focus, check whether reason such as "Microphone permission denied" is announced. Add appropriate polite status/live announcement without repeated audio-meter announcements. | Member 4 |
| QA-03 / P1 verification blocker | Pinned Pydantic 2.14.4 unavailable in this package environment. Tests pass with 2.13.4. | Fresh candidate checkout, Python 3.11 venv, pip install -r requirements.txt. Confirm pin availability on stage machine or coordinate dependency resolution. No requirement file changed by QA. | Prem |
| QA-04 / P0 release verification blocker | Final responsive, keyboard, contrast, visual and real session checks still unverified; current commit is only shared shell. | Use final SHA with all styles present; run browser harness + manual checklist below; resolve any visible overflow/hidden controls/console errors before demo. | All owners; Prem final freeze; Mayank recheck |
| QA-05 / P0 evidence blocker | No live credentials, calibration or microphone hardware available; no verified actual audible latency, physical interruptions, live vocab recall or token savings. | Follow evaluation/candidate_handoff.md on locked integrated candidate, use real consented input and synchronized output capture. Do not present HUD estimates/mock receipts as actual measurements. | Prem, audio/speech owners, Mayank |

Priority labels indicate impact on QA/release, not proof of a product defect
when a row is explicitly an environment or measurement blocker. No screenshots
available; reproduce the source findings at the pinned SHA. The QA-01 assertion
intentionally fails until the owner fixes it; not skipped or hidden.

## Browser smoke commands (after final SHA)

Use an installed Chrome/Chromium/Edge executable (same as existing neural
browser smoke). Node 22+ is required for native CDP WebSocket. No npm install.
From candidate root:

    node --check tests/frontend/design_smoke.js
    node tests/frontend/design_smoke.js --static-only
    python -m unittest discover -s tests/frontend -v
    node tests/frontend/design_smoke.js --chrome "<path to Chromium>"

The script reports passed, failed, skipped and unverified separately and uses
exit 1 on failed checks, 2 when requested browser startup is skipped, and 0
when executed checks succeed (not final manual sign-off). The static-only
flag intentionally limits scope. Actual browser mode checks CSS load,
native Tab focus, skip link when present, settings modal/escape, overflow,
reduced motion, sampled contrast, empty notes and in-memory PDF, synthetic
local transcript scrolling and old visual rejection (no fake audible
timestamp), and fake-media **rejected local WebSocket** session cleanup.
The localhost static harness has no provider connection and refuses upgrades.
Neither its synthetic content nor browser measurements are live evidence.

For the real application with installed candidate requirements:

    python -m uvicorn app:app --host 127.0.0.1 --port 8000
    node tests/frontend/design_smoke.js --chrome "<path to Chromium>" --url http://127.0.0.1:8000/

The --url mode only inspects idle controls, settings and notes; it never
starts a real mic or injects synthetic lesson/transcript data. Run existing
mock backend tests separately; use the actual app for the consented manual
session flows. Record browser version, actual CSS viewport, OS, zoom, fonts,
exact git SHA and outcomes privately (no credentials/recordings in Git).

## Manual final verification matrix

Each row is currently **UNVERIFIED** because real browser/hardware are
unavailable here. Record PASS/FAIL/SKIP with exact SHA/browser/viewport and
reason; do not copy hypothetical timing or usage into EVAL_REPORT.md.

| Scenario | Test instructions and expected result |
|---|---|
| 360 x 800 | Open idle, settings, notes, active and interrupted state. No horizontal page overflow; primary controls and stop accessible by scroll; long text wraps, diagrams scroll internally. |
| 768 x 1024 | Repeat and rotate; ensure learning, transcript, lesson and dock fit without obscuring controls. |
| 1440 x 900 | Check arrangement, width, long transcript scroll and pinned/accessible session controls. |
| True browser zoom 200% | At 1440px use real browser zoom to 200%; reflow without loss of controls. The harness's 720x450 CSS viewport is only a proxy, not actual zoom. |
| Reduced motion | Enable OS/browser preference; no perpetual decorative animation, no smooth scroll forced, status still recognizable. |
| Keyboard-only | Tab from skip link to lesson, controls, dialogs; Shift-Tab, Enter, Escape; visible focus and restore to trigger; no inaccessible modal controls. |
| Contrast and scripts | Check computed colors for small body text, control labels, focus and status chips on every surface; no stylesheet 404 or unexpected JS error in DevTools. |
| Hindi/Marathi | Set Reply and notes language, inspect mixed-script STEM text and Devanagari matras/joins at 360px and 200%; no tofu boxes, clipping or mistranslation of technical terms. |
| Session lifecycle | Start with consent, deny mic first and verify error/return; start again with permitted mic; disconnect network, verify retry/error and End controls; no false Live state. |
| Transcript | Ask repeatedly until overflow; scroll upward while partial/final arrive; reading position stable, Jump to latest works; focus and highlight remain intelligible. |
| Visuals and interruption | Ask binary search, interrupt mid-explanation; scene freezes/pauses; late scene/PCM rejected; next scene only on matching current receipt. Test narrow array and long formula/code. |
| Viva/teach-back | Select modes after ready; wrong answer, hint, pending answer, correct transfer, correction only after complete receipt; disabled states accurate. |
| Notes / PDF | Empty, interrupted and completed note state; preview, language, copy/markdown, actual print dialog and multipage PDF; no stale or private rubric content, no truncated glyphs. |
| Settings and telemetry | Test terms topic, revision/confirmed status, detector retry, reply language, visual toggle, stats and both JSON exports; estimated vs calibrated sources clearly labelled; unknown metrics display dash. |
| Live physical measurements | Exact candidate, 20 approved Hindi/Marathi clips + calibrated 10 dB SNR, real audible TTFA/cutoff and zero stale output, paired baseline/optimized token runs. See evidence handoff. |

## Final rerun / handoff

Prem announces final SHA after all owner styles are available. In member's
own clone, fetch and detach a separate QA worktree at that SHA. Run:

    python -m unittest discover -s tests/frontend -v
    python -m unittest discover -s tests/core -v
    python -m unittest discover -s tests/speech -v
    python -m unittest discover -s tests/eval -v
    python -m evaluation.check_core_export
    node test_audio.js
    node tests/audio/cancellation.js
    node tests/audio/clauses.js
    node tests/audio/frames.js
    node tests/audio/neural.js
    node tests/audio/resilience.js
    node tests/audio/stress.js
    node tests/audio/vad.js
    node tests/audio/neural-smoke.js "<path to Chromium>"

Run browser and manual checks and repeat any fixed issues. Use
`evaluation/candidate_handoff.md` for actual measurement protocols. Keep raw
traces, exported notes, PDFs, credentials and screenshots with personal data
out of Git. Promote this report to final sign-off only when the approved
candidate and evidence are actually tested. This QA work deliberately did
not edit production shell, styles, audio, learning or session code.


## Prem integration recheck (18 Dec 2026)

Source: shared frontend 003b74b54a14e5a7a3f6d0e6f600540c8e56738f plus
reviewed evidence through e06db821ada3b7db93156a9962da9139f513de2b.
Evidence commits d6997b0 and e06db82 were cherry-picked without changing the evidence branch.
The integration commit containing this report records the tested source changes.

All five local stylesheets are linked in tokens, foundation, visuals, learning,
session order. Existing 62 IDs and hud/visuals/notes/main script order remain.
Speaker attributes explicitly map You to student and Aaroh/Aaroh (completed) to
 tutor, including partial replacement. WAV input has a visible label. Activity
is an atomic polite status region; mute aria-pressed follows the audio track.

Reproduced on 003b74b: an ACK with only kind and matching session falsely used
pending terms and displayed Confirmed. New tests require matching session,
integer revision and exact confirmed terms. Invalid/stale ACKs and unrelated
errors preserve prior confirmed vocabulary. Correlated term failures retire the
pending request. An uncorrelated term failure remains explicitly unconfirmed;
a fresh session is required before another update can be safely associated.
Actual mocked WebSocket wire checks: terms_unsupported includes session and
revision=7; timeout recovery emits terms_interrupted with matching session but
no revision. The latter is a remaining core/backend gap, not a frontend success.
Core should capture the pending revision before lose_recognition clears it.

The four modal test failures were caused by CDP Enter keyDown omitting text CR.
Adding native Enter text restores button activation; no assertions were removed.
Direct Chrome mouse and keyboard checks independently pass. Actual browser zoom
was selected as 200% in chrome://settings/appearance: a 1440px browser yielded
711 CSS px and devicePixelRatio=2, visualViewport.scale=1. Settings opens with
mouse and Enter, Escape restores focus, dialog fits, and page has no overflow.

Windows Python 3.11.9, Pydantic 2.14.4 (exact pin), Chrome 159.0.8154.60.
Frontend smoke: 57 pass, 0 fail, 0 skip, 2 grouped manual/unverified entries.
Actual zoom is independently verified above; glyph appearance, native print
pagination, live voice and physical latency remain manual. The harness generates
a PDF in memory and tests synthetic transcript/visual/connection fixtures only.
Core 79, speech 70, evidence 85 and static routes 2 tests pass (236 total).
Core token export smoke, pip check, audio entry plus seven audio suites and
Chromium neural VAD smoke pass. Viewports 360x800, 768x1024, 1440x900 and 720x450:
no overflow, no missing assets or unexpected JS errors, sampled solid-color
contrast passes, reduced motion and Hindi/Marathi fixture text remain intact.
No real provider, physical microphone, acoustic cutoff or token savings measured.
Polite live-region semantics are verified; actual screen-reader speech is pending.


### Vocabulary timeout follow-up

The earlier missing-revision gap is fixed by the subsequent Correlate failures
commit. Recognition invalidation captures the pending revision and its matching
request's current turn before clearing configuration state. Both
terms_interrupted and terms_timeout retain that context. Old-turn failures are
session-scoped with their original revision; an obsolete timer cannot retire a
newer update. Confirmed vocabulary is unchanged. Four focused regressions cover
these cases, including a queued revision not inheriting an older request's turn.
A mocked FastAPI WebSocket timeout now emits matching session and revision=7.
Core: 83 passed; evidence: 85 passed; frontend routes: 2 passed; frontend smoke:
57 passed, 0 failed/skipped and 2 grouped manual checks. Core export smoke passes.
All checks are offline/mocked; live provider and acoustic checks remain pending.


### Visual and pagination review

Reviewed runtime source 8823d257cf4abc5595c0e14d527607e5bd5ce83f in Chrome
159 at 360, 768 and 1440 CSS px, with idle, synthetic 16-item binary-search/code,
Hindi/Marathi transcript and Settings screenshots. Typography, panel spacing,
wrapped array, code, speaker colors and controls were visually inspected.
Actual Chrome Appearance zoom=200% again permits mouse/keyboard Settings use.
No layout or production JavaScript changes were needed for these surfaces.

A deeper print check found long notes were vertically centered above the page:
the original PDF began at step 68/70 and omitted START-NOTES despite retaining
END-NOTES. Print-only margin/inset reset fixes the dialog origin. The smoke
harness now checks the long-notes print origin without relaxing other checks.
At all three widths, fixed A4 exports span five pages and retain all 180
synthetic numbered rows plus both markers (verified through PDF text extraction).
Screenshots and generated PDFs are local temporary artifacts, not live evidence.
The Chromium print engine is tested; native OS print dialog, physical printing,
and Devanagari PDF text extraction fidelity remain unverified. Narrator exists
but no spoken screen-reader output was observed through this environment.

Frontend smoke 57 pass, 0 fail/skip (two grouped manual limitations remain);
core 83, evidence 85 and static routes 2 pass. Audio harness, seven standalone
audio suites and Chromium neural VAD smoke pass. Vocabulary failure correlation
and preservation are covered by mocked frontend/core tests. No provider keys
were present; live speech, physical microphone, acoustic latency and token
savings remain pending. Start a credentialed local session with run.ps1; use a
headset and verify speech, interruption, vocabulary ACK, viva and note delivery
before live sign-off. Keys belong only in the server environment.


### Demo failure diagnostics and recovery

Reviewed source 36cd7eb and pushed diagnostics at 4af3096. The subsequent
Fix recovery commit prevents a TTS failure from triggering a different chat
model. Reproductions failed before fixes: native TTS 429 lost its status,
HTTPX read timeout became tutor_failed, and an early TTS failure invoked the
configured alternate LLM twice. Regression cases now retain bounded error
code, stage and status, distinguish TTS from user VAD, preserve partial audio
as incomplete, and allow a later valid turn without resetting the session.

Error and playback.cut contracts have optional safe diagnostic fields. HUD
exports preserve code/stage/reason/status, not arbitrary provider messages,
request URLs, keys or transcript text. The next provider interruption shows
its public code in the transcript; Details -> Save redacted JSON trace is
needed to diagnose the earlier real-session failure. Its historical cause
is still unknown. No provider timeout durations, model selection, microphone
format, VAD thresholds or physical-cutoff claims changed in this work.

Sarvam official docs were checked for speech-to-text-realtime/ws, Saaras v4,
Bulbul v4-flash WebSocket final-per-flush completion, linear16 audio/pcm at
16 kHz, Sarvam-105b-conversations V2 chat and account-dependent rate limits.
Existing native Sarvam defaults and opt-in Indic adapters remain; no provider
or paid resources were added. Optional fallback remains explicit, uses its
own credentials, and changing models invalidates paired token comparison.

Final regression checks: core 99, speech 70, evidence 85, frontend routes 2
pass, with no failures or skips. Frontend Chrome smoke: 58 pass, 0 fail/skip,
2 grouped manual limitations. Audio entry, seven standalone audio scripts,
Chromium neural smoke, pip check, compilation and check_core_export pass.
Startup on a separate localhost port returned health=200, ready=503 without
credentials and an explicit missing_credentials WebSocket error.

The existing user server reported recent live STT/TTS/chat activity but was
started before the last source edits. This is not a live pass of the final
build. A secure restart was requested; final live language/topic/code and
spoken output verification remain pending. Generated synthetic diagnostic
speech is outside Git and has not been treated as a microphone measurement.
Marathi/mixed questions and code scenes are covered by mocks; generated live
code correctness, acoustic barge-in, echo behavior and unseen questions still
need a headset session. Start with Set-Location D:\Aaroh followed by .\run.ps1,
enter credentials privately, select Reply Auto and export a redacted trace
if the provider interruption recurs.


### Code artifact and follow-up repair

Baseline: 38e72e352f9f82f57ebe1d309c73a82d875339ea. New code-memory
regressions against an unchanged detached baseline produced two failures and
four missing-feature errors. Reproductions confirm generic code commands lost
the preceding subject, mentioning Python alone forced code generation, and
there was no retained rendered code for line questions. A separate regression
confirmed a complete Python function with a blank line was rejected by the
CodeScene lines-as-Title minimum-length constraint.

The Repair code commit containing this report attaches generic code/example
follow-ups to the active learner request, distinguishes explanation from
explicit source-code generation, permits bounded blank source lines, and rejects
empty/unrelated/syntactically malformed Python responses. Python AST parsing
checks bounded syntax only; generated code is never executed in production,
and relevance heuristics do not establish algorithmic correctness.
Current-code memory is activated by a valid playback.start for the visual
clause, retained across interruption, cleared on a new topic/reset, and never
invented after failed generation. Line questions send the actual displayed
source to the model and pair bounded explanations/highlights with new clauses.
They do not count as local zero-request bypasses; token attempts remain recorded.
A missing artifact produces an explicit not-created/retry message. Completed
notes still require playback.complete and reject stale/duplicate receipts.

Example requests retain Kirchhoff's laws and ask for a concrete case or
numerical quantities/result. Invented example assumptions must be labelled;
model-only arithmetic must not claim trusted verification. Manual Reply
selection overrides voice language commands; Auto permits a requested language
on a follow-up and detected language on a fresh topic. Both modes have mock
regressions. Code errors now trace invalid JSON, syntax, subject mismatch or
scene shape as safe bounded categories.

Core 107, speech 70, evidence 85 and static routes 2 pass, with no failures or
skips. Frontend Chromium harness: 59 pass, 0 fail/skip, two grouped manual
limitations. Audio entry, seven standalone audio suites, neural Chromium smoke,
compilation, pip check and token export compatibility pass. Blank-line rendering,
indentation, Copy presence, active-line styling, interruption and receipt
boundaries are fixture checks, not live-provider correctness evidence.

Historical Interrupted messages arise from microphone worklet onset while
playback appears active; the trace is needed to distinguish learner speech,
echo or false onset. Provider interrupted playback is a separate server
provider_failure cut path. No matching historical redacted trace was supplied,
so neither acoustic cause nor the historical tutor_failed exception is known.
No VAD thresholds or provider models were changed on that assumption. Details ->
Save redacted JSON trace preserves safe cause/stage/status and IDs; provide its
local file path after reproducing a cutoff. No raw private audio or transcripts
should be committed. Existing Sarvam defaults/fallback selection are unchanged.

Only the verified D:\Aaroh server processes were stopped for a secure restart.
The updated private key prompt was opened but credential entry/startup was not
completed during this review. Final live STT transcription, spoken Hindi/Marathi,
examples, binary-search code correctness, physical microphone and acoustic
cutoff remain pending. Use Set-Location D:\Aaroh; .\run.ps1, enter the key in
PowerShell, then Ctrl+F5 and Reply Auto. Repeat the supplied conversation,
checking the code panel and exported redacted trace. No calibrated cutoff or
token-savings target is claimed.


### Ambiguous language and actual live-probe outcome

Subsequent real-session text included the STT final "I don't Hindi". A focused
regression reproduced that fragment overwriting the STEM request, causing the
next Marathi command to re-explain a language statement. The Refine language
commit asks for clarification for ambiguous negative-language fragments and
preserves the prior question. The prompt forbids language promises/readiness
preambles in place of the requested explanation. This is routing coverage,
not a guarantee that a generative model answers accurately.

A real-provider probe of the Repair code build did reach ready using generated
16 kHz mono speech input. During its first utterance the client connection
reset without a close frame (Windows network error 64), and the server process
was then absent. No complete live turn result was recorded. The cause of that
process exit is unknown without its terminal error/confirmation of a manual
stop. The probe did not use or record a physical microphone and supplied no
fake playback receipts. This is a failed/aborted live check, not a live pass.
The original private session's tutor_failed cutoff likewise remains unknown
without the redacted Details export; normal Interrupted markers before new
transcripts cannot alone distinguish genuine speech from echo or false VAD.

Network/protocol and malformed chat-data errors now have distinct safe codes
instead of generic tutor_failed. Exports retain a whitelisted exception type,
never its message, private URLs, credentials or private transcript payloads.
Regression tests first failed for RemoteProtocolError classification and the
ambiguous-language sequence, then passed after the changes.
Core 109, speech 70, evidence 85 and routes 2 pass (266 Python tests); Chrome
frontend 59 pass, 0 fail/skip, two grouped manual limitations remain. Audio
entry and stress/interrupt/neural checks pass as recorded above. A trusted
binary-search fixture is tested in Python -I -S against empty/single/duplicate/
missing-target cases; this is not execution of untrusted provider code.
Provider-generated code and spoken language/accuracy remain live-pending.
Next action: restart run.ps1, use a headset, ask the question and stay silent
for ten seconds. If a cutoff occurs without speaking, export the redacted
trace and provide its path plus the safe server traceback. Do not share keys.
