"""Run from LabLens using the project interpreter. No model API calls."""
import unittest
from openai.types.chat import ChatCompletionMessage
from core.result import LLMResult
from tests.test_loop_guard import setup, request, A, SAME

DONE = LLMResult(ChatCompletionMessage(role="assistant", content="ok"))


class Trace(unittest.TestCase):
    def setUp(self):
        self.agent, self.llm, self.calls = setup()
        self.events = []

    def run_once(self):
        return self.agent.run("test", emit=self.events.append)

    def test_success(self):
        self.llm.side_effect = [request(A), DONE]
        self.assertEqual(self.run_once(), "ok")
        self.assertEqual([(e["event"], e["step"]) for e in self.events],
                         [("llm", 1), ("tool", 1), ("llm", 2)])
        for e in self.events:
            self.assertGreaterEqual(e["duration_ms"], 0)
        tool = self.events[1]
        self.assertEqual((tool["name"], tool["call_id"], tool["success"]),
                         ("lookup", "call_0", True))
        self.assertEqual([e["count"] for e in self.events if e["event"] == "llm"], [1, 0])

    def test_invalid_arguments(self):
        self.llm.side_effect = [request("{"), DONE]
        self.run_once()
        self.assertIs(self.events[1]["success"], False)

    def test_guard(self):
        self.llm.side_effect = [request(A, SAME, A)]
        with self.assertRaisesRegex(RuntimeError, "重复"):
            self.run_once()
        self.assertEqual([e["event"] for e in self.events], ["llm", "tool", "tool", "blocked"])
        self.assertEqual(self.events[-1]["call_id"], "call_2")
        self.assertEqual(len(self.calls), 2)

    def test_optional(self):
        self.llm.side_effect = [DONE]
        self.assertEqual(self.agent.run("test"), "ok")


if __name__ == "__main__":
    unittest.main(verbosity=2)
