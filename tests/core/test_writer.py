import asyncio
import unittest

from app import VoiceConnection


class WriterTests(unittest.IsolatedAsyncioTestCase):
    async def test_telemetry_gets_a_slot_during_media_burst(self):
        sent = []
        delivered = asyncio.Event()

        class Browser:
            async def send_json(self, event):
                sent.append(event)
                if event.get("event") == "probe":
                    delivered.set()

        connection = VoiceConnection(Browser(), {}, None)
        connection.state.start_turn(1)
        clause = connection.state.new_clause(1)
        for _ in range(20):
            connection.send_audio(clause, "AQI=")
        connection.mark("probe", 1)
        connection.emit("pong", nonce=1)
        writer = asyncio.create_task(connection.writer())
        try:
            await asyncio.wait_for(delivered.wait(), 1)
            self.assertEqual(sent[0]["kind"], "pong")
            first = next(i for i, row in enumerate(sent) if row["kind"] == "telemetry")
            probe = next(i for i, row in enumerate(sent) if row.get("event") == "probe")
            self.assertEqual(first, 9)
            self.assertEqual(probe, 18)
        finally:
            writer.cancel()
            await asyncio.gather(writer, return_exceptions=True)
