"""
    封装兼容 OpenAI 协议的模型调用，保留完整响应消息。
"""

import os

from dotenv import load_dotenv
from openai import OpenAI
from openai.types.chat import ChatCompletionMessage


load_dotenv()

# 注册LLM客户端
client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.environ["LLM_BASE_URL"],
    timeout=30.0,
    max_retries=1,
)

model = os.environ["LLM_MODEL"]

# 将 message 和 tool 打包给 llm
def chat(
    messages: list[dict],
    tools: list[dict] | None = None
) -> ChatCompletionMessage:

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=tools,
        extra_body={
            "thinking": {
                "type": "disabled"
            }
        }
    )
    
    return response.choices[0].message

