"""可选本地回归测试。用 SQLite 独立核对 Worker 返回的所有排名和总数。"""
import io
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from openai.types.chat import ChatCompletionMessage

from core.result import LLMResult
from tools.analysis import DATA_DIR

DEMO = DATA_DIR / "verimap_stage0_demo.jsonl"


@unittest.skipUnless(DEMO.is_file(), "需要本地 VeriMAP 样例")
class DemoTest(unittest.TestCase):
    def test_worker_vs_sql(self):
        with patch.dict("os.environ", LLM_API_KEY="offline",
                        LLM_BASE_URL="http://localhost", LLM_MODEL="offline"), patch("openai.OpenAI"):
            from server import worker

        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        renamed = Path(tmp.name) / "renamed.jsonl"
        shutil.copyfile(DEMO, renamed)
        self.enterContext(patch("tools.analysis.DATA_DIR", renamed.parent))
        nodes = dict(field="event", op="eq", value="node_attempt")
        queries = [
            dict(operation="count", filters=[nodes, dict(field="attempt_idx", op="gt", value=1)],
                 group_by="task_id", also_count_true="retry_exhausted", limit=20),
            dict(operation="count", filters=[nodes, dict(field="retry_exhausted", op="eq", value=True)],
                 group_by="task_id", limit=1),
        ]

        def chat(messages, tools):
            names = [t["function"]["name"] for t in tools]
            self.assertNotIn("rank_retries", names)
            self.assertIn("aggregate", names)
            if messages[-1]["role"] == "tool":
                return LLMResult(ChatCompletionMessage(role="assistant", content="ok"))
            return LLMResult(ChatCompletionMessage(role="assistant", tool_calls=[{
                "id": str(i), "type": "function",
                "function": {"name": "aggregate", "arguments": json.dumps(q)}
            } for i, q in enumerate(queries)]))

        events = []
        request = dict(sid="offline", file=renamed.name, message="重试排名")
        with (patch.object(worker, "stream_chat", chat), patch.object(worker, "emit", events.append),
              patch.object(worker, "load_history", return_value=[]),
              patch("sys.stdin", io.StringIO(json.dumps(request)))):
            worker.main()
        retries, exhausted = [json.loads(m["content"])["data"]
                              for m in events[-1]["messages"] if m["role"] == "tool"]
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE logs(line TEXT)")
            with DEMO.open() as lines:
                db.executemany("INSERT INTO logs VALUES (?)", ((line,) for line in lines))
            db.execute("""CREATE VIEW grouped AS
                SELECT line->>'task_id' AS task, SUM((line->>'attempt_idx') > 1) AS retries,
                       SUM(line->>'retry_exhausted') AS exhausted
                FROM logs WHERE line->>'event' = 'node_attempt' GROUP BY task""")
            totals = db.execute("""SELECT SUM(retries), SUM(retries>0), SUM(exhausted),
                                   SUM(exhausted>0) FROM grouped""").fetchone()
            top = db.execute("""SELECT * FROM grouped WHERE retries>0
                                ORDER BY retries DESC, task ASC LIMIT 20""").fetchall()
        self.assertEqual(totals, (retries["overall"], retries["group_count"],
                                  exhausted["overall"], exhausted["group_count"]))
        self.assertEqual(top, [(r["group"], r["value"], r["true_count"]) for r in retries["groups"]])
