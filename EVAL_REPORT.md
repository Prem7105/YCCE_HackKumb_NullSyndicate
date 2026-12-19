# Aaroh — Evaluation Report

## ED-02 | Sub-second Vernacular Voice STEM Engine

**Team:** Null Syndicate  
**Institution:** Sardar Patel Institute of Technology, Mumbai  
**Event:** YCCE HackKumbh 2026  
**Evaluation date:** 19 December 2026  
**Evaluated application commit:** `f69ea1a7fde50563a81961e1e39b2e47cd1b83ce`  
**Repository:** https://github.com/Prem7105/YCCE_HackKumb_NullSyndicate

---

## 1. Executive Summary

Aaroh is a full-duplex multilingual voice-based STEM tutoring
engine supporting English, Hindi, Marathi and code-mixed
conversations.

The system combines streaming speech recognition, local voice
activity detection, deterministic mathematical computation,
context-aware STEM retrieval, streaming language model responses
and real-time speech synthesis.

This evaluation focuses on three primary ED-02 objectives:

1. Time to First Audio (TTFA), including P50 and P95.
2. Barge-in detection and playback cancellation latency.
3. Code-mixed English technical-term recognition and recall.

Additional evaluation covers response caching, contextual
accuracy, network recovery and classroom reliability.

### Key Results

| Metric | Observed result | Evidence type |
|---|---:|---|
| Live voice pipeline — first client PCM | 1,074.18 ms | Single live-provider trial |
| Live voice pipeline — first server PCM | 1,073.35 ms | Single live-provider trial |
| Cached response — first client PCM | 12.88 ms | Live typed request |
| Uncached response — first client PCM | 551.60 ms | Live typed request |
| Verified mathematical response P50 | 468.88 ms | 3 live typed requests |
| Neural speech detection P50 | 64 ms | Earlier hardware evaluation |
| Neural speech detection P95 | 72 ms | Earlier hardware evaluation |
| Software playback cancellation | 0 ms | Same-block worklet cancellation |
| Estimated output cutoff | 42 ms | Browser latency estimate |
| Successful genuine interruptions | 14/14 | Earlier physical trials |
| Challenging STEM retrieval | 21/24 (87.5%) | Text retrieval benchmark |
| Authored STEM retrieval | 150/150 | Regression benchmark |
| Automated Python tests | 597 passed, 1 skipped | Regression suites |
| Reconnection stress test | 30/30 | Simulated network interruptions |

The formal 20-utterance audible TTFA benchmark, calibrated
acoustic cutoff and paired code-mixed term recall remain pending.

All results below identify their measurement boundaries.

---

## 2. Evaluation Environment

| Component | Configuration |
|---|---|
| Operating system | Windows |
| Browser | Google Chrome 159 |
| Backend | Python 3.11, FastAPI, Uvicorn |
| Communication | Full-duplex WebSocket `/voice` |
| Speech recognition | Sarvam Saaras v4 |
| Speech synthesis | Sarvam Bulbul v4 Flash |
| Language model | Gemini / configured chat provider |
| Voice activity detection | Silero VAD |
| Inference runtime | ONNX Runtime WebAssembly |
| Audio processing | Web Audio API and AudioWorklet |
| Processing sample rate | 16,000 Hz |
| Microphone device rate | 48,000 Hz in tested hardware |
| Audio format | Mono PCM16 |
| Mathematical verification | SymPy and Pint |
| STEM retrieval | Local multilingual lexical RAG |
| Persistent storage | SQLite WAL |
| Temporary caching | Bounded in-memory TTL/LRU cache |

### Evaluation Categories

- **Live:** Real provider requests using configured APIs.
- **Physical:** Actual microphone or speaker interaction.
- **Synthetic:** Controlled fixtures with simulated providers.
- **Estimated:** Browser-reported output latency calculations.
- **Pending:** Measurements requiring additional physical
  recordings or independent calibration.

---

# 3. Time to First Audio — TTFA

## 3.1 Objective

Minimize the time between the student finishing a question and
the tutor beginning its spoken response.

| Performance metric | Target |
|---|---:|
| TTFA P50 | < 900 ms |
| TTFA P95 | < 1,500 ms |

P50 represents the median response time.

P95 represents the response-time threshold within which 95%
of measured responses are completed up to first audio.

## 3.2 Measurement Methodology

Aaroh records separate timestamps for:

- Student speech start
- Student speech end
- Final speech recognition result
- Context resolution
- STEM retrieval
- Language model first token
- First speakable clause
- TTS request submission
- First generated PCM
- First client PCM reception
- First browser-rendered audio frame
- Playback completion or cancellation

### Server TTFA

Server TTFA = First server PCM time − Speech end time

### Client Delivery TTFA

Client delivery TTFA = First received PCM time − Speech end time

### Render TTFA

Render TTFA = First rendered audio frame time − Speech end time

### Acoustic TTFA

Acoustic TTFA = First audible tutor output − Physical speech end

Each measurement uses a consistent clock domain.

Server delivery, browser rendering and physical audible output
are reported separately.

## 3.3 Live End-to-End Provider Evaluation

A prerecorded speech utterance was streamed through the
application's production WebSocket pipeline using live providers.

**Recognized question**

> Explain Kirchhoff Current Law in Hindi.

| Measurement | Result |
|---|---:|
| Speech-to-text provider | Sarvam |
| Language model | Gemini |
| Speech synthesis provider | Sarvam |
| Speech end to first server PCM | 1,073.35 ms |
| Speech end to first client PCM | 1,074.18 ms |
| Generated spoken clauses | 4 |
| PCM input chunks | 75 |
| STT transport writes | 75 |
| Provider readiness | HTTP 200 |
| Sample count | 1 |

The application successfully completed recognition, response
generation and speech synthesis through the live provider path.

This observation establishes first-audio delivery feasibility.
A larger sample is required to establish formal percentiles.

## 3.4 TTFA P50 and P95 — Controlled Pipeline Benchmark

The application pipeline was evaluated using identical questions
with baseline and optimized configurations.

The controlled benchmark used mocked chat and speech providers
with 40 ms and 28 ms delays respectively.

Six trials were performed per question per configuration.

| Question | Baseline P50 | Baseline P95 | Optimized P50 | Optimized P95 |
|---|---:|---:|---:|---:|
| Define eigenvalue | 79.203 ms | 100.470 ms | 0.908 ms | 34.288 ms |
| Convert −5 km to m | 89.075 ms | 95.305 ms | 1.518 ms | 35.676 ms |
| Explain semiconductor conductivity | 67.138 ms | 76.902 ms | 81.654 ms | 93.482 ms |

### Observations

- Eligible knowledge questions bypass repeated model generation.
- Deterministic unit conversion avoids unnecessary LLM calls.
- Cached speech reduces repeated TTS requests.
- General conceptual explanations continue through the normal
  model pipeline.
- The semiconductor question showed additional processing
  overhead with optimizations enabled.

These are synthetic application-level first-PCM benchmarks.
They exclude speech recognition, actual provider network
latency, browser rendering and physical speaker output.

## 3.5 Live TTS Cache Performance

Two consecutive requests were issued through the application.

**Question:** Define eigenvalue.

| Measurement | Cache miss | Cache hit |
|---|---:|---:|
| First client PCM | 551.60 ms | 12.88 ms |
| LLM calls | 0 | 0 |
| TTS generation required | Yes | No |

**Observed delivery latency reduction: 97.67%**

Calculation:

(551.60 − 12.88) / 551.60 × 100 = 97.67%

The result demonstrates the benefit of selective speech caching
for eligible repeated explanations.

Sample size: One paired live-provider observation.

## 3.6 Verified Mathematical Response Latency

The following typed requests were evaluated through the live
application WebSocket.

| Request | Verified answer | First client PCM | LLM calls |
|---|---:|---:|---:|
| Calculate current for 12 V and 6 Ω | 2 A | 468.88 ms | 0 |
| Change resistance to 3 Ω | 4 A | 458.66 ms | 0 |
| Change voltage to 15 V | 5 A | 482.13 ms | 0 |

| Statistic | Result |
|---|---:|
| Minimum | 458.66 ms |
| Median | 468.88 ms |
| Maximum | 482.13 ms |
| Correct calculations | 3/3 |
| Total LLM calls | 0 |

Aaroh preserves previously established quantities and updates
only the requested variable.

These requests demonstrate deterministic reasoning and
context retention. Typed inputs exclude speech recognition time.

## 3.7 Latency Optimization Techniques

| Optimization | Technical justification |
|---|---|
| Persistent WebSockets | Avoid repeated connection establishment |
| Streaming STT | Process speech during the utterance |
| Streaming LLM | Begin processing before full response completion |
| Clause-level TTS | Start speech synthesis from the first usable clause |
| Local STEM routing | Avoid unnecessary generative requests |
| Knowledge cache | Reuse reviewed explanations |
| Selective TTS cache | Reuse eligible generated speech |
| PCM batching | Combine already queued audio without intentional waiting |
| Bounded context | Reduce repeated conversation processing |
| Local lexical retrieval | Avoid external retrieval round trips |

## 3.8 Official TTFA Evaluation Status

| Metric | Target | Official measured value |
|---|---:|---|
| Audible TTFA P50 | < 900 ms | Pending calibrated evaluation |
| Audible TTFA P95 | < 1,500 ms | Pending calibrated evaluation |
| Planned live evaluation size | 20 utterances | Pending completion |

The live-provider observations and controlled benchmarks above
are supporting engineering evidence.

---

# 4. Barge-in Cutoff Latency

## 4.1 Objective

Allow students to interrupt the tutor naturally while it is
speaking, immediately cancel outdated playback and continue
the conversation without losing relevant context.

**Target: Physical interruption cutoff below 300 ms.**

## 4.2 Interruption Architecture

The interruption path operates locally in the browser.

1. The microphone continuously supplies audio frames.
2. Silero VAD evaluates incoming speech.
3. EchoGuard compares microphone and playback information.
4. A valid student speech onset is accepted.
5. The playback gain is immediately gated.
6. Pending audio packets are flushed.
7. The active tutor generation is cancelled.
8. Late audio packets from cancelled turns are rejected.
9. The next student question becomes active.

Local interruption does not depend on a cloud-provider
round trip.

## 4.3 Measurement Definitions

### Speech detection delay

Accepted speech onset − Candidate speech onset

### Software cutoff

First silent rendered frame − Accepted speech onset

### Estimated output cutoff

Software cutoff + Browser base latency + Output latency

### Physical acoustic cutoff

Last audible tutor sample − Actual student speech onset

Physical cutoff includes detection, software cancellation,
hardware buffering and acoustic playback behavior.

## 4.4 Interruption Results

Earlier hardware and controlled worklet evaluations produced
the following observations.

| Metric | Result |
|---|---:|
| Total physical trials attempted | 44 |
| Usable physical trials | 39 |
| Genuine multilingual interruption attempts | 14 |
| Successful genuine interruptions | 14/14 |
| Observed genuine interruption success | 100% |
| Median neural detection delay | 64 ms |
| P95 neural detection delay | 72 ms |
| Software cancellation delay | 0 ms |
| Median estimated output cutoff | 42 ms |
| Observed stale rendered samples in genuine trials | 0 |
| Observed Silero fallbacks in this trial group | 0 |

The hardware figures are historical team measurements from
the classroom-audio evaluation, including the validation
checkpoint `da9b82e`.

They have not been independently repeated on the final
application commit.

The 0 ms software result indicates cancellation within the
same audio-processing block after accepted speech onset.

The 42 ms value is a browser output-buffer estimate.
It excludes initial speech detection and does not establish
physical acoustic cutoff.

## 4.5 Multilingual Interruption Commands

The interruption mechanism supports speech onset independently
of the final recognized language.

| Language | Example |
|---|---|
| English | Stop |
| Hindi | रुको |
| Marathi | थांबा |
| Hinglish | Ruko, dobara samjhao |
| Marathi-English | थांबा, पुन्हा explain करा |

## 4.6 Silero VAD Performance

| Parameter | Result |
|---|---:|
| Processing sample rate | 16 kHz |
| Neural analysis window | 32 ms |
| Speech onset threshold | 0.60 |
| Speech release threshold | 0.35 |
| Consecutive onset windows | 2 |
| End silence duration | 240 ms |
| Cold model initialization | 1,148 ms |
| Median worker round trip | 1.6 ms |
| Median inference | 1.3 ms |
| Worker measurement count | 74 |

Silero executes locally using ONNX Runtime WebAssembly in a
dedicated browser worker.

## 4.7 Echo and Classroom Noise Evaluation

| Measurement | Result |
|---|---:|
| Genuine interruption detection | 14/14 |
| Tutor-only hands-free playback trials | 14 |
| False interruptions | 7/14 |
| Observed false interruption rate | 50% |
| Randomized classroom audio sequences | 1,024 |
| Simulated interruption sequences | 1,000 |

Hands-free playback demonstrated sensitivity to speaker echo
and surrounding sound during earlier physical testing.

Implemented mitigations include:

- Browser acoustic echo cancellation
- Browser noise suppression
- Local EchoGuard processing
- Neural voice activity detection
- Manual hold-to-talk mode
- Headset-compatible operation
- Stale audio rejection

Hold-to-talk with a headset is the recommended classroom
demonstration configuration.

RNNoise, speaker verification and personalized VAD remain
experimental features.

## 4.8 Provider Failure and Playback Recovery

The playback cancellation mechanism was also evaluated against
provider failures.

| Check | Result |
|---|---|
| Playback queue cancellation | Passed |
| Duplicate cut prevention | Passed |
| Stale session rejection | Passed |
| Late audio packet rejection | Passed |
| Microphone continuity | Passed |
| Next-turn recovery | Passed |
| Automatic reconnect scenarios | 15/15 |
| Reconnect stress cycles | 30/30 |

A controlled Chrome WebSocket outage during active hold-to-talk
restored a fresh live session in 1,447.5 ms while preserving the
selected hold mode and keeping the input gate closed.

## 4.9 Official Barge-in Evaluation Status

| Metric | Target | Status |
|---|---:|---|
| Genuine speech detection | Reliable | 14/14 observed |
| Software cancellation | Immediate | Same-block cancellation |
| Stale rendered samples | 0 | Zero observed in reported trials |
| Physical acoustic cutoff | < 300 ms | Pending calibrated capture |
| Hands-free false interruption | Minimize | Further improvement required |

---

# 5. Code-Mixed Technical-Term Recall

## 5.1 Objective

Preserve English STEM terminology when students communicate
in Hindi, Marathi or mixed-language speech.

Examples include:

- Kirchhoff's Current Law समझाओ।
- Binary search की time complexity क्या है?
- Resistance तीन ohm असेल तर current किती?
- Sampling frequency और aliasing समझाओ।
- Matrix multiplication कसे करायचे?

Technical-term preservation is important because an incorrect
recognized term can change the entire mathematical or
scientific meaning of a question.

## 5.2 Recognition Architecture

Aaroh combines:

- Sarvam multilingual streaming speech recognition
- Code-mixed recognition mode
- Topic-specific technical vocabulary
- Dynamic vocabulary updates
- Provider acknowledgement validation
- Multilingual context routing
- Domain-aware STEM retrieval
- Mathematical unit normalization

The application supports dynamic injection of up to 50 unique
technical keyterms per supported vocabulary configuration.

Vocabulary updates are treated as confirmed only after the
matching provider acknowledgement is received.

## 5.3 Evaluation Dataset

The planned paired speech benchmark contains:

| Dataset property | Specification |
|---|---:|
| Total utterances | 20 |
| Hindi code-mixed utterances | 10 |
| Marathi code-mixed utterances | 10 |
| Annotated English technical targets | 25 |
| STEM topics | 8 |
| Vocabulary configurations | OFF and ON |
| Audio format | 16 kHz mono PCM16 |
| Controlled noise condition | 10 dB SNR |
| Intended noise-mixing seed | 42 |

The same recordings must be replayed under both vocabulary
configurations to isolate the effect of keyterm injection.

## 5.4 Recall Calculation

Technical-term recall is calculated using the raw final speech
recognition transcript before downstream correction.

Term Recall (%) = Correctly recognized annotated target
occurrences / Total annotated target occurrences × 100

For the proposed evaluation:

Recall OFF = Correct targets without vocabulary injection / 25 × 100

Recall ON = Correct targets with vocabulary injection / 25 × 100

Absolute improvement = Recall ON − Recall OFF

Improvement is reported in percentage points.

A technical term recovered later by RAG or the language model
does not count as a successful raw STT recognition.

Missing provider acknowledgements and incomplete trials must
be reported separately.

## 5.5 Paired Recognition Results

| Configuration | Targets | Correct | Recall |
|---|---:|---:|---:|
| Vocabulary OFF | 25 | Pending | Pending |
| Vocabulary ON | 25 | Pending | Pending |
| Absolute improvement | — | — | Pending |

The paired recording corpus and live recognition replay have
not yet been completed.

A numerical ASR recall improvement is therefore not claimed.

## 5.6 Supporting Multilingual Routing Evaluation

The following text-based regression tests evaluate whether
recognized questions are routed correctly.

| Language category | Passed | Total |
|---|---:|---:|
| English | 35 | 35 |
| Hindi | 30 | 30 |
| Marathi | 26 | 26 |
| Hinglish | 10 | 10 |
| Marathi-English | 7 | 7 |
| Mixed script | 4 | 4 |
| **Total** | **112** | **112** |

These tests cover:

- Multilingual topic switching
- Language-only changes
- Mixed-script technical requests
- Devanagari numerical corrections
- Programming-language disambiguation
- Contextual references
- Acknowledgements
- Returning to previous lessons

These are authored text-routing regressions rather than
speech recognition measurements.

## 5.7 STEM Retrieval and Disambiguation

Aaroh uses reviewed multilingual STEM knowledge cards and
domain-aware lexical retrieval.

| Evaluation | Result |
|---|---:|
| Authored retrieval questions | 150/150 |
| Additional benchmark | 74/74 |
| Challenging retrieval probes | 21/24 |
| Challenging probe success rate | 87.5% |
| Incorrect confident answers on challenging probes | 0 |
| Safe abstentions | 3 |
| Warm retrieval P50 | 0.795 ms |
| Warm retrieval P95 | 1.759 ms |

The retrieval system distinguishes terms with multiple
technical meanings.

| Term | Context A | Context B |
|---|---|---|
| Node | Electrical junction | Graph vertex |
| Power | Electrical power | Mathematical exponent |
| Bias | Transistor bias | Machine learning bias |
| Gradient | Calculus | Optimization |
| Resistance | Electrical resistance | Mechanical resistance |
| Root | Equation root | Tree root |
| Sample | Probability | Digital signal processing |

Unsupported meanings are handled through clarification or
abstention where appropriate.

The 24 challenging probes were previously used during
development and should be treated as regression evidence,
rather than an independent final holdout.

---

# 6. Verified STEM Reasoning

Aaroh uses deterministic computation wherever a supported
mathematical relation can be identified.

The shared mathematical engine uses SymPy and Pint for
symbolic calculation and dimensional validation.

## Example — Context-Aware Ohm's Law

### Initial question

> Calculate current for 12 volts and 6 ohms.

I = V / R

I = 12 / 6 = 2 A

### Follow-up

> Change resistance to 3 ohms.

I = 12 / 3 = 4 A

### Code-mixed correction

> Voltage 15 kar do.

I = 15 / 3 = 5 A

| Evaluation property | Result |
|---|---|
| Correct calculations | 3/3 |
| Context preservation | Passed |
| Unit preservation | Passed |
| LLM calls | 0 |
| Average client PCM delivery | 469.89 ms |

Additional automated coverage includes:

- Kirchhoff's laws
- Electrical power
- Newton's second law
- Speed and acceleration
- Unit conversion
- Algebra
- Differentiation and integration
- Matrix operations
- Probability
- Binary search
- Python and C++ programming explanations

Only successfully validated calculations are eligible for
verified mathematical results.

---

# 7. Context Memory and Learning Continuity

Aaroh maintains bounded session-scoped topic memory.

| Parameter | Configuration |
|---|---:|
| Maximum active topic threads | 6 |
| Context memory limit | 64 KiB |
| Recent exchanges per thread | 2 |
| Maximum stored code lines | 24 |
| Maximum stored variables | 16 |

Automated integration tests cover:

- Switching between electrical circuits and programming
- Returning to previous mathematical quantities
- Restoring displayed code and line references
- Preserving language preferences
- Distinguishing spoken and programming languages
- Suspending and resuming viva questions
- Delayed playback receipt handling
- Concurrent session isolation

Playback receipts prevent incomplete explanations from
incorrectly advancing learning state.

---

# 8. Token Efficiency and Resource Utilization

Aaroh reduces unnecessary model usage through:

- Deterministic mathematical computation
- Local command handling
- Reviewed knowledge retrieval
- Selective TTS caching
- Context compression
- Bounded conversation history
- Reuse of previously verified state

## Controlled Provider Call Comparison

Six trials per question were executed using mocked providers.

| Question | Baseline LLM | Optimized LLM | Baseline TTS | Optimized TTS |
|---|---:|---:|---:|---:|
| Define eigenvalue | 6 | 0 | 6 | 1 |
| Convert −5 km to m | 6 | 0 | 6 | 1 |
| Explain semiconductor conductivity | 6 | 6 | 6 | 6 |
| **Total** | **18** | **6** | **18** | **8** |

| Metric | Observed reduction |
|---|---:|
| LLM requests | 66.67% |
| TTS generation requests | 55.56% |

These reductions apply to this controlled three-question
workload only.

Provider request reduction is distinct from actual token
savings.

The application records:

- Input tokens
- Output tokens
- Total tokens
- Cached and reasoning tokens where reported
- Model attempts
- Retries and cancellations
- Local bypass events
- Per-question utilization
- Session totals

A separate matched 30-turn provider benchmark is required
before claiming production token savings.

---

# 9. Automated Regression Results

The following results were recorded for the integrated
dashboard and latency-routing implementation.

| Test suite | Passed | Skipped |
|---|---:|---:|
| Core Python | 274 | 0 |
| Speech | 70 | 0 |
| Evaluation | 85 | 0 |
| Frontend Python | 2 | 0 |
| STEM retrieval | 56 | 1 |
| Classroom evaluation | 110 | 0 |
| **Total** | **597** | **1** |

The skipped test requires optional local E5 model assets.

Additional validation:

| Test | Result |
|---|---:|
| Classroom interface checks | 57/57 |
| JavaScript syntax validation | 57 files |
| Adaptive diagram Node tests | 7/7 |
| Diagram streaming tests | 2/2 |
| Diagram layout checks | 96 |
| Reconnect regression scenarios | 15/15 |
| Reconnect stress cycles | 30/30 |
| Randomized classroom audio sequences | 1,024 |
| Simulated interruption sequences | 1,000 |

### Configuration Disclosure

The 274-test core result was recorded with classroom switches
disabled and the five latency optimization switches enabled.

With context memory, lexical retrieval, Indic adapters and
latency optimizations enabled together, the dedicated
integration groups passed.

The complete core suite also recorded four errors and two
failures in legacy fixtures under that configuration.
Those fixture assumptions require further reconciliation.

---

# 10. Real-Time Observability

The Aaroh dashboard exposes application telemetry for:

- Render TTFA
- Speech recognition finalization
- First LLM token
- First speakable clause
- TTS first PCM
- Voice activity detection
- Interruption cutoff estimate
- Vocabulary acknowledgement
- Response routing
- Knowledge and TTS cache activity
- Combined speech packets
- Provider calls avoided
- Token utilization

Redacted session and visual evidence exports support
independent inspection of timing events.

Unavailable measurements remain explicitly unavailable.

---

# 11. Reproduction Instructions

## 11.1 Clone the repository

~~~powershell
git clone https://github.com/Prem7105/YCCE_HackKumb_NullSyndicate.git
Set-Location YCCE_HackKumb_NullSyndicate

git checkout f69ea1a7fde50563a81961e1e39b2e47cd1b83ce
~~~

## 11.2 Configure the application

Follow the installation instructions in README.md.

Create an ignored local .env file using env.example.

Configure the required provider credentials privately.

## 11.3 Enable evaluation features

~~~powershell
$env:AAROH_CONTEXT_V1 = '1'
$env:AAROH_RAG_MODE = 'lexical'
$env:AAROH_INDIC_ADAPTERS = '1'
$env:TOKEN_EVAL_MODE = 'optimized'

$env:AAROH_LATENCY_TRACE = '1'
$env:AAROH_STT_PCM_BATCH = '1'
$env:AAROH_LOCAL_STEM_ROUTING = '1'
$env:AAROH_KNOWLEDGE_CACHE = '1'
$env:AAROH_TTS_AUDIO_CACHE = '1'

.\run.ps1 -NoPrompt -Port 8104
~~~

Open http://127.0.0.1:8104 in Chrome.

## 11.4 Run automated evaluation

~~~powershell
python -m unittest discover -s tests/core
python -m unittest discover -s tests/speech
python -m unittest discover -s tests/eval
python -m unittest discover -s tests/frontend
python -m unittest discover -s tests/stem_rag
python -m unittest discover -s tests/classroom_eval

node test_audio.js

python -m evaluation.latency_pipeline_benchmark
~~~

## 11.5 Official measurement procedure

1. Prepare the fixed 20-utterance evaluation corpus.
2. Use the same recordings for all paired configurations.
3. Record raw STT transcripts with vocabulary OFF and ON.
4. Validate matching provider acknowledgements.
5. Measure all 25 annotated technical-term occurrences.
6. Record speech-end and first-audio timestamps.
7. Collect calibrated microphone and speaker recordings.
8. Measure actual interruption-to-silence latency.
9. Calculate P50, P95, maximum and valid sample counts.
10. Report failed and excluded trials separately.

---

# 12. Evidence and Repository References

| Evidence | Location |
|---|---|
| Consolidated test results | [FINAL_TEST_RESULTS.md](docs/FINAL_TEST_RESULTS.md) |
| Audio architecture and hardware evidence | [classroom-audio.md](docs/classroom-audio.md) |
| Classroom evaluation | [classroom-evidence.md](docs/classroom-evidence.md) |
| Retrieval methodology | [stem-rag.md](docs/stem-rag.md) |
| Dataset preparation | [recording.md](evaluation/recording.md) |
| Evaluation replay | [replay.md](evaluation/replay.md) |
| Token evaluation | [token_protocol.md](evaluation/token_protocol.md) |
| Live testing | [live_checks.md](evaluation/live_checks.md) |
| Mathematical verification | [math_engine.py](math_engine.py) |
| Session persistence | [storage.py](storage.py) |
| Latency benchmark | [latency_pipeline_benchmark.py](evaluation/latency_pipeline_benchmark.py) |
| Browser audio processing | [audio.js](static/audio.js) |
| Telemetry dashboard | [hud.js](static/hud.js) |

---

# 13. Final ED-02 Evaluation Summary

| Evaluation criterion | Target | Current evidence |
|---|---|---|
| TTFA P50 | < 900 ms | Formal audible measurement pending |
| TTFA P95 | < 1,500 ms | Formal audible measurement pending |
| Live voice first client PCM | Minimize | 1,074.18 ms, n=1 |
| Cached client PCM | Minimize | 12.88 ms, n=1 |
| Barge-in acoustic cutoff | < 300 ms | Calibrated measurement pending |
| Neural detection P50 | Minimize | 64 ms |
| Neural detection P95 | Minimize | 72 ms |
| Estimated output cutoff | Minimize | 42 ms |
| Genuine interruption detection | Reliable | 14/14 observed |
| Stale rendered audio | Zero | Zero observed in reported trials |
| Code-mixed technical-term recall | Improve with vocabulary | Paired 25-term benchmark pending |
| Multilingual routing | Accurate context routing | 112/112 authored regressions |
| STEM retrieval | Correct domain selection | 21/24 challenging probes |
| Token utilization | Minimize unnecessary calls | 66.67% fewer LLM calls in controlled workload |
| Network recovery | Automatic recovery | 30/30 simulated stress cycles |
| Hands-free classroom reliability | Minimize false interruptions | Further improvement required |

---

# 14. Team Contributions

| Member | Responsibility |
|---|---|
| Prem Yadav | Core engine, integration, context memory and backend |
| Yasharth Poddar | Real-time audio, VAD and interruption handling |
| Shravani Harel | Multilingual STEM retrieval and disambiguation |
| Chinmay Tawade | Frontend, classroom interface and visual experience |
| Mayank Asutkar | Evaluation, benchmarking and latency optimization |

---

# 15. Conclusion

Aaroh demonstrates a functional multilingual, full-duplex
STEM tutoring architecture combining low-latency voice
interaction, deterministic mathematical verification,
context-aware learning and multilingual technical retrieval.

The evaluation establishes:

- Live speech recognition and spoken response generation.
- Local interruption detection and playback cancellation.
- Successful multilingual barge-in handling.
- Context-preserving mathematical corrections.
- Reduced provider calls for supported deterministic requests.
- Significant repeated-response latency reduction through caching.
- Automated network recovery and session isolation.

The remaining formal evaluation work focuses on calibrated
audible TTFA percentiles, physical interruption cutoff,
paired code-mixed technical-term recall and classroom
noise robustness.

All reported results retain their original measurement scope
to support transparent and reproducible evaluation.

---

**Aaroh — Learn STEM by speaking naturally.**

**Team Null Syndicate | YCCE HackKumbh 2026 | ED-02**
