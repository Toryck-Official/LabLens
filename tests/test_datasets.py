import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openai.types.chat import ChatCompletionMessage
from pydantic import ValidationError

from core.agent import Agent
from core.registry import ToolRegistry
from core.result import LLMResult
from tools.datasets import inspect_schema, register_dataset


class DatasetTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch("tools.analysis.DATA_DIR", Path(tmp.name)))
        self.file = Path(tmp.name) / "log.jsonl"
        self.file.write_text(
            '{"task_id":"private","event":"attempt","score":null}\n'
            '{"task_id":"private","event":"attempt","score":1}\n'
            '{"event":"iteration"}\n'
        )
        self.registry = ToolRegistry()
        register_dataset(self.registry, self.file.name)

    def test_schema(self):
        result = self.registry.execute("inspect_schema", "{}")
        self.assertEqual(result["fields"]["score"],
                         {"types": {"null": 1, "int": 1}, "missing": 1})
        self.assertNotIn("summarize_experiment", self.registry.list_tools())
        self.assertNotIn("private", json.dumps(result))

    def test_scope(self):
        for args in ('{"operation":"count","filename":"other.jsonl"}', '{"field":"score"}'):
            with self.assertRaises(ValidationError):
                self.registry.execute("aggregate", args)

    def test_invalid_rows(self):
        for text in ("", "[]", "{}\nbad"):
            self.file.write_text(text)
            with self.assertRaises(ValueError):
                inspect_schema(self.file.name)

    def test_standard(self):
        self.file.write_text('{"task_id":"A","success":true,"tokens":3,"latency":1}')
        registry = ToolRegistry()
        register_dataset(registry, self.file.name)
        self.assertEqual(registry.execute("summarize_experiment", "{}")["total_tokens"], 3)

    def test_loop(self):
        calls = iter([("inspect_schema", {}), ("aggregate", {"operation": "count", "group_by": "event"}),
                      ("aggregate", {"operation": "count_distinct", "field": "task_id"})])
        results = []

        def chat(messages, tools):
            if messages[-1]["role"] == "tool":
                results.append(json.loads(messages[-1]["content"])["data"])
            call = next(calls, None)
            if not call:
                return LLMResult(ChatCompletionMessage(role="assistant", content="完成"))
            name, args = call
            return LLMResult(ChatCompletionMessage(role="assistant", tool_calls=[{
                "id": f"call_{len(results)}", "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)}
            }]))

        Agent(llm=chat, registry=self.registry, name="test", system_prompt="test").run("统计")
        self.assertEqual(results[0]["rows"], 3)
        self.assertEqual({item["group"]: item["value"] for item in results[1]["groups"]}, {"attempt": 2, "iteration": 1})
        self.assertEqual(results[2], dict(matched_rows=3, valid_rows=2, overall=1))
