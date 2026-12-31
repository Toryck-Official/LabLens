import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from core import session


class RunLimits(unittest.IsolatedAsyncioTestCase):
    def test_draft_hidden_until_success(self):
        with TemporaryDirectory() as tmp, patch.object(session, 'DB', Path(tmp) / 'db'):
            session.initialize()
            session.set_title('one', 'pending', create=True)
            self.assertTrue(session.exists('one'))
            self.assertEqual(session.sessions(), [])
            session.save_turn('one', [dict(role='user', content='hi'),
                                      dict(role='assistant', content='hello')])
            self.assertEqual([s['id'] for s in session.sessions()], ['one'])

    async def test_silent_worker_released(self):
        with patch.dict(os.environ, LLM_API_KEY='offline', LLM_BASE_URL='http://localhost',
                        LLM_MODEL='offline'), patch('openai.OpenAI'):
            from server import app

        class Silent:
            returncode = None
            def __init__(self):
                self.stdout = asyncio.StreamReader()
                self.stdin = self
            def write(self, data):
                pass
            def close(self):
                pass
            def kill(self):
                self.returncode = -9
            async def communicate(self):
                return b'', b''
            async def wait(self):
                return self.returncode

        for idle, total, expected in [(0.01, 1, 'WorkerIdleTimeout'), (1, 0.01, 'RunTimeout')]:
            run = app.Run()
            app.active['test'] = run
            with (patch.object(app.asyncio, 'create_subprocess_exec', return_value=Silent()),
                  patch.object(app, 'WORKER_IDLE_SECONDS', idle),
                  patch.object(app, 'RUN_SECONDS', total), patch.object(app, 'record_failure')):
                events = [json.loads(e.data) async for e in app.events('test', app.Prompt(message='hi'), run)]
            self.assertEqual(events[-2]['error_type'], expected)
            self.assertEqual(events[-1]['event'], 'failed')
            self.assertNotIn('test', app.active)
            self.assertEqual(run.process.returncode, -9)
