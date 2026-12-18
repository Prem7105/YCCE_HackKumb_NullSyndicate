"""Shared protocol reference. Only member 01 changes this file.
Existing client controls use event, server data and worklet messages use kind.
Proposed extensions must be supported by sender and receiver before use.
"""
SAMPLE_RATE = 16000
CLIENT_EVENTS = ("speech_start", "speech_end", "terms", "language")
SERVER_KINDS = ("ready", "transcript.partial", "transcript.final", "pcm", "card", "ack", "error")
WORKLET_KINDS = ("mic", "level", "first", "speech_start", "speech_end")
PLANNED_IDS = ("session", "turn", "clause")
PLANNED_RECEIPTS = ("playback.complete", "playback.cut")
