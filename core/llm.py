"""
    封装兼容 OpenAI 协议的模型调用，保留消息与 Token 用量。
"""

import os

from dotenv import load_dotenv
from openai import OpenAI

from core.result import LLMResult


load_dotenv()

# 注册LLM客户端
client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.environ["LLM_BASE_URL"],
    timeout=20.0,
    max_retries=0,
)

model = os.environ["LLM_MODEL"]

# 将 message 和 tool 打包给 llm
def chat(
    messages: list[dict],
    tools: list[dict] | None = None
) -> LLMResult:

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
    
    return LLMResult.from_response(response)

