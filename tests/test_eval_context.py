import unittest
from unittest.mock import patch
import eval_context as bench
from core.result import LLMResult
from openai.types.chat import ChatCompletionMessage


class Evaluation(unittest.TestCase):
    @unittest.skipUnless(bench.DATA.exists(), '本地未提供 VeriMAP 日志')
    def test_fixture_and_window_boundaries(self):
        sessions = bench.cases()
        self.assertEqual([len(v) for v in sessions.values()], [10]*3)
        bench.verify(sessions)
        rows = bench.replay(sessions)
        self.assertEqual(len(rows),90)
        for row in rows:
            self.assertEqual(row['history_turns'],row['number']-1)
            limit = 10 if row['arm']=='B0' else 5
            self.assertEqual(row['kept_turns'],min(limit,row['number']-1))
            if row['arm']!='B2':
                self.assertEqual(row['masked_tools'],0)
        self.assertTrue(any(r['masked_tools'] for r in rows))

    def test_unknown_is_in_denominator(self):
        replies = iter([' 42 ', 'UNKNOWN'])
        def llm(messages, tools):
            return LLMResult(ChatCompletionMessage(role='assistant',content=next(replies)),10,2,12)
        with patch.object(bench,'registry',return_value=bench.ToolRegistry()):
            rows = list(bench.run('B1','S', [('q',42,{},None)]*2,llm))
        stats = bench.summarize(rows)
        self.assertEqual((stats['correct'],stats['n'],stats['prompt'],stats['completion']),(1,2,20,4))
        self.assertIsNone(bench.total([{'prompt':None}],'prompt'))
