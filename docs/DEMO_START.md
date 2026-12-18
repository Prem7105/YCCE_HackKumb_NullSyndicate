# Aaroh classroom demonstration

Use the verified checkout of `integration/classroom-v1` with Python 3.11, Chrome, a microphone, and speakers. Keep valid Sarvam and configured chat-provider credentials in the checkout's ignored `.env` file. The launcher reads them without prompting when they are present.

```powershell
Set-Location 'C:\Users\premy\AppData\Local\Temp\Aaroh-Classroom-Integration'
$env:AAROH_CONTEXT_V1 = '1'
$env:AAROH_RAG_MODE = 'lexical'
$env:AAROH_INDIC_ADAPTERS = '1'
$env:TOKEN_EVAL_MODE = 'optimized'
.\run.ps1 -Port 8104
```

Open `http://127.0.0.1:8104` in Chrome and allow microphone access when starting a live session. Choose another free localhost port if 8104 is occupied. Keep the PowerShell launcher open during the demonstration.

Check `/health` for server startup. `/ready` becomes ready after live STT, chat, and TTS operations succeed. A newly started process can report 503 while those operations are pending. The demo configuration uses lexical retrieval. Hybrid retrieval stays disabled.

The integrated checkout was launched through `run.ps1 -NoPrompt -Port 8104` with an ignored local `.env` and the flags above. Startup, static assets, model assets, and the WebSocket `context_v1` capability were verified. Indic adapters have a successful live Hindi turn. Native adapters passed startup and automated checks, with physical voice comparison still pending.
