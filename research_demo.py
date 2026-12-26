from openai.types.chat import ChatCompletionMessage
from core.agent import Agent
from core.result import LLMResult
from core.registry import ToolRegistry
from tools.analysis import register_analysis


def mock_chat(messages, tools) -> LLMResult:
    if messages[-1]["role"] == "user":
        message = ChatCompletionMessage(role="assistant", tool_calls=[{
            "id": "call_summary", "type": "function",
            "function": {"name": "summarize_experiment",
                         "arguments": '{"filename":"experiment_b2.jsonl"}'}
        }])
    else:
        message = ChatCompletionMessage(role="assistant", content=messages[-1]["content"])
    return LLMResult(message)


def build_agent(llm=mock_chat):
    registry = ToolRegistry()
    register_analysis(registry)
    return Agent(llm=llm, registry=registry, system_prompt="根据工具返回值报告实验指标。", name="LabLens")


if __name__ == "__main__":
    print(build_agent().run("汇总 experiment_b2.jsonl"))
