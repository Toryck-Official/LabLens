import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from tools.analysis import summarize_experiment
from research_demo import build_agent, mock_chat


class TestAnalysis(unittest.TestCase):
    def test_loop(self):
        def chat(messages, tools):
            self.assertEqual(tools[0]["function"]["name"], "summarize_experiment")
            if messages[-1]["role"] != "user":
                self.assertEqual(messages[-1]["tool_call_id"], "call_summary")
                self.assertEqual(messages[-1]["role"], "tool")
            return mock_chat(messages, tools)
        examples = Path(__file__).resolve().parents[1] / "examples"
        with patch("tools.analysis.DATA_DIR", examples):
            result = json.loads(build_agent(chat).run("汇总 experiment_b2.jsonl"))
        self.assertEqual(result, {"success": True, "data": dict(
            total_tasks=5, successful_tasks=3, success_rate=.6,
            total_tokens=10000, avg_tokens=2000., avg_latency=5.)})

    def test_invalid(self):
        with TemporaryDirectory() as tmp, patch("tools.analysis.DATA_DIR", Path(tmp)):
            for text in ("", "bad json", "{}"):
                with self.subTest(text=text):
                    (Path(tmp) / "bad.jsonl").write_text(text)
                    with self.assertRaises(ValueError):
                        summarize_experiment("bad.jsonl")

    def test_traversal(self):
        with self.assertRaises(ValueError):
            summarize_experiment("../experiment_b2.jsonl")
