"""Queued PCM batching preserves recognition bytes and control ordering."""
import asyncio
from collections import deque
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import app
from contracts import SpeechBoundary, Terms


class Recognition:
    def __init__(self, delay=0):
        self.sent = []
        self.delay = delay
        self.ended = asyncio.Event()

    async def send_start(self):
        self.sent.append(('start', None))

    async def send_pcm(self, pcm):
        self.sent.append(('pcm', pcm))
        await asyncio.sleep(self.delay)

    async def send_end(self):
        self.sent.append(('end', None))
        self.ended.set()

    async def ping(self):
        pass


async def replay(enabled, frames, delay=0, paced=False, with_terms=False):
    voice = app.VoiceConnection(None, {}, None)
    provider = Recognition(delay)
    started = asyncio.Event(); started.set()
    boundary = {'turn': 0, 'ended': False, 'utterance': None, 'completed_ids': deque(maxlen=16)}

    async def send_config(*args, **kwargs):
        provider.sent.append(('terms', None))
        future = asyncio.get_running_loop().create_future(); future.set_result(True)
        return future

    async def await_config(*args, **kwargs):
        return True

    with patch.object(app, 'STT_PCM_BATCH', enabled), patch.object(app, 'LATENCY_TRACE', True), \
         patch.object(voice, 'send_config', send_config), patch.object(voice, 'await_config', await_config):
        voice.control_event(SpeechBoundary(event='speech_start', turn=1))
        task = asyncio.create_task(voice.recognition_input(provider, voice.epoch, started, boundary, voice.inputs))
        try:
            for index, frame in enumerate(frames):
                if with_terms and index == len(frames)//2:
                    voice.control_event(Terms(event='terms', terms=['flux'], revision=1))
                voice.queue_input('pcm', frame)
                if paced:
                    await asyncio.sleep(.005)
            voice.control_event(SpeechBoundary(event='speech_end', turn=1))
            await asyncio.wait_for(provider.ended.wait(), 2)
            await asyncio.sleep(0)
            assert voice.input_bytes == 0
            assert voice.state.turn_times['stt.end.dequeued'] >= voice.state.turn_times['speech.end']
            elapsed = (voice.state.turn_times['stt.end.sent'] - voice.state.turn_times['speech.end'])*1000
            return provider.sent, elapsed
        finally:
            await app.stop_tasks([task])
            await voice.state.close()


class STTBatchTests(IsolatedAsyncioTestCase):
    async def test_bytes_and_default_and_queue_depth(self):
        frames = [bytes([index])*320 for index in range(20)]
        for enabled in (False, True):
            sent, _ = await replay(enabled, frames)
            pcm = [v for kind,v in sent if kind=='pcm']
            self.assertEqual(b''.join(pcm), b''.join(frames))
            self.assertEqual(sent[0][0], 'start')
            self.assertEqual(sent[-1][0], 'end')
            self.assertEqual(len(pcm), 2 if enabled else 20)
            self.assertLessEqual(max(map(len,pcm)), app.STT_BATCH_BYTES)

    async def test_terms_boundary_order_is_unchanged(self):
        frames = [bytes([index])*320 for index in range(12)]
        sent, _ = await replay(True, frames, with_terms=True)
        split = sent.index(('terms',None))
        self.assertEqual(b''.join(v for k,v in sent[:split] if k=='pcm'), b''.join(frames[:6]))
        self.assertEqual(b''.join(v for k,v in sent[split:] if k=='pcm'), b''.join(frames[6:]))

    async def test_no_intentional_wait_when_queue_empty(self):
        frames = [bytes([index])*320 for index in range(6)]
        sent, _ = await replay(True, frames, paced=True)
        self.assertEqual([v for k,v in sent if k=='pcm'],frames)

    async def test_backlog_reduction_with_slow_mock_transport(self):
        frames = [bytes([index])*320 for index in range(30)]
        # Queue the same backlog in both arms and verify fewer transport
        # writes independent of OS timer resolution. Timings belong in the
        # interleaved benchmark, where every raw sample is retained.
        cold, _ = await replay(False, frames, delay=.008)
        batched, _ = await replay(True, frames, delay=.008)
        self.assertEqual(b''.join(v for k,v in cold if k == 'pcm'), b''.join(v for k,v in batched if k == 'pcm'))
        self.assertLess(sum(k == 'pcm' for k,v in batched), sum(k == 'pcm' for k,v in cold))
