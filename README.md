Aaroh — Less typing, more talking. Built for HackKumbh.

# Aaroh | ED-02 starter

The separate team kit contains ed02_plan.md. This is a development scaffold. It has no built-in answers or benchmark results. Do not claim any threshold until measured. It requires internet and a Sarvam account with active realtime speech, synthesis and chat access. API use may cost money. Ask permission before transmitting voices. Exports contain transcript text.

## Windows PowerShell

Extract the ZIP, open the Aaroh folder in VS Code and use its terminal. Install Python 3.11 with the Windows launcher. Run the following command. The script creates a virtual environment on first run and asks for the key privately if it is missing.

~~~powershell
.\run.ps1
~~~

If scripts are disabled, use these commands in PowerShell without changing policy.

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$secret = Read-Host "Sarvam API key" -AsSecureString
$env:SARVAM_API_KEY = (New-Object System.Net.NetworkCredential("", $secret)).Password
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
~~~

On Linux or macOS use python3 -m venv .venv, activate it, install requirements.txt, set SARVAM_API_KEY privately in the environment and run python -m uvicorn app:app. Run from the directory containing app.py. Optional overrides are TTS_SPEAKER and CHAT_MODEL. Confirm the selected voice works in both languages.

Open http://127.0.0.1:8000 in desktop Chrome. Leave Benchmark empty. Click Start, grant microphone permission and wait for Connected. Use a wired headset. Adjust the threshold above room noise and below speech. Add comma-separated terms and wait for Applied. Speak, interrupt, switch language and export. Stop and reload to start a new session. Never paste credentials in a browser field or commit them. Stop the server with Ctrl+C.

## Tests and evidence

- With Node installed run node test_audio.js. This simulates the worklet queue, including late packets. It cannot measure a sound device.
- Use suite.tsv to record clean/01.wav through clean/20.wav and noise.wav as mono 16 kHz PCM16. Use the virtual environment's Python for all bench commands. Run python bench.py mix. For each trial open Benchmark before starting, select a mixed WAV, start, set terms and click Run clip. Playback feeds the same worklet in real time. Benchmark mode disables microphone input. Use a fresh session for each comparison. Reload with no selected file for the stage.
- Copy results.example.json to results.json. Enter exact raw final transcript strings under off and on. Enter the enabled run's measured ttfa_ms, interruption pass cut_ms (null only for no interruption) and measured stale_frames per trial. Exported event logs aid analysis. They are not completed trial rows. Use python bench.py score results.json. Store false triggers, missed starts, uncompleted trials and extra interruption attempts separately. Do not publish private data.
- The starter provides an energy gate, a queue flush, turn filtering, STT config changes, spoken clauses, a turn-level card and rolling estimates. The cutoff display is only the browser's buffer delay estimate when queued playback is cut. It does not detect acoustic silence. Check time alignment externally. Implement actual loopback verification, robust noisy-room VAD, reconnect, local fallback and live vendor tests before treating this as a submission.
- The current card may arrive after speech begins. Conversation history may contain interrupted content. Test short commands, delayed or missing finals, unexpected provider events and decimal numbers. Default auto reply falls back to Hindi for unrecognized languages. Manual language selection affects replies only.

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
