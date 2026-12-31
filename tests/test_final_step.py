import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from openai.types.chat import ChatCompletionMessage
from core.result import LLMResult
from tests.test_loop_guard import setup, request, A, B


class FinalStep(unittest.TestCase):
    def test_five_queries_then_summary(self):
        agent, llm, calls = setup()
        agent.max_steps = 6
        agent.reserve_final = True
        done = LLMResult(ChatCompletionMessage(role="assistant", content="done"))
        llm.side_effect = [request(A, B), request(A), request(B), request(A, B), request(A, B), done]
        events = []
        messages = agent.run_turn("test", [], detailed=True, emit=events.append)
        self.assertEqual(len(calls), 8)
        self.assertEqual(messages[-1]["content"], "done")
        self.assertEqual(llm.call_count, 6)
        final, tools = llm.call_args.args
        self.assertEqual(tools, [])
        self.assertEqual(final[-1]["role"], "tool")
        self.assertEqual(final[1:], messages[:-1])
        self.assertTrue(events[-2]["final_only"])
        self.assertEqual(events[-1]["available_tools"], [])

    def test_final_never_executes_more_tools(self):
        agent, llm, calls = setup()
        agent.max_steps = 2
        agent.reserve_final = True
        llm.side_effect = [request(A), request(B)]
        events = []
        with self.assertRaisesRegex(RuntimeError, "步数"):
            agent.run("test", emit=events.append)
        self.assertEqual(len(calls), 1)
        self.assertEqual(events[-1]["event"], "step_limit")

    def test_diagnostic_metadata(self):
        with patch.dict(os.environ, LLM_API_KEY="offline", LLM_BASE_URL="http://localhost", LLM_MODEL="offline"), patch("openai.OpenAI"):
            from server import app
        with TemporaryDirectory() as tmp, patch.object(app, "ROOT", Path(tmp)):
            app.record_failure([dict(event="tool", success=False, arguments="private",
                                     result=dict(error_type="validation_error", message="secret")),
                                dict(event="blocked", step=3)], 1)
            log = (Path(tmp) / "logs/failed_runs.jsonl").read_text()
            self.assertNotIn("secret", log)
            self.assertNotIn("private", log)
            steps = json.loads(log)["steps"]
            self.assertEqual(steps[0]["error_type"], "validation_error")
            self.assertEqual(steps[-1]["event"], "blocked")
