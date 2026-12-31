import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from core.context import MASKED_RESULT
from evaluation.replay import load_traces, replay
from evaluation.trace_mapping import TAU, NATIVE, adapt, inspect, normalize


def example():
    return [
        dict(role="assistant", content="Hello"),
        dict(role="user", content="private question"),
        dict(role="assistant", content=None, tool_calls=[
            dict(id="id1", name="get", arguments={"customer": "private value"}),
            dict(id="id2", name="get", arguments={}),
        ], raw_data={"secret": "hidden"}),
        dict(role="tool", id="id2", error=True, content='{"success":true}' + ' ' * 300),
        dict(role="tool", id="id1", error=False, content="a" * 201),
        dict(role="assistant", content="done"),
        dict(role="user", content="next"),
        dict(role="assistant", content="ok"),
        dict(role="user", content="third"),
        dict(role="assistant", content="ok"),
        dict(role="user", content="###STOP###"),
    ]


class TraceMappingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cache = Path(folder.name)

    def test_preserve_calls_and_replay(self):
        raw = example()
        traces, source = adapt([raw], self.cache)
        self.assertEqual(source, "builtin")
        trace = traces[0]
        self.assertEqual(len(trace), len(raw))
        self.assertEqual(trace[3]["tool_call_id"], "id2")
        self.assertIs(trace[3]["tool_success"], False)
        self.assertEqual(trace[4]["content"], raw[4]["content"])
        self.assertEqual(json.loads(trace[2]["tool_calls"][0]["function"]["arguments"]),
                         {"customer": "private value"})
        counts = replay(trace)
        self.assertEqual(counts["decisions"], 4)
        self.assertEqual(counts["mask_masked"], 1)
        self.assertEqual(counts["full"]-counts["mask"], 201-len(MASKED_RESULT))
        self.assertNotIn("tool_success", raw[4])

    def test_native_window(self):
        raw = [dict(role="user", content="U"), dict(role="assistant", content="A")] * 7
        counts = replay(normalize(raw, NATIVE))
        self.assertEqual((counts["full"], counts["window"]), (49, 47))
        trace = normalize([
            raw[0], dict(role="assistant", tool_calls=[dict(id="x", function={
                "name": "q", "arguments": "{}"})]),
            dict(role="tool", tool_call_id="x", content='{"success":false}'), raw[1],
        ], NATIVE)
        self.assertFalse(trace[2]["tool_success"])

    def test_protocol_errors(self):
        for index, update in [(3, {"id": "wrong"}), (4, {"id": "id2"}),
                              (4, {"error": "false"}), (3, {"role": "user"})]:
            trace = example()
            trace[index].update(update)
            with self.assertRaises(ValueError):
                normalize(trace, TAU)
        with self.assertRaises(ValueError):
            normalize(example()[:4], TAU)

    def test_schema_only(self):
        schema = json.dumps(inspect([example()]))
        self.assertIn("tool_calls[].name", schema)
        for key in ("private", "customer", "raw_data", "secret", "id1", "hidden"):
            self.assertNotIn(key, schema)

    def test_renamed_fields_retry_and_cache(self):
        raw = example()
        for m in raw:
            m["speaker"] = m.pop("role")
            m["text"] = m.pop("content")
            if "id" in m:
                m["ref"] = m.pop("id")
        correct = dict(TAU.model_dump(), role="speaker", content="text", result_id="ref")
        generate = Mock(side_effect=[json.dumps(dict(correct, result_id="id")), json.dumps(correct)])
        data, origin = adapt([raw], self.cache, generate)
        self.assertEqual(origin, "generated:2")
        self.assertIn("id", generate.call_args.args[1])
        self.assertEqual(data[0], normalize(example(), TAU))
        self.assertEqual(adapt([raw], self.cache, generate), (data, "cache"))
        self.assertEqual(generate.call_count, 2)
        # 相同结构但 ID 错误，缓存命中也不能跳过校验。
        raw[3]["ref"] = "unknown"
        with self.assertRaises(ValueError):
            adapt([raw], self.cache)

    def test_fail_closed(self):
        generate = Mock(return_value=json.dumps(dict(TAU.model_dump(), python="pass")))
        with self.assertRaisesRegex(ValueError, "两次"):
            adapt([example()], self.cache, generate)
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_envelopes(self):
        path = self.cache / "test.json"
        for obj in (example(), {"messages": example()}, {"simulations": [{"messages": example()}]}):
            path.write_text(json.dumps(obj))
            self.assertEqual(load_traces(path), [example()])
