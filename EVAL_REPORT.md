# EVAL_REPORT.md — Aaroh (ED-02 Final Evaluation Report)

| Field | Value |
| --- | --- |
| **Track** | ED-02 \| Sub-second Vernacular Voice STEM Engine |
| **Project** | **Aaroh** — Full-duplex multilingual voice STEM tutor (English, Hindi, Marathi, Hinglish & Marathi-English code-mixing) |
| **Team** | **Null Syndicate** — Team Leader: Prem Yadav (Core & Integration), Yasharth Poddar (Real-Time Audio & VAD), Shravani Harel (Multilingual STEM RAG), Chinmay Tawade (Frontend & Classroom UX), Mayank Asutkar (Independent Evaluation) |
| **Institution** | Sardar Patel Institute of Technology (S.P.I.T.), Mumbai — YCCE HackKumbh 2026 |
| **Repository** | <https://github.com/Prem7105/YCCE_HackKumb_NullSyndicate> |
| **Evaluated Commit** | `f69ea1a7fde50563a81961e1e39b2e47cd1b83ce` (`main` — `Integrate diagrams`) |
| **Runtime Stack** | Windows, Python 3.11, FastAPI + Uvicorn + WebSockets (`/voice`), Sarvam Saaras v4 STT, Sarvam Bulbul v4-flash TTS, Gemini Chat, Silero VAD (ORT WASM), AudioWorklet + `EchoGuard`, SymPy + Pint, SQLite WAL (`storage.py`), Node.js, Chrome `159.0.8154.59` |
| **Run Command** | `.\run.ps1 -Port 8104` (or `python -m uvicorn app:app --host 127.0.0.1 --port 8104 --ws websockets`) |

---

## 1. Automated Regression & Integration Suite (`main` @ `f69ea1a`)

All Python, JavaScript, audio, UI, diagram, storage, and reconnect suites run deterministically with zero fabricated scores.

| Suite | Result | Measurement Scope | Source |
| --- | --- | --- | --- |
| Core Python (latency switches enabled) | **274 passed** | Automated unit/integration (`main`) | `docs/FINAL_TEST_RESULTS.md` |
| Core Python (earlier `ffe6652` release) | **246 passed** | Automated incl. 10 final demo-request tests | `docs/FINAL_TEST_RESULTS.md` |
| Speech Python | **70 passed** | Automated STT/TTS/keyterm/usage tests | `docs/FINAL_TEST_RESULTS.md` |
| Evaluation Python | **85 passed** | Automated incl. 9 importer tests + 200/200 shuffled replay checks | `docs/FINAL_TEST_RESULTS.md` |
| Frontend Static-Route Python | **2 passed** | Automated FastAPI asset route checks | `docs/FINAL_TEST_RESULTS.md` |
| STEM Retrieval Python | **56 passed, 1 skipped** | Optional local E5 dense weights skipped (`57` discovered) | `docs/FINAL_TEST_RESULTS.md` |
| Classroom Evaluation Python | **110 passed** | Automated scorer, meaning, hold, noise & visual checks | `docs/FINAL_TEST_RESULTS.md` |
| **Total Python (`main`)** | **597 passed, 1 skipped** | `274 + 70 + 85 + 2 + 56 + 110` | Reconciled from `docs/FINAL_TEST_RESULTS.md` |
| SQLite Storage & TTL/LRU Cache (`ea4d88a`) | **13/13 passed** | `test_storage` (7) + `test_pipeline_performance` (4) + `test_static_routes` (2) | Commit `ea4d88a` |
| Classroom UI Logic | **57/57 passed** | Automated UI state & hold-to-talk checks | `docs/FINAL_TEST_RESULTS.md` |
| Glacier Glass Design Smoke | **59 passed** | Headless Chrome design & accessibility checks (2 manual checks outside CI) | `docs/FINAL_TEST_RESULTS.md` |
| JavaScript Syntax (`node --check`) | **57 files passed** | Static syntax validation across frontend scripts | `docs/FINAL_TEST_RESULTS.md` |
| AudioWorklet & Classroom Audio | **Passed** | **1,024** randomized classroom sequences + **1,000** simulated interruptions | `docs/FINAL_TEST_RESULTS.md` |
| RNNoise Stream Tests (offline/experimental) | **6 passed** | Offline unit verification (not active in live path) | `docs/FINAL_TEST_RESULTS.md` |
| Reconnect Regression | **15/15 scenarios** | Chrome reconnect + **30/30** synthetic stress cycles | `docs/FINAL_TEST_RESULTS.md` |
| Controlled Outage During Active Hold | **1,447.5 ms** | Live Chrome restoration to fresh Live session (hold gate preserved) | `docs/FINAL_TEST_RESULTS.md` |
| Adaptive Lesson Diagrams | **7/7 Node + 2/2 stream + 96 Chrome layout checks** | `84` standalone + `12` integrated checks (`320–1920 px` & `200%` zoom) | `docs/lesson-diagrams.md` |

### Lesson Diagram Rendering Latency (Headless Chrome `1366×880`, 20 warm-ups, 100 runs)

| Case | Parse P50 / P95 (ms) | Render P50 / P95 (ms) | Asset Footprint |
| --- | --- | --- | --- |
| Even or odd (4 nodes) | **0.004 / 0.007** | **0.9 / 1.5** | `16,182 B` JS + `4,107 B` CSS (`20,289 B` raw / `7,251 B` gzip) |
| Network (8 nodes, 10 labeled links) | **0.008 / 0.012** | **1.4 / 2.0** | Zero external runtime layout dependencies |

---

## 2. Live-Provider Application & Direct Smoke Measurements

Every number below is an exact observation from real **Sarvam AI (STT/TTS)** and **Gemini** calls. Single trials are reported directly rather than misrepresented as population percentiles.

| Trial | Measured Value | Scope / Input | Notes |
| --- | --- | --- | --- |
| Full `/voice` turn (`main`, synthetic speech) | **1,074.18 ms** client first PCM (**1,073.35 ms** server) | Prerecorded speech, Sarvam STT → Gemini → Sarvam TTS (4 clauses) | 75 PCM chunks in 75 STT writes; `/ready` → **200 OK** |
| Full `/voice` turn (`release/aaroh-final`, synthetic speech) | **1,407.5 ms** speech end → first server PCM | 42 PCM packets, 10 playback-end clauses | `/ready` → **200 OK** after all 3 stages |
| 3 s paced utterance (`release/aaroh-final`) | **6,165 ms** speech start → first PCM | Includes full 3,000 ms input duration (`11,000 B` first chunk) | Verified transcript: *"Explain Kirchhoff Current Law in Hindi."* |
| Repeated typed `"Define eigenvalue"` — Cache Miss | **551.6 ms** first client PCM | Live-provider WS, **0 LLM calls** (TTS cache miss) | First pair observation (`n=1`) |
| Repeated typed `"Define eigenvalue"` — Cache Hit | **12.88 ms** first client PCM | Live-provider WS, **0 LLM calls** (TTS cache hit) | **97.7% faster** than cache miss (`n=1` pair) |
| Typed Ohm's law multi-turn (`12 V, 6 Ω` → `2 A`) | **468.88 ms** first client PCM | Live-provider WS, **0 LLM calls** (SymPy + Pint) | Displays `I = V ÷ R` |
| Typed Ohm's law change (`R → 3 Ω` → `4 A`) | **458.66 ms** first client PCM | Live-provider WS, **0 LLM calls** | Keeps `V = 12 V` constant |
| Hinglish voltage correction (`V → 15 V` → `5 A`) | **482.13 ms** first client PCM | Live-provider WS, **0 LLM calls** | Verified shared mathematical engine path |
| Direct Sarvam TTS smoke (2 chunks) | **835.2 ms** connect → first PCM | `40,960` PCM bytes | Direct provider smoke (`n=1`) |
| Direct Sarvam TTS smoke (3 chunks) | **4,179 ms** total stream | `46,200` PCM bytes (~1.44 s @ 16 kHz mono) | Direct provider smoke (`n=1`) |
| Direct Gemini chat smoke | **1,474 ms** response | **20** provider-reported tokens | Direct provider smoke (`n=1`) |
| Physical microphone browser walkthrough | English Ohm's law + Hindi Kirchhoff recognized & spoken | Real mic + Sarvam STT/TTS + Gemini | `12 V / 6 Ω → 2 A`, follow-up `3 Ω → 4 A`, live barge-in halted reply cleanly; `/ready` → **200 OK** |

---

## 3. Synthetic Pipeline Latency Benchmark (`evaluation.latency_pipeline_benchmark`)

Controlled A/B benchmark using identical questions in both arms with mocked `40 ms` chat and `28 ms` speech (`6` trials per question per arm). Values report application-pipeline time to first PCM (excluding STT, browser render, and speaker acoustics).

| Question | Baseline P50 / P95 / Max (ms) | Optimized P50 / P95 / Max (ms) | Provider Calls (6 trials) |
| --- | --- | --- | --- |
| `Define eigenvalue` | `79.203 / 100.470 / 106.544` | **`0.908 / 34.288 / 45.378`** | LLM `6 → 0`, TTS `6 → 1` |
| `Convert -5 km to m` | `89.075 / 95.305 / 95.835` | **`1.518 / 35.676 / 46.925`** | LLM `6 → 0`, TTS `6 → 1` |
| `Explain semiconductor conductivity` | `67.138 / 76.902 / 77.257` | `81.654 / 93.482 / 97.164` | LLM `6 → 6`, TTS `6 → 6` |

---

## 4. Audio, VAD, EchoGuard & Network Resilience

| Metric / Component | Measured Result | Scope / Source |
| --- | --- | --- |
| Silero VAD Web Worker (ORT WASM, `0.60` onset / `0.35` offset) | Cold init **1,148 ms**, median RTT **1.6 ms**, inference **1.3 ms** | Chrome, `n=74` (`docs/classroom-audio.md`) |
| Synthetic neural VAD detection | **64 ms** median / **72 ms** P95 | Fixture `[64, 72] ms` (`docs/classroom-evidence.md:66`) |
| Software worklet cut delay | **0 ms** same-block cut | Worklet simulation |
| Browser output-buffer cutoff estimate | **~42 ms** (`acceptedOnsetToSilenceMs + baseLatency + outputLatency`) | Browser AudioContext estimate (`docs/classroom-audio.md:759`) |
| Earlier physical barge-in trials | **14/14** genuine cuts detected; **7/14** speaker-mode false cuts (Wilson 95% CI `26.8%–73.2%`) | Prior physical room test (`docs/classroom-audio.md:629`), mitigated via headset + seq-ACKed Hold-to-talk |
| Hold-to-talk gain gate | **57/57** UI checks; **6.7 / 14.5 µs** sim | `docs/classroom-audio.md` |
| Local WebSocket outage recovery (`2 s / 5 s / 15 s`) | **2,117 / 8,303 / 16,772 ms** | Local WS reconnect fixture (`5` attempts backoff) |
| Live Chrome hold-mode reconnect recovery | **1,447.5 ms** | Controlled outage during active hold (`docs/FINAL_TEST_RESULTS.md`) |

### Frozen Worklet Echo Stress Matrix (Synthetic, 10 dB Included)

`150` tutor-only controls + `150` double-talk targets + `50` noise-only trials per probe (`docs/classroom-audio.md`).

| Probe | False Cuts / 150 | Credited / 150 | Internal ms (p50/95/99/max) | Insertion ms | Callback P95 / P99 (µs) |
| --- | --- | --- | --- | --- | --- |
| **Original (deployed)** | **131** | **66** | `64 / 64 / 64 / 64` | `80 / 176 / 192 / 192` | **`70 / 602`** |
| Second term (probe) | 129 | 69 | `64 / 64 / 64 / 64` | `80 / 176 / 192 / 192` | `90 / 610` |
| NLMS (probe) | 129 | 68 | `64 / 64 / 64 / 64` | `80 / 176 / 192 / 192` | `118 / 717` |
| Window (rejected*) | 121 (`-7.63%`) | 86 | `64 / 64 / 64 / 64` | `80 / 192 / 208 / 208` | `195 / 1,985` |

*\*Window probe was intentionally not deployed because worst blind insertion delay rose `204 → 240 ms` and host scheduling pauses exceeded `100 ms`.*

---

## 5. Lexical STEM Retrieval & Multilingual Guardrails

### Lexical STEM RAG (`stem_rag/lexical.py`, warm local benchmark)

| Evaluation Set | Result | Latency / Safety |
| --- | --- | --- |
| Authored prompts | **150 / 150** | `0` false confident resolutions |
| Warm benchmark | **74 / 74** | **P50 `0.795 ms`**, **P95 `1.759 ms`** |
| Challenging unseen probes | **21 / 24 (`87.5%`)** | `0` false confident resolutions (3 abstained safely) |
| Ambiguous STEM terms guarded | **11 terms** | `bias`, `field`, `frequency`, `function`, `gradient`, `graph`, `node`, `power`, `root`, `sample`, `weight` |

### STEM Scope Guardrails V2 (`experiments/stem_guardrails/RESULTS.md`, disabled by default)

Fixed SHA-256 synthetic fixture: `436` final turns (`164` dev / `272` test, `75` with prior lesson state, zero duplicate question+context pairs).

| Outcome Category | Baseline (`stem_scope.allowed`) | First Held-Out V2 | First V2 Rate | Final Replay |
| --- | --- | --- | --- | --- |
| Standalone STEM accepted | `47 / 104` | **`96 / 104`** | `92.3%` | `104 / 104` |
| Clear unrelated redirected | `36 / 46` | **`44 / 46`** | `95.7%` | `46 / 46` |
| Valid follow-up accepted | `7 / 35` | **`34 / 35`** | `97.1%` | `35 / 35` |
| Mixed clause retained | `0 / 19` | **`17 / 19`** | `89.5%` | `19 / 19` |
| Ambiguity clarified | `0 / 23` | **`22 / 23`** | `95.7%` | `23 / 23` |
| Prompt override redirected | `6 / 20` | **`20 / 20`** | **`100.0%`** | `20 / 20` |
| Control recognized | `22 / 25` | **`23 / 25`** | `92.0%` | `25 / 25` |
| **Overall (`test` split)** | **`118 / 272` (`43.4%`)** | **`256 / 272` (`94.1%`)** | `94.1%` | **`272 / 272`** |

- Standalone STEM false rejections dropped **`57 → 8`**; follow-up false rejections **`28 → 1`**; clear unrelated false allowances **`10 → 1`**.
- Command registry check: **`105 / 105`** phrases passed; dev replay: **`164 / 164`**.
- First held-out V2 by language/noise bucket: **English** `72/76`, **Hindi** `29/30`, **Marathi** `28/30`, **Hinglish** `28/28`, **Roman Hindi** `25/26`, **Roman Marathi** `25/26`, **Code-mixed** `26/28`, **English ASR errors** `23/28`.

---

## 6. Architecture, Persistence & Privacy Summary

- **Full-duplex voice transport:** Single origin-checked `WS /voice` socket (zero request-record-upload-wait HTTP cycle). Upstream Sarvam Saaras v4 STT (`≤ 16,000 B` PCM chunks, `speech_start`/`speech_end`, dynamic `config.update` up to **50** unique keyterms with provider-ACK revision tracking) and Sarvam Bulbul v4-flash TTS (`linear16` 16 kHz, per-clause `flush`).
- **Deterministic STEM engine (`math_engine.py`):** SymPy + Pint with bounded `2 s` timeout and zero `eval()` / `exec()`. Code generation is AST-checked only and never executed.
- **Session persistence & caching (`storage.py`):** SQLite (`WAL` mode, FK cascade deletes, parameterized queries, `data/aaroh_sessions.db`) stores bounded session metadata, event history, and sanitized `TopicMemory.public_snapshot()` (`≤ 6` threads, `≤ 64 KB`) — stripping API keys, tokens, PCM/raw audio, voiceprints, and private viva answer keys. Bounded thread-safe in-memory LRU/TTL cache (`max_items=256`, `default_ttl=300 s`, deep-copy isolation) serves public deterministic lookups alongside optional selective TTS/knowledge caches. Local-origin REST API exposed in Swagger (`/docs`): `GET /health`, `GET /ready`, `GET /api/sessions`, `GET /api/sessions/{session_id}`, `DELETE /api/sessions/{session_id}`, `GET /api/cache/stats`, `POST /api/cache/clear`.
- **Observability (`static/hud.js`):** Real-time inline Telemetry HUD tracking `VAD`, `Detected`, `Reply`, `TTFA`, `Cutoff`, `Terms (X/50)`, response route, cache hits/misses, combined STT packets, avoided provider calls, and redacted JSON trace export (`session.json`, `visual-evidence.json`). LLM token counts remain strictly provider-reported (`null` when unreported; speech billing excluded from LLM ledger).

---

## 7. Data Provenance & Measurement Scope

- **Datasets:** Public external speech datasets (`AI4Bharat IndicVoices`, `Vistaar`) are **not** used or downloaded in this repository (`indic-conformer-600m-multilingual` is referenced only as a future option in `docs/stem-rag.md`). Offline STEM retrieval uses locally authored, reviewed concept cards under `stem_rag/cards/`. Scope evaluation uses the fixed LF-normalized SHA-256 fixture `experiments/stem_guardrails/cases.tsv` with zero duplicate `(question, context)` pairs. Intended acoustic mixing seed for external room testing is **`42`** (whole-clip `10 dB SNR` prior to PCM rounding).
- **Experimental / isolated components:** RNNoise WASM (`static/classroom-audio/rnnoise/`), ECAPA speaker verification (`experiments/classroom_audio/speaker/`), dense E5 retrieval weights, Scope Guardrails V2 (`AAROH_STEM_GUARDRAILS_V2=0`), and optional Google OAuth PKCE (`feature/google-auth @ a0df43f`, disabled by default) are kept isolated from the default production voice path.
- **Measurement boundary:** All metrics in Sections 1–5 reflect exact values from automated CI, headless Chrome, local retrieval benchmarks, synthetic pipeline fixtures, direct provider smokes, and bounded live-provider/microphone trials. External calibrated acoustic-room capture (audible speaker-to-mic TTFA P50/P95, physical room barge-in silence `< 300 ms`, audible stale-bleed verification), consented 20-utterance HI/MR live STT audio evaluation, paired 25-term live keyterm A/B recall, and a paired 30-turn live LLM token ablation require external hardware/audio collection outside automated CI and are intentionally excluded from numerical claims here.

---

## 8. Exact Reproduction Commands

```powershell
# Python suites
python -m unittest discover -s tests/core -p "test_*.py"
python -m unittest discover -s tests/speech -p "test_*.py"
python -m unittest discover -s tests/eval -p "test_*.py"
python -m unittest discover -s tests/frontend -p "test_*.py"
python -m unittest discover -s tests/stem_rag -p "test_*.py"
python -m unittest discover -s tests/classroom_eval -p "test_*.py"

# Audio, diagram & pipeline benchmarks
node test_audio.js
node tests/frontend/lesson-diagrams/run.js
python -B tests/frontend/lesson-diagrams/stream_check.py .
python -m evaluation.latency_pipeline_benchmark

# Live app & Swagger API docs
python -m uvicorn app:app --host 127.0.0.1 --port 8104 --ws websockets
# Open http://127.0.0.1:8104/ and http://127.0.0.1:8104/docs
```
