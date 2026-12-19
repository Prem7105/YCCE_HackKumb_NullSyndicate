# Aaroh

**Less typing, more talking.** A real-time, voice-first STEM tutor that listens and answers in Hindi, Marathi, English and code-mixed speech, and can be interrupted mid-sentence. Calculations are checked by a verified maths engine instead of trusting a language model.

**Team Null Syndicate · HackKumbh · Problem statement ED-02: a sub-second vernacular voice STEM engine.**

![Glacier Glass classroom showing a verified matrix determinant, the problem panel and the transcript](docs/assets/aaroh-verified-matrix.png)

<sub>Captured from the real application with local test fixtures (scripted speech recognition and a deterministic tutor stand-in). The matrix result was computed by the verified maths engine.</sub>

## The problem

Indian STEM learners often think and ask in Hindi or Marathi mixed with English technical words. Text chatbots slow them down. Voice assistants talk over students, lose track of earlier problems and can confidently state wrong arithmetic.

## Our approach

Aaroh is a full-duplex voice tutor built for that classroom:

- **Speak naturally.** Hindi, Marathi, English, Hinglish and Minglish, with English STEM terms preserved.
- **Interrupt anytime.** Speech detection runs in the browser and cuts playback locally.
- **Trust the numbers.** Explicit calculations are extracted as structured requests and solved by a deterministic, unit-aware engine.
- **Keep the thread.** Up to six problems are remembered per session, each with its own variables, code and visuals.
- **See it.** Formulas, matrices, binary-search arrays and code are drawn in sync with the spoken explanation.
- **Learn actively.** Viva, teach-back, revision and exportable notes.

## Key capabilities

| Capability | Status |
|---|---|
| Real-time multilingual voice loop (STT → tutor → TTS) | Implemented |
| Browser voice-activity detection (Silero, local WASM) with an energy fallback | Implemented |
| Barge-in interruption with exact playback receipts | Implemented |
| Automatic reconnection (5 attempts, fresh session) | Implemented |
| Session-scoped topic memory and a topic selector | Implemented (`AAROH_CONTEXT_V1=1`) |
| STEM ambiguity resolution (for example "node", "bias", "power") | Implemented (with context enabled) |
| Reviewed STEM source references, lexical retrieval | Implemented (`AAROH_RAG_MODE=lexical`) |
| Verified maths: units, algebra, calculus, matrices, probability | Implemented |
| Code display, line highlighting and line explanations | Implemented. Generated code is never executed. |
| Viva, teach-back, revision and notes with Markdown/PDF export | Implemented |
| Classroom hold-to-talk | Implemented |
| Hybrid (E5) retrieval | Experimental, disabled. No verified local weights. |
| RNNoise noise suppression | Experimental, not in the live audio path |
| Speaker verification and enrollment | Experimental (`experiments/`), not in the product |

## Architecture

```mermaid
flowchart LR
    Mic["Microphone"] --> Worklet["AudioWorklet duplex<br/>static/audio.js"]
    Worklet <--> VAD["Silero VAD<br/>Web Worker, local WASM"]
    Worklet -->|"speech events and PCM"| WS["WebSocket /voice<br/>FastAPI app.py"]
    WS --> STT["Sarvam Saaras v4<br/>streaming STT, code-mix"]
    STT --> Router["Intent and context router"]
    Router --> Memory["Topic memory<br/>up to 6 problems"]
    Router --> RAG["STEM retrieval<br/>reviewed cards"]
    Router --> Path{"Reply path"}
    Path -->|"calculation or code"| Extract["LLM JSON extraction"]
    Extract --> Maths["Verified maths<br/>SymPy and Pint"]
    Extract --> Code["Code validation<br/>never executed"]
    Path -->|"explanation"| Tutor["Streaming LLM tutor"]
    Maths --> TTS["Sarvam Bulbul v4-flash TTS"]
    Code --> TTS
    Tutor --> TTS
    TTS -->|"PCM and synced visual scene"| WS
    WS --> Worklet
    Worklet -->|"playback start, complete or cut receipts"| WS
```

### Speech, language model and synthesis

- **Speech-to-text.** Sarvam Saaras v4 realtime streaming in code-mix mode. A per-session vocabulary of up to 50 keyterms is confirmed by the provider before it is shown as active.
- **Tutor model.** Sarvam `sarvam-105b-conversations` by default. You can configure `gemini`, `groq` or a local loopback `ollama` model instead, plus an optional fallback provider.
- **Text-to-speech.** Sarvam Bulbul v4-flash, synthesised clause by clause so audio starts before the full answer exists.
- **Failures.** Provider failures produce coded, user-facing messages (rate limit, timeout, empty answer, credentials) and the session continues. Fatal credential errors stop without retry loops.

### Full-duplex interruption pipeline

1. The browser worklet plays tutor audio while still listening. Silero VAD scores microphone windows locally (neural thresholds 0.6 on / 0.35 off), and an echo guard compares the microphone against rendered output.
2. When the student speaks over the tutor, the worklet **cuts playback locally first**, then notifies the server, which cancels the turn.
3. Conversation history and notes record only what was actually played. The server commits text only after `playback.start` / `playback.complete` receipts, so cut-off speech is never treated as heard.
4. If the network drops, the client reconnects with exponential backoff (up to five attempts) and opens a clearly labelled fresh session. Notes and the mute setting are kept.

### Session-scoped context memory

With `AAROH_CONTEXT_V1=1`, each WebSocket session owns a topic memory of up to six problem threads. A thread stores its verified variables and units, the displayed code version, the visual cursor, recent answers and viva state.

- Say "Back to Kirchhoff…", or click a problem in the **Classroom** panel, to switch threads.
- Selections are revision-checked. Stale or busy selections are refused with a fresh server snapshot.
- Switching restores the problem's visual and exact displayed code without replaying audio.
- Memory is per session. A reconnection starts a fresh session.

### STEM ambiguity resolution and retrieval

- **Ambiguous terms.** The context router asks before guessing for these terms: node, bias, power, root, field, gradient, weight, sample, function, frequency and graph. For example, "What is a node?" → *circuit junction or graph vertex?* This works in English, Hinglish and Devanagari.
- **Retrieval.** `stem_rag` searches reviewed cards (circuits, algebra, calculus, probability, graphs, signals, machine learning) under a 350 ms deadline. It shows at most two reviewed source references per answer, and it rejects unknown topics instead of inventing sources.

### Verified mathematics engine

For explicit numerical tasks, the language model only extracts a JSON request: quantities, units, relation and target. `math_engine.py` then evaluates it with SymPy and Pint:
- allowlisted operations only, never `eval`
- a 2 s time limit
- bounded worker slots

Supported operations: calculate, convert, percentage, probability, solve, differentiate, integrate, and matrix operations (add, multiply, transpose, determinant, inverse).

Results appear as a **Verified calculation** card with steps. Invalid or impossible inputs make Aaroh ask for the missing information instead of answering.

### Programming explanations and visualisations

- **Code requests** such as "Write binary search in Python", "Show binary search in Python" or "Write the same thing in C++" produce a code card of at most 24 lines with line numbers and **Copy**.
- **Validation.** Python is checked with `ast` only, and other languages get structural checks. **Generated code is never executed.**
- **Line explanations.** Requests like "Explain line 4 in Hindi", "चौथी लाइन समझाओ" or "ओळ 3 समजावून सांग" highlight and explain one line.
- **Visuals.** The renderer (`static/visuals.js`) draws formulas, step lists, matrix grids, binary-search arrays and code using text nodes only.

![Glacier Glass classroom showing a binary-search code lesson and array visual](docs/assets/aaroh-topic-code-restore.png)

<sub>Local fixture capture: real backend, routing, topic memory and renderer; scripted recognition and synthetic tutor text.</sub>

### Viva, teach-back and notes

- **Viva.** The model writes the question, but numerical expected answers come from the verified engine. Grading is local, with results tracked as Independent, Assisted, Unresolved and Ungraded, and hints are available.
- **Teach-back.** The student explains a concept and Aaroh replies with a transfer question.
- **Notes.** Built only from server-confirmed content, with English, Hindi or Marathi headings, and exportable as Markdown or a PDF via Print.

### Classroom hold-to-talk

In noisy rooms, switch to **hold mode**. The microphone gate opens only while **Hold to speak** (or Space or Enter) is held. Release, window blur, a hidden tab and mute all close it. The audio worklet acknowledges every state with a sequence number before input is reopened.

## Technology stack

| Layer | Technology |
|---|---|
| Server | Python 3.11, FastAPI, Uvicorn, WebSockets, httpx |
| Maths | SymPy, Pint, NumPy |
| Speech and LLM | Sarvam Saaras v4 (STT), Bulbul v4-flash (TTS), Sarvam chat (default), optional Gemini, Groq or Ollama |
| Browser | Plain JavaScript, AudioWorklet, Web Workers, onnxruntime-web (WASM), Silero VAD |
| Retrieval | Curated JSON cards with a lexical ranker; optional E5 (experimental) |
| Testing | `unittest`, Node test scripts, headless Chrome via the DevTools protocol |

## Installation (Windows)

Requirements:
- Windows 10 or 11
- Python 3.11 with the `py` launcher
- Google Chrome
- A headset
- A Sarvam API key

```powershell
git clone https://github.com/Prem7105/YCCE_HackKumb_NullSyndicate.git
cd YCCE_HackKumb_NullSyndicate
Copy-Item env.example .env        # then edit .env locally — never commit it
.\run.ps1                         # creates .venv with Python 3.11 and installs requirements.txt
```

`run.ps1` creates the virtual environment, installs the pinned requirements, reads `.env` and serves the app on `http://127.0.0.1:8000`. Use `-Port <n>` for another port and `-NoPrompt` to skip interactive prompts.

### Environment variables

Use placeholders only in shared files. Keep real values in your local, git-ignored `.env`.

```dotenv
SARVAM_API_KEY=your-sarvam-api-key           # required: STT, TTS and default chat
CHAT_PROVIDER=sarvam                         # sarvam | sarvam-legacy | gemini | groq | ollama
# GEMINI_API_KEY=your-gemini-api-key         # only if CHAT_PROVIDER=gemini
# GROQ_API_KEY=your-groq-api-key             # only if CHAT_PROVIDER=groq
# CHAT_FALLBACK_PROVIDER=                    # optional second provider
AAROH_INDIC_ADAPTERS=0                       # 1 routes through the Indic adapters
TOKEN_EVAL_MODE=optimized                    # optimized | baseline (token ablation)
# AAROH_ALLOWED_ORIGINS=https://your.domain  # extra HTTPS origins allowed to open /voice
```

The classroom flags are process settings. Set them in PowerShell before launching:

| Variable | Default | Purpose |
|---|---|---|
| `AAROH_CONTEXT_V1` | `0` | `1` enables topic memory, the problem selector and ambiguity resolution |
| `AAROH_RAG_MODE` | `off` | `lexical` enables reviewed source references (`hybrid` is experimental) |
| `AAROH_E5_DIR` | unset | Local model folder for experimental hybrid retrieval |

### Demo startup

```powershell
$env:AAROH_CONTEXT_V1 = '1'
$env:AAROH_RAG_MODE   = 'lexical'
$env:AAROH_INDIC_ADAPTERS = '1'
$env:TOKEN_EVAL_MODE  = 'optimized'
.\run.ps1 -NoPrompt -Port 8104
```

Open `http://127.0.0.1:8104` in Chrome (only localhost or HTTPS can use the microphone), click **Start live session** and allow the microphone.
- `/health` confirms the server is up.
- `/ready` reports ready only after live STT, chat and TTS operations succeed; a fresh process can return 503 until then.

More detail: [docs/DEMO_START.md](docs/DEMO_START.md) · [docs/DEMO_RECOVERY.md](docs/DEMO_RECOVERY.md).

## Example conversations

| Learner says | What Aaroh does |
|---|---|
| "Explain Kirchhoff's current law with a junction example." | Starts a *circuits* problem and may attach a reviewed OpenStax source chip |
| "किर्चॉफचा नियम पुन्हा मराठीत समजावून सांगा" | Same problem, answer in Marathi with English STEM terms |
| "अगर current 2 ampere और resistance 6 ohm है तो voltage कितना होगा?" | **Verified calculation:** V = I × R = 12 V |
| "Sorry, resistance 8 ohm hai, ab voltage kitna hoga?" | Updates R and recomputes **V = 16 V** |
| "What is a node?" / "नोड क्या है?" | Asks: circuit junction or graph vertex? |
| "Write Python code for binary search" → "Explain line 4 in Hindi" | Code card, then line 4 highlighted with a Hindi explanation |
| "Back to Kirchhoff. What was the current if 6 coulombs passed in 2 seconds?" | Switches back to the circuits problem: **I = 3 A** (verified) |
| *(talks over Aaroh)* "Stop — just the formula." | Playback stops instantly; the short answer follows |

## Test results

Current integration checks on Python 3.11 and Node for Windows are recorded in [docs/FINAL_TEST_RESULTS.md](docs/FINAL_TEST_RESULTS.md). The complete core suite used the safe context defaults with all five optional latency switches enabled.

| Check | Result |
|---|---|
| Core Python | 274 passed |
| Speech Python | 70 passed |
| Evaluation Python | 85 passed |
| Frontend Python | 2 passed |
| STEM retrieval Python | 57 run, 56 passed, 1 skipped (optional E5 assets) |
| Classroom evaluation Python | 110 passed |
| JavaScript syntax | 45 frontend and test files passed direct checks |
| Glacier Glass dashboard | Direct Chrome checks passed nine viewport sizes, core navigation, fake-microphone Start/Mute/End and one gated hold-mode reconnect |
| Classroom UI logic | 57 checks passed |
| Audio and classroom-audio regressions | Passed, including 1,024 randomized classroom sequences and 1,000 simulated interruptions |
| Reconnect regression (Chrome) | Earlier release passed 15 scenarios and 30 synthetic stress cycles; current launcher blocked by environment `EPERM` |

The current Python groups total 597 passed and one skipped optional E5 case. The full core suite under the demo context flags reports four legacy fixture errors and two failures with the latency switches both enabled and disabled. Dedicated context and integration groups pass. Current physical microphone and acoustic metrics remain pending.

Five optional switches enable latency tracing, STT PCM batching, narrow local STEM routing, approved knowledge reuse and selective TTS audio reuse. They are disabled in `env.example`. The live dashboard shows their measured route, cache events, STT write reduction, avoided calls and token ledger. One live-provider typed cold/warm cache pair and a separate reproducible synthetic benchmark are documented in [docs/FINAL_TEST_RESULTS.md](docs/FINAL_TEST_RESULTS.md).

## Measurements: physical vs synthetic

We keep these strictly separate.

**Synthetic and local (reproducible from this repository)**
- **Lexical retrieval.** It matched 150/150 authored prompts, 74/74 benchmark cases and 21/24 challenging prompts, with zero incorrect confident resolutions. Warm retrieval latency in the 74-case benchmark was p50 0.795 ms and p95 1.759 ms. These are local retrieval timings, not voice latency. See [docs/FINAL_TEST_RESULTS.md](docs/FINAL_TEST_RESULTS.md) and [docs/stem-rag.md](docs/stem-rag.md).
- **Interruption, reconnection and playback.** Correctness is covered by deterministic regression suites, including the simulated interruptions and reconnect scenarios above.

**Physical observations (live browser, physical microphone, real providers)**

From [docs/FINAL_TEST_RESULTS.md](docs/FINAL_TEST_RESULTS.md):
- English and Hindi explanations were recognised and spoken.
- Verified calculations worked live: 12 V across 6 Ω returned 2 A, and changing to 3 Ω returned 4 A.
- An intentional interruption stopped the response while the session stayed live.
- A single direct TTS smoke test measured 835.2 ms from connection to first PCM. That is one observation, not a percentile, and not audible latency.

**Not yet measured** (targets in [EVAL_REPORT.md](EVAL_REPORT.md)):
- calibrated acoustic interruption cutoff
- audible time-to-first-audio percentiles
- visual sync skew
- live term recall
- classroom noise false starts
- token savings

We do not claim these.

## Repository structure

```text
app.py                FastAPI server, /voice WebSocket, reply routing, providers glue
session.py            Per-session state, receipts, learning state
router.py             Local intents (stop, slow, code-line, navigation) and numeric detection
context_router.py     Topic/ambiguity resolution across languages
context_engine.py     Immutable per-turn context assembly
topic_memory.py       Up to six problem threads per session
math_engine.py        Verified maths (SymPy + Pint), allowlisted operations
learning.py           Viva and teach-back helpers
stem_rag/             Reviewed STEM cards, lexical/dense ranking, validator
providers/            Chat, TTS and Indic adapter providers
static/               Browser app: main.js, audio.js (worklet), vad-worker.js, visuals.js, notes.js,
                      classroom-ui/, models/ (Silero VAD + onnxruntime-web)
evaluation/           Evidence tooling and evaluation checks
experiments/          Experimental classroom audio: enhancement, speaker verification
tests/                core, speech, eval, frontend, stem_rag, classroom_eval, audio
docs/                 Demo start/recovery, test results, limitations, design and evidence notes
run.ps1               Windows launcher (Python 3.11 venv, requirements, .env)
```

## Testing

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/core -v
.\.venv\Scripts\python.exe -m unittest discover -s tests/speech -v
.\.venv\Scripts\python.exe -m unittest discover -s tests/eval -v
.\.venv\Scripts\python.exe -m unittest discover -s tests/frontend -v
.\.venv\Scripts\python.exe -m unittest discover -s tests/stem_rag -v
.\.venv\Scripts\python.exe -m unittest discover -s tests/classroom_eval -v
.\.venv\Scripts\python.exe -m evaluation.check_core_export
.\.venv\Scripts\python.exe -m stem_rag.validate
node test_audio.js
node tests/audio/stress.js
node tests/audio/classroom/run.js
node tests/frontend/classroom/run.js
node tests/frontend/classroom/browser.js "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
node tests/frontend/reconnect/run.js "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
node tests/audio/neural-smoke.js "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
```

No test needs an API key, a microphone or a live provider. The browser tests use Chrome's fake media device.

## Privacy and local data handling

- **API keys stay on the server.** They are read from the local `.env`, which is git-ignored, and are never sent to the browser.
- **The `/voice` socket** accepts only same-host localhost pages, or HTTPS origins you explicitly allow.
- **No database.** Transcripts, audio and prompts are not logged or written to disk by the server.
- **Notes stay in the browser** until you download or print them.
- **The diagnostic export** (Settings → Save redacted JSON trace) contains allowlisted timing fields and codes only, never transcripts or provider messages.
- **Microphone lifecycle.** Mute disables the track, End stops it, and hold mode gates audio to zero (the browser indicator stays on while the session is live).
- **Experimental speaker enrollment** (not in the product) requires explicit adult consent, keeps embeddings in memory only, and wipes them on delete.

## Known limitations

From [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) and our independent audit:

- **Unmeasured latency.** Acoustic interruption cutoff and audible time-to-first-audio have no calibrated measurements.
- **Classroom trials pending.** Physical classroom-noise, hold-to-talk reconnection and multi-session trials are still to be run.
- **Reconnection is a fresh session.** Topic memory and a pending viva do not resume; notes are kept.
- **Live answer quality varies,** for example an occasional overly long or off-style explanation.
- **Verified paths require enough information.** Natural Python and C++ code requests, supported matrix verbs and named electrical quantities reach their structured paths. Missing matrix entries or ambiguous quantities prompt for clarification.
- **Experimental features.** Hybrid E5 retrieval, RNNoise suppression and speaker verification are experimental and disabled in the product.
- **Echo replay tests** need the public Free Spoken Digit Dataset recordings, which are not redistributed here.

## Team Null Syndicate

Primary contributions by commit history:

| Member | Primary contributions |
|---|---|
| Prem Yadav ([@Prem7105](https://github.com/Prem7105)) | Lead and integration; core voice pipeline, context memory and routing, frontend recovery |
| Yasharth Poddar | Classroom audio, hands-free and hold-to-talk worklet protocol |
| Shrau2108 | STEM retrieval, domain safety and retrieval quality |
| Chinmay Tawade | Classroom interface, topic selector and visual polish |
| Mayank Asutkar | Evaluation framework and classroom evidence |
