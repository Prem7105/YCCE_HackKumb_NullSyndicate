import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
from contracts import SERVER, PlaybackReceipt, parse_client
from session import Session
from test_websocket import Recognition, Speech, until, utterance


def receipt(state, clause, event, frame=128, offset=0):
    return PlaybackReceipt(event=event, session=state.id, turn=clause.turn,
                           clause=clause.clause, frame=frame, offset=offset)


class IntegrationTests(unittest.TestCase):
    def test_ready_preserves_console_capabilities(self):
        ready = {"kind": "ready", "session": "s", "features": {"modes": True, "hints": True}}
        self.assertEqual(SERVER.validate_python(ready).model_dump(exclude_none=True)["features"], ready["features"])
        with self.assertRaises(ValueError):
            SERVER.validate_python({**ready, "features": {"hints": "yes"}})
        self.assertNotIn("features", SERVER.validate_python({"kind": "ready"}).model_dump(exclude_none=True))

    def test_public_snapshot_excludes_interrupted_examples_and_keeps_units(self):
        state = Session()
        state.start_turn(1)
        calculation = {
            "value": 5, "unit": "volt", "steps": ["V = 5 V"], "variables": {},
            "request": {"variables": {"I": {"value": 500, "unit": "mA"}}},
        }
        completed = state.new_clause(1, "Five volts", formula="V = I × R", calculation=calculation)
        interrupted = state.new_clause(1, "Unheard", formula="wrong")
        for clause in (completed, interrupted):
            clause.sent_samples = 1
            clause.end_sent = True
        state.receipt(receipt(state, completed, "playback.start"))
        end = receipt(state, completed, "playback.complete")
        self.assertTrue(state.receipt(end))
        self.assertFalse(state.receipt(end))
        state.receipt(receipt(state, interrupted, "playback.start"))
        state.start_turn(2)
        self.assertFalse(state.receipt(receipt(state, interrupted, "playback.complete")))
        packet = SERVER.validate_python({"kind": "snapshot", "state": state.snapshot()})
        snapshot = json.loads(packet.model_dump_json())["state"]
        self.assertEqual(len(snapshot["notes"]["formulas"]), 1)
        self.assertEqual(snapshot["notes"]["examples"][0]["inputs"]["I"], {"value": 500, "unit": "mA"})
        self.assertEqual([row["text"] for row in snapshot["completed"]], ["Five volts"])
        self.assertFalse(Session().receipt(end))

    def test_worklet_timing_emits_once_using_decision_frame(self):
        connection = app.VoiceConnection(None, {}, None)
        state = connection.state
        state.start_turn(1)
        # Supply the worklet block and its later absolute decision sample.
        end = parse_client('{"event":"speech_end","turn":1,"frame":16000,"offset":0,"decisionFrame":16128}')
        state.speech_end_frame = end.decision_frame
        for frame in (17728, 19328):
            clause = state.new_clause(1)
            clause.sent_samples = 64
            start = receipt(state, clause, "playback.start", frame, 16)
            connection.control_event(start)
            connection.control_event(start)
        events = [packet["metrics"] for packet in connection.metrics]
        self.assertEqual([row["render_ttfa_ms"] for row in events], [101, None])
        self.assertTrue(all(row["audible_ttfa_ms"] is None for row in events))
        state.start_turn(2)
        connection.control_event(start)
        self.assertEqual(connection.rejected_receipts, 3)
        self.assertIsNone(state.first_playback_clause)

    def test_console_hint_and_public_viva_lifecycle(self):
        questions = iter(["Circuits", "2 ampere"])

        class Chat:
            name = "test"

            async def stream_response(self, messages, max_tokens):
                yield json.dumps({
                    "topic": "Circuits", "prompt": "Calculate the current.",
                    "rubric": "private rubric", "hint": "Use the given voltage and resistance.",
                    "numeric_request": {"operation": "calculate", "target": "I",
                                        "variables": {"V": {"value": 4, "unit": "volt"},
                                                      "R": {"value": 2, "unit": "ohm"}},
                                        "relation": {"op": "divide", "args": ["V", "R"]}},
                })

            def get_usage(self):
                return {}

        settings = {"SARVAM_API_KEY": "test-only", "CHAT_PROVIDER": "sarvam", "CHAT_FALLBACK_PROVIDER": ""}
        with patch.dict("os.environ", settings), \
             patch.object(app, "recognition_factory", lambda _: Recognition(questions=questions)), \
             patch.object(app, "chat_factory", lambda *_: Chat()), \
             patch.object(app, "speech_factory", lambda _: Speech()):
            client = TestClient(app.app, base_url="http://localhost")
            with client.websocket_connect("/voice", headers={"origin": "http://localhost", "host": "localhost"}) as socket:
                ready = until(socket, "ready")
                sid = ready["session"]
                self.assertTrue(ready["features"]["hints"])
                socket.send_json({"event": "mode", "value": "viva", "session": sid})
                until(socket, "mode")
                utterance(socket, 1)
                question = until(socket, "playback.end", turn=1)
                socket.send_json({"event": "snapshot", "session": sid})
                pending = until(socket, "snapshot")["state"]
                self.assertIsNone(pending["viva"]["prompt"])
                stamp = {"turn": 1, "session": sid, "clause": question["clause"], "frame": 100, "offset": 10}
                for event in ("playback.start", "playback.complete"):
                    socket.send_json({"event": event, **stamp})
                socket.send_json({"event": "snapshot", "session": sid})
                state = until(socket, "snapshot")["state"]
                self.assertEqual(state["viva"]["prompt"], "Calculate the current.")
                self.assertTrue(state["viva"]["hint_available"])
                self.assertNotIn("private rubric", json.dumps(state))
                self.assertNotIn("expected", state["viva"]["history"][0])
                hint = {"event": "hint", "session": sid, "turn": 1}
                socket.send_json({**hint, "session": "unrelated"})
                until(socket, "error", code="invalid_session")
                socket.send_json({**hint, "turn": 2})
                until(socket, "error", code="stale_hint")
                socket.send_json({**hint, "question_id": "5:1"})
                until(socket, "error", code="invalid_hint")
                socket.send_json(hint)
                hint_end = until(socket, "playback.end", turn=1)
                self.assertNotEqual(hint_end["clause"], question["clause"])
                for event in ("playback.start", "playback.complete"):
                    socket.send_json({"event": event, **stamp, "clause": hint_end["clause"], "frame": 200})
                socket.send_json(hint)
                error = until(socket, "error")
                self.assertIn(error["code"], {"duplicate_hint", "hint_busy"})
                utterance(socket, 2)
                until(socket, "playback.end", turn=2)
                socket.send_json({"event": "snapshot", "session": sid})
                viva = until(socket, "snapshot")["state"]["viva"]
                self.assertEqual(viva["counts"]["assisted"], 1)
                self.assertEqual(viva["history"][0]["status"], "assisted")
                self.assertIsNone(viva["active_question"])
