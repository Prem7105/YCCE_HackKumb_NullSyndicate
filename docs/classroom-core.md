# Classroom core

Context v1 is opt-in. Each WebSocket owns one Session and, when enabled, one
six-thread TopicMemory. A new socket starts an independent session. Reset and
disconnect clear the lesson state. The voice turn, browser sample clock, recognition
epoch, confirmed vocabulary and token ledger follow the existing connection lifecycle.

| Connection state | Lesson state |
| --- | --- |
| Session ID, current turn, language preference, provider and vocabulary revisions, token ledger | Last meaningful request, receipt-confirmed conversation, variables and units, formula and calculation request, displayed code version, visual cursor, notes and learning state |

```mermaid
flowchart LR
    Browser -->|final transcript or context.select| Session
    Session -->|resolve and select| TopicMemory
    Session -->|eligible question| Retriever
    Retriever -->|validated references| Snapshot[Immutable turn context]
    TopicMemory --> Snapshot
    Snapshot --> Tutor
    Tutor -->|clause and audio| Browser
    Browser -->|playback receipts| Session
```

Code becomes the displayed artifact on a matching playback start. Speech becomes
completed history on a matching playback completion. A delayed completion can add
conversation history to its original lesson. A pending viva and its private grading
state follow that lesson. Vocabulary confirmation updates recognition hints.

Clarification keeps the original query and reviewed choices with the current
lesson. A student can answer by name or ordinal, change reply language, or
ask a new question. Selecting a different topic restores that lesson's own
pending prompt and displayed code language. A deliberate spoken topic change
suspends a viva or teach-back, preserving its pending question and grade.
A delayed completion synchronizes the original lesson's two latest delivered
exchanges without selecting that lesson or replaying its visual.

## Local flags

| Setting | Default | Behavior |
| --- | --- | --- |
| `AAROH_CONTEXT_V1` | `0` | Set to `1` to enable topic threads once the memory modules are installed. |
| `AAROH_RAG_MODE` | `off` | With context enabled, `lexical` and `hybrid` use the optional Member 3 retriever. |
| `AAROH_E5_DIR` | unset | Local model directory for hybrid mode. Member 3's package controls lexical fallback when assets are absent. |

Retrieval has two worker slots and a 350 ms deadline. A timed-out worker holds its
slot until completion. The turn reuses a frozen result on a provider retry. The
adapter sends no user ID, session ID or transcript history to retrieval. Reviewed
references appear with their delivered clause. Calculations use the verified math
engine. Code from providers is checked and displayed as text.

All three classroom settings can also be read from the project-root `.env`
at startup. Process settings take precedence. Restart to pick up file changes.
The launcher still handles provider credentials.

Roll back retrieval by setting `AAROH_RAG_MODE=off` and restarting. Roll back
topic memory by setting `AAROH_CONTEXT_V1=0` and restarting.

## Topic selector

Show the selector when `ready.features.context_v1` is true. Use the owner and
turn from the latest authoritative snapshot and the revision from
`snapshot.state.context.revision`.

```json
{"event":"context.select","session":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","turn":4,"thread_id":"t1","context_revision":3}
```

Apply the returned snapshot, including the restored visible scene and notes.
`context_busy` means a capture, generation or playback is in progress.
`context_stale` means the selection revision, turn or thread is obsolete. Both
return a fresh snapshot. The server keeps the same speech turn during a selection.

## Provider recovery and timing

The server reuses a bounded HTTP connection pool across voice sessions. Each
session still owns its recognition stream, playback queue, and conversation
state. Chat fallback can run once before PCM has been queued. TTS failure,
cancellation, and a rate limit on the same provider block a second chat attempt.
Provider usage is recorded per attempt and unreported counts remain null.

Use these events for backend timing.

| Event | Measurement |
| --- | --- |
| `stt.final` | Server speech-end dispatch to accepted final transcript |
| `intent.classified` | Local classification and context resolution, each reported separately |
| `retrieval.finished` | Optional retrieval wall time, method and status |
| `llm.first_token`, `llm.first_clause` | Native and Indic chat time to first content delta and first speakable clause |
| `tts.first_pcm` | Clause submission to first accepted PCM, excluding speech connection setup |
| `pcm.transmitted` | First PCM sent by the server, relative to the speech-end event |
| `cancellation.completed` / `cancellation.timeout` | Backend task cancellation and cleanup |
| `playback.start` | Browser-reported render TTFA when the browser sample clocks are available |

The acoustic targets remain audible TTFA P50 below 900 ms and P95 below
1,500 ms, cutoff below 300 ms, and zero stale rendered audio. Evaluate those
targets with recordings and aligned clocks. The supplied pipeline fixture
uses artificial provider delays and a synthetic playback receipt.

The deterministic lesson path covers named, explicit quantities for Ohm's law,
electrical power, Newton's second law, average speed, and acceleration from
velocity change. The verified engine also supports dimension-checked supplied
relations, equally likely probability, polynomial algebra and calculus,
bounded matrices, and unit conversions. The deterministic programming path
supports Python and C++ examples for search, sorting, fixed windows, two
pointers, factorial, Fibonacci, and basic recursion.

## Live smoke

From this clone in a dedicated PowerShell window, set the flags before launching.

```powershell
Set-Location D:\Aaroh-Codex
$env:AAROH_CONTEXT_V1 = '1'
$env:AAROH_RAG_MODE = 'off'
.\run.ps1 -Port 8101
```

Use the local credential prompt and open `http://127.0.0.1:8101`. Check
`/health`, start a voice session, then check `/ready` after STT, chat and TTS
have all responded. Run the Kirchhoff English/Hindi/Marathi conversation,
ask for binary search in Python, return to Kirchhoff with 6 coulombs in
2 seconds, then return to binary search and ask for line 4 in Hindi.
Repeat with a second browser session and reset one session. After the reviewed
retriever is present, restart with `lexical` and ask “What is a node?” followed
by “Graph vertex.” For hybrid, repeat with and without the local model directory.
