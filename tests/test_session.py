import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from core import session


class SessionStore(unittest.TestCase):
    def test_isolation_and_restart(self):
        turn = [{"role": "user", "content": "我是 Toryck"},
                {"role": "assistant", "content": "你好"}]
        with TemporaryDirectory() as d, patch.object(session, "DB", Path(d) / "test.db"):
            session.save_turn("A", turn)
            self.assertEqual(session.load_history("B"), [])
            self.assertEqual(session.load_history("A"), turn)
            with self.assertRaises(ValueError):
                session.save_turn("A", turn[:1])
            self.assertEqual(session.load_history("A"), turn)
