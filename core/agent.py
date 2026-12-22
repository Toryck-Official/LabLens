import json
import logging

from time import perf_counter
from collections.abc import Callable
from pydantic import ValidationError

from core.registry import ToolRegistry

logger = logging.getLogger(__name__)



class Agent:
    def __init__(
        self,
        llm: Callable,
        registry: ToolRegistry,
        system_prompt: str,
        name: str = "Agent",
        max_steps: int = 5
    ) -> None:
        if max_steps < 1:
            raise ValueError(f"迭代次数小于 1")
        if not callable(llm):
            raise TypeError("LLM不可调用")
        self.llm = llm
        self.registry = registry
        self.system_prompt = system_prompt
        self.name = name
        self.max_steps = max_steps

    def execute_tool(
        self,
        name: str,
        arguments: str
    ) -> dict:

        try:
            res = self.registry.execute(name,arguments)
            return {
                "success": True,
                "data": res,
            }
        except ValidationError as e:
            return {
                "success": False,
                "error_type": "validation_error",
                "message": str(e)
            }

        except KeyError as e:
            return{
                "success": False,
                "error_type": "tool_not_found",
                "message": "请从已提供的工具列表中选择工具"
            }
        except ValueError as e:
            return{
                "success": False,
                "error_type": "value_error",
                "message": "值错误"
            }

    def run(self, user_input: str) -> str:
        messages = [
            {
                "role": "system",
                "content": self.system_prompt
            },
            {
                "role": "user",
                "content": user_input
            }
        ]
        for step in range(self.max_steps):

            logger.info("正在执行第 %d 轮", step + 1)
            start = perf_counter()
            msg = self.llm(messages, self.registry.get_tool_schemas())
            elapsed = perf_counter() - start
            logger.info("模型调用耗时 %.3f 秒", elapsed)
            messages.append(msg.model_dump(exclude_none=True))
            logger.info(
                "第 %d 轮完整消息:\n%s",
                step + 1,
                msg.model_dump_json(indent=2, exclude_none=True)
            )
            # 直接返回最终的自然语言回复
            if not msg.tool_calls:
                logger.info("最终回复:%s",msg.content or "")
                
                return msg.content or ""

            for tool_call in msg.tool_calls:
                name = tool_call.function.name
                args = tool_call.function.arguments
                call_id = tool_call.id
                logger.info("正在调用工具 %s", name)
                start = perf_counter()
                tool_result = self.execute_tool(name, args)
                elapsed = perf_counter() - start
                logger.info("工具调用耗时 %.3f 秒", elapsed)
                messages.append({
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": json.dumps(tool_result, ensure_ascii=False)
                })
        

        raise RuntimeError("Agent 已达到最大执行步数")