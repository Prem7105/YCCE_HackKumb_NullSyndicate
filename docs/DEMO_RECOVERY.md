# Demonstration recovery

If the page does not reach Live, check the running launcher and `/health`. Check `/ready` after a real provider operation. A 503 response before verified STT, chat, and TTS activity is expected. Read the displayed stage-specific error before retrying. Quota exhaustion and invalid credentials require account correction. Avoid repeated connection attempts after these permanent failures.

If speech recognition or playback fails transiently, let the current turn end, then try one new turn in the same session. Use End session and Start live session if the WebSocket does not recover. A restarted session begins with fresh topic memory, so restate the subject and quantities. Keep the microphone permission enabled in Chrome.

If hold-to-talk is active during a disconnect, release the control. After reconnection, make a new deliberate press before speaking. Check that the microphone gate is closed first. Do not rely on an old pressed state.

If the primary demonstration port is occupied, run the same launcher with another free localhost port and open that port in Chrome. Keep `.env` local and ignored. Do not copy credentials into screenshots, reports, browser JavaScript, or Git.
