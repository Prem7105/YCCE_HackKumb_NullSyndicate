# Registering the speech providers in `feature/core`

Keep `VoiceConnection` and `Session` responsible for recognition epochs, active turns, cancellation, clause IDs, playback receipts, and the session ledger. Register these factories in core's `app.py` after reviewing the speech branch.

```python
from providers.core import CoreChat, CoreRecognition, CoreSpeech

def recognition_factory(headers):
    return CoreRecognition(headers, config_timeout=CONFIG_TIMEOUT - 0.25)

def speech_factory(headers):
    return CoreSpeech(headers)

def chat_factory(http, headers, config, *, session_id=None, turn_id=None,
                 retry=False, on_attempt=None):
    if config[0] in {"sarvam", "sarvam-legacy", "gemini"}:
        return CoreChat(http, headers, config, session_id=session_id, turn_id=turn_id,
                        retry=retry, on_attempt=on_attempt)
    return StreamingChat(http, headers, config)
```

Use `SARVAM_API_KEY` for STT and Bulbul and for the default Sarvam chat route. Select Gemini with `CHAT_PROVIDER=gemini` and `GEMINI_API_KEY`. `CHAT_MODEL` and `TTS_SPEAKER` override the defaults. Core's existing fallback and optional Groq/Ollama configuration remain in its router. The adapters use the existing Python dependencies.

## Vocabulary acknowledgement

At `VoiceConnection.send_config`, call `provider.update_terms(terms, session=state.id, turn=request_turn, revision=revision)`. A reconnect restore can pass the last confirmed revision and omit the turn. Capture `request_turn` when the update is accepted, and omit it for a session-level request before speech. The call schedules the update so core's mic loop stays available.

Read `event["vocabulary"]` in `recognition_output` and pass the object through the active config future. In `await_config`, check the epoch, the pending revision, and that `status == "applied"` and `terms` matches the normalized request before `state.confirm_terms(...)`. Publish the actual confirmed terms in the existing `kind=ack` packet. Core already stamps `session` and the revision. Include the originating `turn` only when it is still current. Otherwise retain it in the internal record and keep the public acknowledgement session-scoped.

The adapter reports `status` as `applied`, `rejected`, `unsupported`, `timeout`, or `failed`. `terms` is `null` for unconfirmed updates. A confirmed clear has `terms: []`. Route failures to the existing error path, abandon the pending revision, and keep the last confirmed vocabulary. An unconfirmed acknowledgement retires the provider connection so its ambiguous config cannot be reused. Public error packets currently have a `code` and optional `turn`, so a revision-correlated public failure would require a core contract change. When retaining another recognition factory, a bare acknowledgement provides no verified list for the evaluator.

Saaras `config.updated.applied` lists configuration keys. It does not echo the terms, client revision, or browser IDs. The adapter associates a `keyterms` acknowledgement with the single normalized update in flight. This confirms the configuration, while term recall still has to be measured. An acknowledgement that omits `keyterms` is unsupported for verifying that update. A missing acknowledgement times out. [Sarvam realtime contract](https://docs.sarvam.ai/api-reference/speech-to-text/transcribe/realtime/ws)

## Request attempt records

In `VoiceConnection.stream_tutor` and `request_json`, construct one `CoreChat` for each request. Pass `session_id=state.id`, `turn_id=turn`, and `on_attempt=ledger.append` or the equivalent session-owned sink. Propagate `retry=True` from `respond` only for an actual fallback or retry request. Use the callback or read `provider.get_attempt()` once after the iterator closes. Keep the existing `get_usage()` aggregate interface. In `legacy_reply`, pass `session_id`, `retry`, and `on_attempt` to `tutor(...)` and continue to finalize the core `LegacyOutput` for receipt-confirmed history.

An attempt record contains `session_id`, `turn_id`, `attempt_id`, `provider`, `model`, `status`, `retry`, and `usage`. Statuses are `ok`, `error`, `timeout`, and `cancelled`. If a core deadline cancels an inner stream, core can classify that recorded cancellation as a timeout when it knows the reason. `usage` contains nullable `input_tokens`, `output_tokens`, `total_tokens`, `cached_tokens`, `reasoning_tokens`, and `repeated_context_tokens`. The final record retains any counts received before an error or cancellation. Missing provider totals and repeated-context measurements remain null. Use the provider total directly. Map `ProviderError.code` and `.status` in core's failure handling to preserve credential, quota, timeout, and speech diagnostics.

Native Groq and Ollama requests still use core's `StreamingChat`. Add equivalent per-attempt capture there if those routes are included. For Member 5's `evaluation.attempt_import`, export one JSON array of finalized attempts per arm. Pass the actual nonempty `session_id` and integer `turn_id` on every request. Map each workload ID to that runtime pair and set `complete=true` only after reconciling the entire turn's log. Use one capture path per attempt so `get_attempt()` does not duplicate the callback record. A complete turn with zero records is a verified bypass. The scorer requires a single provider/model per comparison, so runs with a model-changing fallback need separate treatment. [Sarvam streaming usage](https://docs.sarvam.ai/api-reference/chat/chat-completions-v2) · [Gemini usage metadata](https://aistudio.google.com/api-reference/generate-content/stream-generate-content)

## Visuals and learning

Before structured generation, map `visual_command(text, state.visual_cursor)` to the existing router `Intent`. Route parser clarifications to local speech. Use core's trusted scene builder for supported actions and keep formula and code computation there. The speech adapter sends raw finals with a provider utterance identifier. Core binds them to its current recognition epoch and turn and stamps browser output with its session and clause IDs.

Build viva state from `learning_snapshot(state)`. Pass `viva_question_payload(question)` as `viva_question` to `speak_local` so playback completion activates the question. Call `grade_viva_record(active, response, clear=...)` for those records and persist `grade.question` in the private `speech_question` field under the same core question ID. Leave the question pending for unclear responses and for the first failed attempt. Apply terminal outcomes only when `grade.question.finished` is true. Activate teach-back transfer questions after their prompt is delivered and commit corrections only after matching playback receipts. Keep private rubrics and expected answers out of snapshots.

## Test commands

Use the Python 3.11 venv. With PowerShell in `Aaroh-Indic`, run:

```powershell
.\.venv\Scripts\python.exe -m compileall -q stt.py tutor.py learning.py visual_intent.py providers tests/speech
.\.venv\Scripts\python.exe -m unittest discover -s tests/speech -v
node test_audio.js
git diff --check
```

In separate detached worktrees for core and evidence, overlay the owned speech paths only. From each worktree use `..\Aaroh-Indic\.venv\Scripts\python.exe -m unittest discover -s tests/speech -v`. Also run `-s tests/core` in the core worktree and `-s tests/eval` in the evidence worktree. The tests use mocked provider traffic.
