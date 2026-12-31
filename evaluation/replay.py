"""在历史模型决策点回放上下文策略，不重新执行工具或向模型重发对话。"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sqlite3
from contextlib import closing

from core.context import ContextManager
from evaluation.trace_mapping import adapt, propose


def load_traces(path: Path):
    if path.suffix == ".sqlite3":
        sessions = {}
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            for sid, payload in db.execute("SELECT session_id, messages FROM turns ORDER BY id"):
                sessions.setdefault(sid, []).extend(json.loads(payload))
        traces = list(sessions.values())
    else:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            traces = [data]
        elif isinstance(data, dict) and isinstance(data.get("simulations"), list):
            traces = [s.get("messages") if isinstance(s, dict) else None for s in data["simulations"]]
        elif isinstance(data, dict):
            traces = [data.get("messages")]
        else:
            traces = []
    if not traces or not all(isinstance(t, list) and t and all(isinstance(m, dict) for m in t)
                             for t in traces):
        raise ValueError("需要非空消息数组、messages、simulations[].messages 或 LabLens SQLite")
    return traces


def chars(messages):
    return sum(len(m["content"] or "") for m in messages)


def replay(trace):
    """首条 user 前的开场白固定保留。只裁剪已完成轮，当前轮内的工具消息始终完整。"""
    policies = {
        "full": ContextManager(len(trace), mask_threshold=None),
        "window": ContextManager(5, mask_threshold=None),
        "mask": ContextManager(len(trace), mask_threshold=200),
        "both": ContextManager(5, mask_threshold=200),
    }
    stats = Counter()
    history, current = [], []
    prefix_chars = 0
    for msg in trace:
        if msg["role"] == "user":
            history.extend(current)
            current = []
            # 同一用户轮内的多次推理共享已完成的历史。
            contexts = {k: buf.build_with_stats(history) for k, buf in policies.items()}
        elif not current:
            prefix_chars += chars([msg])
            continue
        if msg["role"] == "assistant":
            stats["decisions"] += 1
            fixed = prefix_chars + chars(current)
            for name, (messages, counts) in contexts.items():
                stats[name] += fixed + chars(messages)
                stats[name + "_masked"] += counts["masked_tools"]
        current.append(msg)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--llm", action="store_true", help="缓存未命中时将字段名和类型发送到配置模型")
    parser.add_argument("--cache", type=Path, default=Path(__file__).resolve().parents[1] / ".work/trace-rules")
    args = parser.parse_args()
    for path in args.paths:
        try:
            traces, source = adapt(load_traces(path), args.cache, propose if args.llm else None)
            totals = Counter()
            for trace in traces:
                totals.update(replay(trace))
        except (ValueError, OSError, sqlite3.Error) as exc:
            parser.error(f"{path.name}: {exc}")
        print(path.name, source, "轨迹数", len(traces), "决策点", totals["decisions"])
        for arm in ("full", "window", "mask", "both"):
            print(arm, "累计正文字符", totals[arm], "累计遮蔽次数", totals[arm + "_masked"])


if __name__ == "__main__":
    main()
