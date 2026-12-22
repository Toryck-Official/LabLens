import json
from openai.types.chat import ChatCompletionMessage
from core.agent import Agent
from core.registry import ToolRegistry
from tools.analysis import register_analysis


def mock_chat(messages, tools):
    if messages[-1]["role"] == "user":
        return ChatCompletionMessage(role="assistant", tool_calls=[{
            "id": "call_summary", "type": "function",
            "function": {"name": "summarize_experiment",
                         "arguments": '{"filename":"experiment_b2.jsonl"}'}
        }])
    result = json.loads(messages[-1]["content"])
    return ChatCompletionMessage(role="assistant", content=json.dumps(result, ensure_ascii=False))


def build_agent(llm=mock_chat):
    registry = ToolRegistry()
    register_analysis(registry)
    return Agent(llm=llm, registry=registry, system_prompt="根据工具返回值报告实验指标。", name="LabLens")


if __name__ == "__main__":
    print(build_agent().run("汇总 experiment_b2.jsonl"))
