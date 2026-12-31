import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from core.agent import Agent
from core.registry import ToolRegistry
from tools.datasets import register_dataset


class QueryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch("tools.analysis.DATA_DIR", Path(tmp.name)))
        self.file = Path(tmp.name) / "orders.jsonl"
        self.file.write_text("""
{"city":"B","cost":10,"paid":false}
{"city":"A","cost":5,"paid":true}
{"city":"A","cost":15,"paid":false}
{"city":"C","cost":null,"paid":true}
{"city":"D","paid":true}
{"city":"D","cost":true,"paid":null}
{"city":null,"cost":"50"}
""")
        self.registry = ToolRegistry()
        register_dataset(self.registry, self.file.name)

    def call(self, name="aggregate", **kwargs):
        return self.registry.execute(name, json.dumps(kwargs))

    def test_groups(self):
        result = self.call(operation="mean", field="cost", group_by="city", limit=1,
                           also_count_true="paid")
        self.assertEqual(result["overall"], 10)
        self.assertEqual(result["group_count"], 4)
        self.assertEqual(result["skipped_group_rows"], 1)
        self.assertEqual(result["groups_without_values"], 2)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["groups"], [dict(group="A", value=10, valid_rows=2,
                                                 true_count=1, boolean_rows=2)])

    def test_metrics(self):
        for op, expected in dict(sum=30, min=5, max=15, mean=10, count_distinct=5).items():
            self.assertEqual(self.call(operation=op, field="cost")["overall"], expected)
        self.assertEqual(self.call(operation="count_true", field="paid")["overall"], 3)
        result = self.call(operation="mean", field="cost", filters=[dict(field="cost", op="gt", value=20)])
        self.assertIsNone(result["overall"])
        self.assertEqual(result["matched_rows"], 0)

    def test_conditions(self):
        for op, n in [("missing", 1), ("is_null", 1), ("present", 5)]:
            result = self.call(operation="count", filters=[dict(field="cost", op=op)])
            self.assertEqual(result["overall"], n)
        self.assertEqual(self.call(operation="count", filters=[dict(field="cost", op="eq", value=1)])["overall"], 0)
        profile = self.call("profile_column", field="cost", filters=[dict(field="paid", op="eq", value=True)])
        self.assertEqual((profile["missing"], profile["types"]["null"], profile["mean"]), (1, 1, 5))

    def test_opt_in_projection(self):
        self.assertNotIn("query_records", self.registry.list_tools())
        self.registry = ToolRegistry()
        register_dataset(self.registry, self.file.name, allow_records=True)
        result = self.call("query_records", columns=["city"], limit=1,
                           filters=[dict(field="cost", op="gte", value=10)])
        self.assertEqual(result["records"], [{"city": "B"}])
        self.assertTrue(result["truncated"])

    def test_validation(self):
        for args in [dict(limit=31), dict(filters=[dict(field="cost", op="gt", value=True)]),
                     dict(filename="other.jsonl"), dict(filters=[dict(field="city", op="eval")])]:
            with self.assertRaises(ValidationError):
                self.call(operation="count", **args)
        agent = Agent(llm=lambda *_: None, registry=self.registry, system_prompt="test")
        result = agent.execute_tool("aggregate", '{"operation":"count","group_by":"unknown"}')
        self.assertEqual(result["error_type"], "invalid_query")
        self.assertIn("unknown", result["message"])
