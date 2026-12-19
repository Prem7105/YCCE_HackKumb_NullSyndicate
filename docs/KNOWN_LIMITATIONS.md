# Demonstration limitations

- The complete core suite passes 272 tests with safe context defaults and all five latency switches enabled. Six older fixture assertions fail when the demo context flags are enabled, including with the latency switches disabled. Dedicated context, classroom, maths, provider and response-quality groups pass under the demo flags.
- The current restricted runner denies child-process launches from Node (`EPERM`). Direct Chrome DevTools checks covered navigation and nine viewport sizes. The Chrome reconnect launcher and neural browser smoke need a rerun in an unrestricted release runner.
- The live cold/warm cache observations measure first PCM received by a WebSocket client. Audible output and browser render timing require a physical browser trial.
- Physical acoustic interruption cutoff and audible time to first audio have no calibrated measurements. Synthetic cutoff and browser events cannot establish these targets.
- Physical hold-to-talk reconnection, classroom noise, mute recovery, and independent browser-session trials remain to be completed with the demonstration microphone and speakers.
- The earlier physical false-interruption observation has no new measured resolution. Member 2's hands-free follow-up added tests and diagnostics without changing production audio thresholds.
- Lexical retrieval safely misses some unseen queries. The challenging set matched 21 of 24. Hybrid retrieval has no verified local E5 weights and remains disabled.
- A WebSocket reconnection starts a fresh server session. Topic memory, pending viva state, and notes from the disconnected session do not resume automatically.
- Live answer quality varied. One Kirchhoff request received a rhyme and a later Hindi explanation ran long. Prompt and speech cleanup corrections now have automated coverage, with physical replay pending.
- The local spoken-calculation corrections passed automated regressions. They still require a complete physical two-turn replay on the updated integrated server.
- Optional public audio replay recordings were unavailable locally, so the echo replay command requiring those fixtures did not complete.
