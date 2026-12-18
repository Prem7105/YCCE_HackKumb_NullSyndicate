Aaroh — Less typing, more talking. Built for HackKumbh.

# Aaroh | ED-02 voice tutor

Aaroh is a browser voice tutor for STEM questions in English, Hindi and Marathi.
It streams speech recognition, chat and speech synthesis. The browser can
interrupt playback when the learner starts speaking and displays visuals with
the corresponding spoken clause. Saved lesson notes use confirmed playback.
See [the evaluation report](EVAL_REPORT.md) for measured and pending results.

## Run locally

Use Python 3.11, desktop Chrome or Edge, internet access and a Sarvam API
key with Saaras realtime STT and Bulbul TTS access. The default chat route
uses Sarvam Chat. Provider calls may cost money.

In PowerShell, open the repo folder and create a local configuration file:

```powershell
Set-Location D:\Aaroh
if (-not (Test-Path .env)) { Copy-Item env.example .env }
notepad .env
```

Replace `your-sarvam-key` with your key in the `SARVAM_API_KEY` line, save
as UTF-8, then run `.\run.ps1`. The launcher creates `.venv` if needed and
installs missing dependencies. Git ignores `.env`. Enclose values with spaces
or `#` in quotes. The launcher reads the names listed in `env.example` and
prefers values already set in PowerShell. It still prompts privately for
missing keys unless you use `.\run.ps1 -NoPrompt`.

On Windows, you can also run the app directly from PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$secret = Read-Host "Sarvam API key" -AsSecureString
$env:SARVAM_API_KEY = (New-Object System.Net.NetworkCredential("", $secret)).Password
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000 --ws websockets --ws-max-size 32768
```

On Linux or macOS:

```bash
python3.11 -m venv .venv && . .venv/bin/activate
python -m pip install -r requirements.txt
export SARVAM_API_KEY=...                          # never commit or paste it in the browser
python -m uvicorn app:app --host 127.0.0.1 --port 8000 --ws websockets --ws-max-size 32768
```

Open http://127.0.0.1:8000 (localhost counts as a secure context, so the
microphone works without HTTPS). Leave the benchmark WAV field empty for
a live session. Click Start, grant microphone permission and wait for
Connected. Use a wired headset. In Settings, apply comma-separated keyterms
and check for Applied. Reply Auto follows the conversation, and the Hindi
and Marathi selections set the reply language. Use End session to finish.
Get consent before sending anyone's voice to a provider, and keep recordings
and exports containing transcripts private.

See [env.example](env.example) for every variable name. Only `SARVAM_API_KEY`
is required. `CHAT_PROVIDER` selects sarvam (default), sarvam-legacy, gemini,
groq or ollama; `CHAT_FALLBACK_PROVIDER` adds a fallback. A fallback that
changes the model must be scored separately in token evaluations.
`AAROH_INDIC_ADAPTERS=1` switches to the Indic adapters in `providers/`,
which also record per-attempt token usage.

### Voice activity detection

The browser runs Silero VAD v5.1.2 on ONNX Runtime Web 1.20.1 in
`static/vad-worker.js`. The model and WASM runtime are vendored in
`static/models/` with SHA-256 hashes in `manifest.json`; the server must serve
`.wasm` as `application/wasm`. If the worker cannot load, the client reports
`vad.fallback`/`vad.error` and falls back to the adaptive energy gate.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/core
.\.venv\Scripts\python.exe -m unittest discover -s tests/speech
.\.venv\Scripts\python.exe -m unittest discover -s tests/eval
.\.venv\Scripts\python.exe -m unittest discover -s tests/frontend
.\.venv\Scripts\python.exe -m evaluation.check_core_export
node test_audio.js
node tests/audio/vad.js            # also cancellation, clauses, frames, neural, resilience, stress
node tests/audio/neural-smoke.js "C:\Program Files\Google\Chrome\Application\chrome.exe"
node tests/frontend/design_smoke.js --chrome "C:\Program Files\Google\Chrome\Application\chrome.exe"
```

These offline checks cover contracts, mocked provider behavior, rendering and
synthetic audio. Live speech accuracy, acoustic cutoff, audible latency and
provider acknowledgements require separate measurements.

## Deploy

The app is a single FastAPI process serving `static/` and the `/voice`
WebSocket on the same origin, so no CORS setup is needed.

- **HTTPS is required** on any non-localhost host; browsers block the
  microphone otherwise. Terminate TLS at the platform proxy and make sure it
  forwards WebSocket upgrades (`wss://<host>/voice`).
- Set `AAROH_ALLOWED_ORIGINS=https://<your-host>` (exact origin, comma-separated
  for several). Without it, `/voice` only accepts localhost pages.
- Store `SARVAM_API_KEY` (and any chat key) in the platform's secret store.
  Keys stay on the server; the browser never receives them.
- Run one worker per instance (session state is in process). Keep the
  WebSocket flags shown above or use the Dockerfile's command.
- `ollama` only accepts a loopback URL, so it needs a sidecar on the same host.

Container:

```bash
docker build -t aaroh .
docker run --rm -p 8000:8000 -e SARVAM_API_KEY -e AAROH_ALLOWED_ORIGINS aaroh
```

Health checks: `GET /health` is liveness (always 200 when the process is up).
`GET /ready` returns 503 until credentials are configured **and** STT, TTS
and chat have each been seen live within five minutes, so use `/health` for
platform probes and `/ready` as a post-deploy smoke check.

Smoke test after deploy: open the HTTPS URL, Start, grant the microphone,
wait for Connected, add a term and wait for Applied (or a clear
"cannot confirm" notice), ask one question, interrupt the reply, then check
`/ready`. Roll back by redeploying the previous image or commit; sessions are
in memory, so a restart ends active sessions.

## Member 05 offline evaluation checks

The evaluation tools do not call an LLM or collect microphone evidence. From the
project root, with NumPy installed per requirements.txt:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/eval -v
node test_audio.js
.\.venv\Scripts\python.exe bench.py template
```

See [evaluation/protocol.md](evaluation/protocol.md) and
[evaluation/visuals.md](evaluation/visuals.md) for paired testing and timing
calibration. Create private copies of the manifest and result template. Record
all 20 consented clips and classroom noise, then run:

```powershell
.\.venv\Scripts\python.exe bench.py mix
.\.venv\Scripts\python.exe bench.py score results.json --interruptions evaluation/private/interruptions.json --source live
```

Use the real benchmark streaming interface for each off/on trial, set status
to ok only after successful measured completion, and record timeout/error
otherwise. Preserve raw final transcripts. When a separate interruption log
is used, keep legacy row cut_ms null. Do not copy illustrative values into any
measurement. Scorer exit 0 = numerical checks complete, 1 = failed timing/stale
gate, 2 = incomplete; this does not substitute for live stage proof.
For browser replay, select a 16 kHz mono WAV in Settings before starting,
then set terms and choose Run clip. Replay uses the real worklet path and
disables microphone input. Use a fresh session for each paired run.
For the calibrated normalized visual trace, use
`python -m evaluation.visual_sync evaluation/private/visual_trace.json`.
The independent synthetic tests do not establish live voice or visual performance.

### Dataset, replay, usage and release-readiness tools

- [Recording preparation](evaluation/recording.md): use private consented audio,
  validate formats and checksums, and generate deterministic noisy clips.
- [Replay harness](evaluation/replay.md): `python run_eval.py --help`. Use
  `--dry-run` before provider calls; PCM arrival is not audible TTFA.
- [Token experiment](evaluation/token_protocol.md): use the frozen 30-turn
  workload and compare same-model baseline/optimized usage and quality.
- [Integration checklist](evaluation/live_checks.md): collect real, calibrated
  voice and browser evidence from the locked candidate. Use
  `python -m evaluation.release_check evaluation/private/release.json` to
  identify incomplete evidence. The public release.example.json is intentionally
  pending, and its readiness check returns exit code 2.

These tools are offline-tested using synthetic fixtures. They do not establish
that any live performance gate has been passed. Keep raw recordings and traces
private; do not commit generated evidence unless publication is authorized.
