# Real-time evaluation replay

The runner targets the integrated local Aaroh WebSocket /voice wire protocol
(Core d2a5eeefd23112562b35c4736943c34df6472b26). The unscoped starter
protocol is no longer accepted for verified evidence.
It is a headless transport diagnostic, not a browser/audio device or VAD test.
Recheck the finalized integrated contract before a paid/live run.

## Inputs
- Private manifest generated with evaluation.dataset from consented recordings.
- Private dataset root containing the exact mixed/ WAV files.
- A reviewed topic-to-keyterms JSON object supplied independently by the speech
  owner. Each suite topic must map to 1–50 distinct terms, each up to 64 printable
  characters. Freeze the glossary before scoring; do not generate it from
  suite.tsv target annotations. Example shape only: {"graph":["vertex","edge"]}.
  The actual glossary is not supplied by this tool.
- Running local FastAPI app with secure server-side credentials.
- Confirmation from participants covering provider processing.

Validate inputs without any network/provider call:

    python run_eval.py --input evaluation/private/recordings/manifest.json --root evaluation/private/recordings --glossary evaluation/private/glossary.json --seed 42 --dry-run

Run the paired diagnostic only after the integrated candidate and glossary are
locked and participants have permitted provider processing:

    python run_eval.py --input evaluation/private/recordings/manifest.json --root evaluation/private/recordings --glossary evaluation/private/glossary.json --output evaluation/private/replay-run-01 --seed 42 --confirm-consent

The runner opens a fresh local WebSocket per condition, sends language=auto,
requests vocabulary with revision=1, waits for ack, sends speech_start,
streams 20 ms mono PCM16 chunks at real-time pace, then speech_end. It collects
the matching raw final transcript and first nonzero PCM chunk arrival, records
errors/timeouts, and closes the connection. It never sends fictitious
playback.start/complete/cut receipts. The 40 trials alternate order and use
identical checked audio bytes per pair. No automatic retries, no remote URL.
A legacy ack without confirmed vocabulary is recorded as unverified rather
than used in paired recall. The runner stops each trial at first matching
transcript and PCM, so it does not benchmark complete tutor response duration.

## Results
Each trial is persisted immediately under the new private output directory.
run.json records source, both input hashes, candidate SHA if supplied and
trial results. score-input.json is a scorer-compatible template with raw
transcripts for verified vocabulary states and official timing fields null.
Do not publish raw traces or transcript data without permission.

    python bench.py score evaluation/private/replay-run-01/score-input.json --source live

Expected status is incomplete until independently measured TTFA/cutoff and
stale-rendered-frame observations have been added. PCM arrival latency is
diagnostic only; it is not actual first audible output. Replay inserts explicit
speech boundaries, so it cannot measure real VAD detection, ambient false
triggers, echo, actual interruption silence or browser rendering. Those require
the separate live/loopback procedure. No real API calls or recordings were
used in the synthetic unit tests.

Exit codes: 0 if all diagnostic trials succeeded and vocabulary was confirmed;
2 if any failed, timed out or acknowledgement was unverified. A corrupt or
missing input fails before any live connection.

Updated Core d2a5eee compatibility: ready requires a session ID, subsequent
events must match it, and vocabulary revision must equal the requested
revision, not null. An unconfirmed acknowledgement cannot prove paired recall.
A timeout reports timeout_phase (ready, vocabulary_ack, audio_pacing or
final_and_pcm) so earlier scheduling/transport failures are not confused with
a missing reply after a final transcript. See candidate_handoff.md for the
regression investigation and exact candidate procedure.
