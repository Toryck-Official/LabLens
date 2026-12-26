"""从 LabLens 根目录运行。只使用本地模拟模型和无副作用的工具。"""
import unittest
from unittest.mock import Mock
from openai.types.chat import ChatCompletionMessage
from pydantic import BaseModel
from core.agent import Agent
from core.result import LLMResult
from core.registry import ToolRegistry


class Query(BaseModel):
    a: int
    b: int


A = '{"a":1,"b":2}'
SAME = '{ "b": 2, "a": 1 }'
B = '{"a":2,"b":3}'


def request(*args) -> LLMResult:
    message = ChatCompletionMessage(role="assistant", tool_calls=[
        dict(id=f"call_{i}", type="function", function=dict(name="lookup", arguments=arg))
        for i, arg in enumerate(args)])
    return LLMResult(message)


def setup():
    calls = []
    def lookup(a, b):
        calls.append((a, b))
        return a + b
    registry = ToolRegistry()
    registry.register("lookup", lookup, "本地查询", Query)
    def repeat(messages, tools):
        result = request(A if len(messages)==2 else SAME)
        result.message.tool_calls[0].id = f"step_{len(messages)}"
        return result
    llm = Mock(side_effect=repeat)
    return Agent(llm, registry, "test"), llm, calls


class LoopGuard(unittest.TestCase):
    def test_repeat(self):
        agent, llm, calls = setup()
        with self.assertRaisesRegex(RuntimeError, "重复"):
            agent.run("test")
        self.assertEqual((llm.call_count, len(calls)), (3, 2))

    def test_batch(self):
        agent, llm, calls = setup()
        llm.side_effect = [request(A, SAME, A)]
        with self.assertRaisesRegex(RuntimeError, "重复"):
            agent.run("test")
        self.assertEqual(len(calls), 2)

    def test_reset(self):
        agent, llm, calls = setup()
        done = LLMResult(ChatCompletionMessage(role="assistant", content="ok"))
        llm.side_effect = [request(A, A, B, A, A), done, request(A), done]
        self.assertEqual(agent.run("first"), "ok")
        self.assertEqual(agent.run("second"), "ok")
        self.assertEqual(len(calls), 6)

    def test_bad_json(self):
        agent, llm, calls = setup()
        llm.side_effect = [request("{"), LLMResult(ChatCompletionMessage(role="assistant", content="ok"))]
        self.assertEqual(agent.run("invalid"), "ok")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
