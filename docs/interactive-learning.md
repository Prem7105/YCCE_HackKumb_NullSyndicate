# Interactive learning integration

Baseline ef8c553. The workspace redesign (5e93e65, 08d7fa2), dashboard and typed turns (a5fb813), and metrics (e1c599d) arrived through ce099db and 5daf980 alongside latency work (899860b). Validation 1a53aaf narrowed local routing and definition reuse, added cache events and unit aliases. c27187a protects resolved sources. d7029d0 and ef8c553 cover whitespace and evidence.

Queued PCM may batch up to 3,200 bytes without waiting. Final transcripts and typed questions converge on respond after stale-turn cancellation. Scope runs before lesson resolution, optional retrieval, verified calculations and code. Local solving respects the circuit exception. Only explicit definitions without a resolved source can use knowledge reuse. Approved local speech alone can reuse the bounded versioned TTS cache. Streaming chat iterates SSE with a concurrent speech worker and bounded clause queue. The first spoken clause can leave before the optional diagram suffix. The WebSocket writer prioritizes control, checks turn identity and tracks sent samples before yielding. Playback receipts govern presentation and memory. No new network or audio work is introduced.

Diagrams follow visual mode. Set AAROH_STEM_GUARDRAILS_V2=1 in the server process only for experiments. Leave unset or set to 0 and restart to retain legacy classification with narrow diagram support. For complete rollback deploy the prior version. No data migration. The previous independent challenge scored 80/164 binary and 99/213 exact. Keep V2 disabled.

## Verify

Run the existing core, speech, eval, frontend, classroom_eval, stem_rag and stem_guardrails suites using unittest discovery. Repeat with the process flag at 0 and 1. The [diagram guide](lesson-diagrams.md) covers the simulator and browser tests. The [experimental results](../experiments/stem_guardrails/READINESS.md) explain why V2 is opt-in.

```powershell
$env:AAROH_STEM_GUARDRAILS_V2 = '0'
python -B tests/stem_guardrails/combined_check.py
python -B tests/frontend/lesson-diagrams/stream_check.py .
python -B -m evaluation.latency_pipeline_benchmark
python -B -m evaluation.knowledge_tts_benchmark
node tests/frontend/lesson-diagrams/run.js
```

The combined fixture exercises both typed questions and lesson follow-ups. Mock speech must produce a payload before the rest of the diagram response is available. It cannot measure live Gemini or physical interruption latency.
