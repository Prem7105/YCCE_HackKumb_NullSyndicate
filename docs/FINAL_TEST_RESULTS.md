# Release candidate results

The counts below were checked after merging the Glacier Glass interface and demo README into `release/aaroh-final`. The test environment used Python 3.11 and Node on Windows.

| Check | Result |
| --- | --- |
| Core Python | 246 passed after final request fixes |
| Speech Python | 70 passed |
| Evaluation Python | 85 passed |
| Frontend Python | 2 passed |
| STEM retrieval Python | 56 passed, 1 skipped for optional E5 assets |
| Classroom evaluation Python | 110 passed |
| Core export validation | Passed with synthetic data |
| Dependency check | Passed |
| Python compilation | Passed |
| JavaScript syntax | 57 files passed |
| Glacier Glass design smoke | 59 passed, 2 manual checks unverified |
| Classroom UI logic | 57 checks passed |
| Audio and classroom audio regressions | Passed, including 1,024 randomized classroom sequences and 1,000 simulated interruptions |
| RNNoise stream tests | 6 passed |
| Reconnect regression | 15 scenarios passed, 30 of 30 synthetic stress cycles recovered |
| Chrome classroom dashboard | Passed with fake capture device and real browser audio APIs |

Lexical retrieval matched 150 of 150 authored prompts and 74 of 74 benchmark cases. It matched 21 of 24 challenging prompts with zero incorrect confident resolutions. Warm retrieval latency in the 74-case benchmark had P50 0.795 ms and P95 1.759 ms. These are local retrieval measurements.

The live browser used a physical microphone and real Sarvam STT and TTS with Gemini chat. `/ready` reached 200 after provider operations. English Ohm's law and Hindi Kirchhoff explanations were recognized and spoken. The 12 V and 6 Ω question returned 2 A. A follow-up change to 3 Ω returned 4 A. An intentional interruption stopped the response while the session remained Live. A new session with 12 V and 3 Ω returned 4 A. A 15 V correction then asked what to calculate, and an explicit current request returned 5 A. Physical retesting of the correction through the current integrated server is still pending.

A separate clean checkout of the backend candidate passed the full 246-test core suite twice. The previously observed retrieval-evidence test passed in both runs and in 12 focused fresh-process repetitions. The isolated failure has not reproduced, so its cause remains unconfirmed.

One initial Kirchhoff turn produced a short rhyme instead of an explanation. A later Hindi Kirchhoff turn was technically correct but lengthy, with isolated list numbers in the transcript. The tutor prompt now explicitly prohibits unsolicited rhymes and numbered spoken markers, and the clause formatter strips list prefixes. The new prompt behavior has not been physically retested yet.

Final request regressions cover seven natural code generation phrasings, negative conceptual/code-explanation cases, the same-algorithm C++ switch, four English/Hindi/Marathi voltage requests, matrix-operation routing, missing matrix inputs, exact matrix values on screen, natural matrix speech, and spoken list markers. The new file contains 10 tests. They pass with the full 246-test core suite. Speech (70), evaluation (85), frontend (2), retrieval (56 passed, 1 skipped), and classroom evaluation (110) also pass after these edits. Dependency check, core export check, compilation and `git diff --check` pass.

Direct-provider Sarvam STT connection succeeded. One direct Sarvam TTS smoke produced two chunks and 40,960 PCM bytes, with 835.2 ms from connection to first PCM. This single observation is not a percentile or an audible latency measurement. Physical acoustic cutoff, browser render TTFA, and visual skew percentiles remain unmeasured.

The merged Glacier Glass design smoke passed 59 checks and marked two manual checks unverified. All 57 JavaScript files passed `node --check`. The classroom browser test passed nine responsive layouts, and the Chrome audio and neural VAD smokes passed with synthetic input. The complete reconnect suite passed 15 scenarios.

The release checkout started through the unmodified `run.ps1` with the ignored local `.env` and classroom flags. It served `/health`, Glacier styles, and the Silero model with HTTP 200. A WebSocket connection received `ready` with `context_v1=true`. `/ready` remained 503 before all three provider stages had completed in that server process. A separate bounded direct-provider smoke using this checkout connected to Sarvam STT, received a nonempty Gemini chat reply with 20 provider-reported tokens in 1,474 ms, and received three Sarvam TTS chunks containing 46,200 PCM bytes in 4,179 ms. These are single direct-provider observations, not application or audible latency percentiles.

One locally synthesized three-second utterance was streamed at real-time pace through this release server's `/voice` socket. Sarvam returned the final transcript “Explain Kirchhoff Current Law in Hindi.” and the server sent a nonempty 11,000-byte first PCM chunk. Speech start to first server PCM was 6,165 ms, including the three-second input. The test stopped after first PCM and supplied no playback receipts. It establishes the application provider path through first audio, without claiming a completed or audible answer. `/ready` remained 503 because chat and TTS had not completed in the server process.

A second bounded synthetic-speech turn on the same release server received one final STT transcript, 42 PCM packets, and 10 playback-end clauses. Speech end to first server PCM was 1,407.5 ms for this single trial. The probe supplied no playback receipts and did not measure browser rendering or acoustic output. After all three provider stages completed, `/ready` returned 200 with STT, chat, and TTS checks true. Physical TTFA and interruption targets remain unverified.
