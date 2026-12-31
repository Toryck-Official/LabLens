"""对比完整历史、五轮窗口和历史工具遮蔽。默认仅在本地核对题库。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
from time import perf_counter

from core.agent import Agent
from core.registry import ToolRegistry
from tools.datasets import register_dataset

FILE = 'verimap_stage0_demo.jsonl'
DATA = Path(__file__).parent / 'data' / FILE
ARMS = {'B0': (10, None), 'B1': (5, None), 'B2': (5, 200)}
PROMPT = ('你是实验统计助手。用工具或已有查询结果回答，逐题独立应用筛选条件，除非明确引用前文。'
          '禁止猜测。只输出一个十进制整数，不加解释；无法确定时只输出 UNKNOWN。'
          '“记录数”指行数。文件为 VeriMAP 实验日志。')


def cases():
    rows = [json.loads(s) for s in DATA.read_text().splitlines() if s.strip()]
    sessions = {}
    def add(s, question, group=None, **conditions):
        # 标准答案直接遍历原始行，不复用工具实现。
        expected = sum(all(r.get(k) == v for k, v in conditions.items()) for r in rows)
        filters = [dict(field=k, op='eq', value=v) for k,v in conditions.items() if k != group]
        args = dict(operation='count', filters=filters, group_by=group, limit=30)
        sessions.setdefault(s, []).append((question, expected, args, conditions.get(group)))

    add('S1','全文件多少行？')
    for event in ('iteration','node_attempt'):
        add('S1', f'event 为 {event} 的行数？', event=event)
    for i in range(1,5):
        add('S1', f'全表 attempt_idx={i} 的行数？', attempt_idx=i)
    for i in range(1,4):
        add('S1', f'全表 iter_idx={i} 的行数？', iter_idx=i)

    for i in (1,2,3):
        add('S2',f'按 attempt_idx 分组统计 iter_idx={i} 的记录数，仅返回 attempt_idx=1 组的行数。',
            'attempt_idx', iter_idx=i, attempt_idx=1)
        add('S2','沿用上题的 iter_idx，改查 attempt_idx=2 的行数。', iter_idx=i, attempt_idx=2)
        add('S2','同一个 iter_idx 下，不限 attempt_idx，retry_exhausted 为 true 的行数？',
            iter_idx=i, retry_exhausted=True)
    add('S2','第七题分组结果中 attempt_idx=3 的行数？', iter_idx=3,attempt_idx=3)

    add('S3','将 task_id=T053 记为甲。按 iter_idx 分组统计甲的记录数，只报第1组（iter_idx=1）的行数。',
        'iter_idx', task_id='T053',iter_idx=1)
    add('S3','将 task_id=T065 记为乙。乙的全部记录数？',task_id='T065')
    for i in (1,2):
        add('S3',f'按 iter_idx 分组统计 verification_score={i} 的行数，只报 iter_idx=2 的组。',
            'iter_idx',verification_score=i,iter_idx=2)
    add('S3','甲的全部记录数？',task_id='T053')
    add('S3','全表 retry_exhausted 为 true 的行数？',retry_exhausted=True)
    add('S3','全表 event=iteration 且 iter_idx=2 的行数？',event='iteration',iter_idx=2)
    add('S3','全表 event=node_attempt 且 iter_idx=3 的行数？',event='node_attempt',iter_idx=3)
    add('S3','乙的记录里，event=iteration 的行数？',task_id='T065',event='iteration')
    add('S3','甲的记录里，attempt_idx=1 的行数？',task_id='T053',attempt_idx=1)
    return sessions


def registry():
    tools = ToolRegistry()
    register_dataset(tools, FILE)
    return tools


def verify(sessions):
    tools = registry()
    for questions in sessions.values():
        for q,expected,args,key in questions:
            result = tools.execute('aggregate',json.dumps(args))
            actual = result['overall'] if key is None else next(
                (g['value'] for g in result['groups'] if g['group']==key),0)
            if actual != expected:
                raise ValueError((q,actual,expected))


def total(rows, field):
    values = [r[field] for r in rows]
    return sum(values) if None not in values else None


def run(arm, sid, questions, llm):
    turns, threshold = ARMS[arm]
    agent = Agent(llm,registry(),PROMPT,max_steps=6,reserve_final=True,
                  max_history_turns=turns,mask_threshold=threshold)
    history = []
    for i,(q,expected,_,_) in enumerate(questions,1):
        events = []
        _, stats = agent.context.build_with_stats(history)
        start = perf_counter()
        error = None
        answer = ''
        try:
            turn = agent.run_turn(q,history,emit=events.append,detailed=True)
            history.extend(turn)
            answer = (turn[-1].get('content') or '').strip()
        except Exception as exc:
            error = type(exc).__name__
            if any(e['event']=='llm_error' for e in events):
                raise RuntimeError(f'{arm}/{sid}/{i} {error}') from None
        calls = [e for e in events if e['event']=='llm']
        tools = [e for e in events if e['event']=='tool']
        yield dict(arm=arm,session=sid,number=i,question=q,expected=expected,answer=answer,
                   correct=answer==str(expected),error=error, seconds=round(perf_counter()-start,3),
                   prompt=total(calls,'prompt_tokens'),completion=total(calls,'completion_tokens'),
                   calls=len(calls),tools=len(tools),failed_tools=sum(not e['success'] for e in tools),
                   **stats)


def summarize(rows):
    return dict(n=len(rows),correct=sum(r['correct'] for r in rows),
                avg_seconds=round(total(rows,'seconds')/len(rows),2),
                **{k:total(rows,k) for k in ('prompt','completion','tools','calls','masked_tools','failed_tools')})


def replay(sessions):
    """固定每题一次工具调用和一次回答，测上下文长度，不模拟模型决策。"""
    from core.context import ContextManager
    tools = registry()
    rows = []
    for sid,questions in sessions.items():
        history = []
        for i,(question,expected,args,key) in enumerate(questions,1):
            payload = json.dumps(args,ensure_ascii=False)
            result = tools.execute('aggregate',payload)
            call_id = f'{sid}_{i}'
            turn = [
                dict(role='user',content=question),
                dict(role='assistant',tool_calls=[dict(id=call_id,type='function',
                     function=dict(name='aggregate',arguments=payload))]),
                dict(role='tool',tool_call_id=call_id,content=json.dumps(
                    dict(success=True,data=result),ensure_ascii=False)),
                dict(role='assistant',content=str(expected)),
            ]
            for arm,(window,threshold) in ARMS.items():
                recent,stats = ContextManager(window,mask_threshold=threshold).build_with_stats(history)
                # 统计每道题首次组装的历史正文，避免重复计算本轮内的模型调用。
                chars = sum(len(m.get('content') or '') for m in recent)
                rows.append(dict(arm=arm,session=sid,number=i,question=question,expected=expected,
                                 history_chars=chars,**stats))
            history.extend(turn)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--online', action='store_true')
    parser.add_argument('--jobs',type=int,default=3,choices=range(1,10))
    args = parser.parse_args()
    sessions = cases()
    verify(sessions)
    print('已交叉核对',sum(map(len,sessions.values())),'题',flush=True)
    if not args.online:
        rows = replay(sessions)
        print('固定轨迹回放，非模型实测。策略 / 会话 / 历史正文字符 / 遮蔽次数 / 截断消息次数')
        for arm in ARMS:
            for sid in [*sessions,'ALL']:
                group = [r for r in rows if r['arm']==arm and sid in (r['session'],'ALL')]
                print(arm,sid,total(group,'history_chars'),total(group,'masked_tools'),total(group,'dropped_messages'))
        return
    from core.llm import chat,model
    from tempfile import mkdtemp
    Path('logs').mkdir(exist_ok=True)
    out = Path(mkdtemp(prefix='eval-',dir='logs'))
    print(out,flush=True)
    meta = dict(model=model,arms=ARMS,sha256=hashlib.sha256(DATA.read_bytes()).hexdigest(),
                jobs=args.jobs,prompt=PROMPT)
    (out/'config.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2))
    def execute(pair):
        arm,sid = pair
        with (out/f'{arm}-{sid}.jsonl').open('w') as f:
            for row in run(arm,sid,sessions[sid],chat):
                print(json.dumps(row,ensure_ascii=False),file=f,flush=True)
        print(arm,sid,'完成',flush=True)
    # 相同题组的三个策略同期运行，每个会话内部严格串行。
    with ThreadPoolExecutor(args.jobs) as pool:
        for sid in sessions:
            list(pool.map(execute,[(arm,sid) for arm in ARMS]))
    summary = {}
    for arm in ARMS:
        rows = [json.loads(line) for p in sorted(out.glob(f'{arm}-*.jsonl')) for line in p.read_text().splitlines()]
        summary[arm] = summarize(rows)
        print(arm,summary[arm])
    (out/'summary.json').write_text(json.dumps(summary,indent=2))


if __name__ == '__main__':
    main()
