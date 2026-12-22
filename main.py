from core.agent import Agent
from core.registry import ToolRegistry
from openai.types.chat import ChatCompletionMessage


def mock_chat(messages, tools):

    return ChatCompletionMessage(
        role="assistant",
        content="你好，我是 LabLens 科研助手。"
    )


if __name__ == "__main__":

    registry = ToolRegistry()

    agent = Agent(
        llm=mock_chat,
        registry=registry,
        system_prompt="你是一个科研实验分析助手。",
        name="LabLens"
    )
    reply = agent.run("你好")

    print(reply)

    assert reply == "你好，我是 LabLens 科研助手。"

