import asyncio
import unittest
from unittest.mock import patch

import app


class VocabularyTimeoutTests(unittest.IsolatedAsyncioTestCase):
    def connection(self):
        connection = app.VoiceConnection(None, {}, None)
        connection.state.start_turn(1)
        connection.state.terms, connection.state.terms_revision = ['old'], 1
        connection.state.begin_terms(['new'], 2)
        return connection

    def pending(self, connection, revision=2, turn=1):
        done = asyncio.get_running_loop().create_future()
        connection.active_config = done
        connection.active_config_request = dict(session=connection.state.id, turn=turn,
                                                revision=revision, terms=['new'])
        return done

    async def test_timeout_errors_retain_failed_request_context(self):
        connection = self.connection()
        done = self.pending(connection)
        with patch.object(app, 'CONFIG_TIMEOUT', .001):
            self.assertFalse(await connection.await_config(done, connection.epoch, 2))
        errors = [event for event in connection.control if event['kind'] == 'error']
        self.assertEqual({event['code'] for event in errors}, {'terms_interrupted', 'terms_timeout'})
        for event in errors:
            self.assertEqual((event['session'], event.get('turn'), event.get('revision')),
                             (connection.state.id, 1, 2))
        self.assertEqual((connection.state.terms_revision, connection.state.terms), (1, ['old']))
        self.assertIsNone(connection.state.pending_terms)

    async def test_old_timeout_cannot_cancel_newer_update(self):
        connection = self.connection()
        old = self.pending(connection)
        newer = self.pending(connection, 3)
        connection.state.pending_terms = (3, ['newer'])
        with patch.object(app, 'CONFIG_TIMEOUT', .001):
            self.assertFalse(await connection.await_config(old, connection.epoch, 2))
        self.assertIs(connection.active_config, newer)
        self.assertEqual(connection.state.pending_terms, (3, ['newer']))
        self.assertFalse(connection.control)

    async def test_old_turn_failure_is_session_scoped(self):
        connection = self.connection()
        self.pending(connection)
        connection.state.start_turn(2)
        connection.invalidate_stt()
        event = next(event for event in connection.control if event['kind'] == 'error')
        self.assertEqual(event['revision'], 2)
        self.assertIsNone(event.get('turn'))

    async def test_queued_revision_does_not_inherit_previous_request_turn(self):
        connection = self.connection()
        self.pending(connection, revision=1)
        connection.invalidate_stt()
        event = next(event for event in connection.control if event['kind'] == 'error')
        self.assertEqual(event['revision'], 2)
        self.assertIsNone(event.get('turn'))
        self.assertEqual(connection.state.terms, ['old'])

