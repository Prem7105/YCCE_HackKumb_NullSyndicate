import asyncio
import threading
import unittest
from unittest.mock import patch

import app


class MathTimeoutTests(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_keeps_running_job_in_capacity_budget(self):
        release = threading.Event()
        finished = threading.Event()
        budget = threading.BoundedSemaphore(1)

        def slow():
            try:
                release.wait(1)
            finally:
                finished.set()

        connection = app.VoiceConnection(None, {}, None)
        with patch.object(app, "MATH_TIMEOUT", 0.03), patch.object(app, "MATH_SLOTS", budget):
            try:
                with self.assertRaises(TimeoutError):
                    await connection.math_work(slow)
                with self.assertRaisesRegex(app.ProviderFailure, "math_busy"):
                    await connection.math_work(lambda: 1)
            finally:
                release.set()
                self.assertTrue(await asyncio.to_thread(finished.wait, 1))
