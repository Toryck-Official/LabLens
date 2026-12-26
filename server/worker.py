import json
import sys

from openai import omit

from core.agent import Agent
from core.llm import client, model
from core.registry import ToolRegistry
from core.result import LLMResult
from core.session import load_history
from tools.analysis import ExperimentArgs, summarize_experiment


def emit(event: dict):
    print(json.dumps(event, ensure_ascii=False), flush=True)


def stream_chat(messages: list[dict], tools: list[dict]) -> LLMResult:
    with client.chat.completions.stream(
        model=model,
        messages=messages,
        tools=tools or omit,
        stream_options={"include_usage": True},
        extra_body={"thinking": {"type": "disabled"}},
    ) as stream:
        for event in stream:
            if event.type == "content.delta":
                emit({"event": "delta", "text": event.delta})
        response = stream.get_final_completion()
    if response.choices[0].finish_reason not in {"stop", "tool_calls"}:
        raise RuntimeError("模型未完成回复")
    return LLMResult.from_response(response)


def main():
    request = json.load(sys.stdin)
    registry = ToolRegistry()
    selected = request.get("file")
    if selected:
        def analyze(filename: str):
            if filename != selected:
                raise ValueError("只能读取本轮选中的文件")
            return summarize_experiment(filename)

        registry.register("summarize_experiment", analyze, "统计本轮选中的实验文件。", ExperimentArgs)
    agent = Agent(
        llm=stream_chat, registry=registry, name="LabLens",
        system_prompt=(
            "你是 LabLens 科研助手。默认使用简洁的中文 Markdown 回复。"
            "仅根据已获得的结果报告实验指标，禁止编造数据。"
            + ("本轮已选择文件，必须调用 summarize_experiment 查询该文件。"
               if selected else "需要读取新实验时，请用户通过输入框的实验按钮选择文件。")
        ),
    )
    question = request["message"]
    if selected:
        question += f"\n\n实验文件：{selected}"
    turn = agent.run_turn(question, load_history(request["sid"]),
                          emit=emit, detailed=True)
    emit({"event": "completed", "messages": turn})


if __name__ == "__main__":
    main()
