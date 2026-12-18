# Integrated candidate results

All counts below come from the integrated branch after the spoken-calculation correction. The test environment used Python 3.11 and Node on Windows.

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
| JavaScript syntax | 54 files passed |
| Classroom UI logic | 57 checks passed |
| Audio and classroom audio regressions | Passed, including 1,024 randomized classroom sequences and 1,000 simulated interruptions |
| RNNoise stream tests | 6 passed |
| Reconnect regression | 15 scenarios passed, 30 of 30 synthetic stress cycles recovered |
| Chrome classroom dashboard | Passed with fake capture device and real browser audio APIs |

Lexical retrieval matched 150 of 150 authored prompts and 74 of 74 benchmark cases. It matched 21 of 24 challenging prompts with zero incorrect confident resolutions. Warm retrieval latency in the 74-case benchmark had P50 0.795 ms and P95 1.759 ms. These are local retrieval measurements.

The live browser used a physical microphone and real Sarvam STT and TTS with Gemini chat. `/ready` reached 200 after provider operations. English Ohm's law and Hindi Kirchhoff explanations were recognized and spoken. The 12 V and 6 Ω question returned 2 A. A follow-up change to 3 Ω returned 4 A. An intentional interruption stopped the response while the session remained Live. A new session with 12 V and 3 Ω returned 4 A. A 15 V correction then asked what to calculate, and an explicit current request returned 5 A. Physical retesting of the correction through the current integrated server is still pending.

A fresh clone of the published branch also passed all 236 core tests. Its unmodified `run.ps1` installed the pinned dependencies from available cache, started with the ignored local `.env`, served `/health` with 200, and negotiated `context_v1` over WebSocket. The temporary clean-checkout server was stopped after verification.

One initial Kirchhoff turn produced a short rhyme instead of an explanation. A later Hindi Kirchhoff turn was technically correct but lengthy, with isolated list numbers in the transcript. The tutor prompt now explicitly prohibits unsolicited rhymes and numbered spoken markers, and the clause formatter strips list prefixes. The new prompt behavior has not been physically retested yet.

Final request regressions cover seven natural code generation phrasings, negative conceptual/code-explanation cases, the same-algorithm C++ switch, four English/Hindi/Marathi voltage requests, matrix-operation routing, missing matrix inputs, exact matrix values on screen, natural matrix speech, and spoken list markers. The new file contains 10 tests. They pass with the full 246-test core suite. Speech (70), evaluation (85), frontend (2), retrieval (56 passed, 1 skipped), and classroom evaluation (110) also pass after these edits. Dependency check, core export check, compilation and `git diff --check` pass.

Direct-provider Sarvam STT connection succeeded. One direct Sarvam TTS smoke produced two chunks and 40,960 PCM bytes, with 835.2 ms from connection to first PCM. This single observation is not a percentile or an audible latency measurement. Physical acoustic cutoff, browser render TTFA, and visual skew percentiles remain unmeasured.

The static-only frontend smoke command reported one failure because its Node child-process syntax check could not spawn in this execution environment. All 54 JavaScript files passed separate `node --check` execution. Browser classroom, reconnect, and neural smoke assertions were run with externally launched Chrome, preserving their original assertions.
