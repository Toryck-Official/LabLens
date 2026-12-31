"""Offline verification with synthetic SDK responses. No model or keys required."""
import unittest
from unittest.mock import Mock

from openai.types.chat import ChatCompletion, ChatCompletionMessage
from core.agent import Agent
from core.registry import ToolRegistry
from core.result import LLMResult
from pydantic import BaseModel


def response(step_tokens, *, call=False):
    msg = {"role": "assistant", "content": "done"}
    if call:
        msg = {"role": "assistant", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "ping", "arguments": "{}"}}
        ]}
    usage = None if step_tokens is None else {
        "prompt_tokens": step_tokens - 5, "completion_tokens": 5, "total_tokens": step_tokens
    }
    raw = ChatCompletion.model_validate({
        "id": "fixture", "model": "mock", "object": "chat.completion", "created": 1,
        "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if call else "stop"}],
        "usage": usage,
    })
    return LLMResult.from_response(raw)


class ModelResult(unittest.TestCase):
    def test_usage(self):
        r = response(120)
        self.assertEqual((r.prompt_tokens, r.completion_tokens, r.total_tokens), (115, 5, 120))
        self.assertEqual(r.message.content, "done")
        self.assertIsNone(response(None).total_tokens)

    def test_demos_return_llm_result(self):
        from main import mock_chat as greeting
        from research_demo import mock_chat as research
        for model in (greeting, research):
            result = model([{"role": "user", "content": "hi"}], [])
            self.assertIsInstance(result, LLMResult)
            self.assertIsInstance(result.message, ChatCompletionMessage)
            self.assertIsNone(result.total_tokens)


class Accounting(unittest.TestCase):
    def setUp(self):
        class Empty(BaseModel):
            pass
        registry = ToolRegistry()
        registry.register("ping", lambda: "pong", "Connectivity check", Empty)
        self.llm = Mock()
        self.agent = Agent(self.llm, registry, "test")
        self.events = []

    def test_accumulate_and_reset(self):
        self.llm.side_effect = [response(120, call=True), response(80), response(35)]
        for _ in range(2):
            self.assertEqual(self.agent.run("ping", emit=self.events.append), "done")
        rows = [e for e in self.events if e["event"] == "llm"]
        self.assertEqual([(e["step_tokens"], e["run_tokens"]) for e in rows],
                         [(120, 120), (80, 200), (35, 35)])
        self.assertEqual([(e["prompt_tokens"], e["completion_tokens"]) for e in rows],
                         [(115, 5), (75, 5), (30, 5)])
        self.assertEqual([e["message_count"] for e in rows], [2, 4, 2])
        self.assertEqual([e["available_tools"] for e in rows], [["ping"], ["ping"], ["ping"]])
        history = self.llm.call_args_list[1].args[0]
        self.assertEqual(history[2]["tool_calls"][0]["id"], history[3]["tool_call_id"])
        self.assertNotIn("total_tokens", history[2])
        self.assertNotIn("message", history[2])

    def test_unknown_stays_unknown(self):
        self.llm.side_effect = [response(None, call=True), response(80)]
        self.agent.run("ping", emit=self.events.append)
        rows = [e for e in self.events if e["event"] == "llm"]
        self.assertEqual([(e["step_tokens"], e["run_tokens"]) for e in rows],
                         [(None, None), (80, None)])
        self.assertIsNone(rows[0]["prompt_tokens"])
        self.assertIsNone(rows[0]["completion_tokens"])

    def test_no_tools_with_history(self):
        self.agent.registry.unregister("ping")
        self.llm.return_value = response(5)
        history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]
        self.agent.run_turn("test", history, emit=self.events.append, detailed=True)
        row = next(e for e in self.events if e["event"] == "llm")
        self.assertEqual(row["message_count"], 4)
        self.assertEqual(row["available_tools"], [])
        self.assertEqual(row["prompt_tokens"], 0)

    def test_timeout(self):
        error = TimeoutError("timeout")
        self.llm.side_effect = [response(120, call=True), error]
        with self.assertRaises(TimeoutError) as caught:
            self.agent.run("ping", emit=self.events.append)
        self.assertIs(caught.exception, error)
        self.assertEqual([e["event"] for e in self.events], ["llm", "tool", "llm_error"])

    def test_no_emitter(self):
        self.llm.return_value = response(100)
        self.assertEqual(self.agent.run("ping"), "done")
