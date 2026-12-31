import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from core import session
from core.context import ContextManager
from tests.test_loop_guard import A, B, request, setup
from tests.test_trace import DONE


class SlidingWindow(unittest.TestCase):
    def test_group_and_slice(self):
        old = [{"role": "user", "content": "old"}, {"role": "assistant", "content": "ok"}]
        recent = [{"role": "user", "content": "recent"},
                  request(A, B).message.model_dump(exclude_none=True),
                  {"role": "tool", "tool_call_id": "call_0", "content": "3"},
                  {"role": "tool", "tool_call_id": "call_1", "content": "5"},
                  {"role": "assistant", "content": "ok"}]
        history = old + recent
        window = ContextManager(1)
        self.assertEqual(window.split_turns(history), [old, recent])
        self.assertEqual(window.build(history), recent)
        self.assertEqual(ContextManager(0).build(history), [])
        self.assertEqual(ContextManager().build([]), [])
        self.assertEqual(ContextManager().build(history), history)
        with self.assertRaises(ValueError):
            ContextManager(-1)
        with self.assertRaises(ValueError):
            window.build(recent[2:])

    def test_seventh_question(self):
        agent, llm, _ = setup()
        llm.side_effect = [request(A), DONE]
        events = []
        with TemporaryDirectory() as tmp, patch.object(session, "DB", Path(tmp) / "demo.db"):
            for i in range(1, 7):
                session.save_turn("demo", [{"role": "user", "content": str(i)},
                                           {"role": "assistant", "content": "ok"}])
            agent.run("7", session_id="demo", emit=events.append)
            sent = llm.call_args.args[0]
            self.assertEqual(sent[0]["role"], "system")
            self.assertEqual([m["content"] for m in sent if m["role"] == "user"], list("234567"))
            self.assertEqual([m["content"] for m in session.load_history("demo")
                              if m["role"] == "user"], list("1234567"))
            rows = [e for e in events if e["event"] == "llm"]
            self.assertEqual([e["message_count"] for e in rows], [12, 14])
            self.assertEqual([(e["kept_turns"], e["history_turns"], e["dropped_messages"])
                              for e in rows], [(5, 6, 2), (5, 6, 2)])


class ObservationMasking(unittest.TestCase):
    def test_masking_preserves_history_and_protocol(self):
        import json
        from core.context import MASKED_RESULT
        long = json.dumps({"success": True, "data": "x" * 300})
        error = json.dumps({"success": False, "message": "y" * 300})
        old = [{"role": "user", "content": "old"},
               request(A, B).message.model_dump(exclude_none=True),
               {"role": "tool", "tool_call_id": "call_0", "content": long},
               {"role": "tool", "tool_call_id": "call_1", "content": error},
               {"role": "assistant", "content": "old answer"}]
        recent = [{"role": "user", "content": "recent"},
                  request(A).message.model_dump(exclude_none=True),
                  {"role": "tool", "tool_call_id": "call_0", "content": long},
                  {"role": "assistant", "content": "recent answer"}]
        history = old + recent
        self.assertEqual(ContextManager(mask_threshold=None).build(history), history)
        self.assertEqual(ContextManager(1).build(history), recent)
        agent, llm, _ = setup()
        llm.side_effect = [request(A), DONE]
        events = []
        with TemporaryDirectory() as tmp, patch.object(session, "DB", Path(tmp) / "test.db"):
            session.save_turn("s", old)
            session.save_turn("s", recent)
            agent.run("next", session_id="s", emit=events.append)
            self.assertEqual(session.load_history("s")[:len(history)], history)
        sent = llm.call_args.args[0][1:1 + len(history)]
        self.assertEqual(sent[2], {**old[2], "content": MASKED_RESULT})
        self.assertEqual(sent[3:], history[3:])
        for event in events:
            if event["event"] == "llm":
                self.assertEqual(event["history_turns"], 2)
                self.assertEqual(event["dropped_messages"], 0)
                self.assertEqual(event["masked_tools"], 1)
                self.assertEqual(event["masked_chars"], len(long) - len(MASKED_RESULT))

    def test_short_or_unrecognized_result(self):
        for text in ['{"success":true}', 'x' * 300, '"'+ 'y' * 300 + '"']:
            original = dict(role="tool", content=text)
            self.assertIs(ContextManager().mask_observation(original), original)
