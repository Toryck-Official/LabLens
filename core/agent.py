
import json
import logging


from time import perf_counter
from collections.abc import Callable
from pydantic import ValidationError

from core.context import ContextManager
from core.session import load_history, save_turn
from core.registry import ToolRegistry, ToolInputError
from core.result import LLMResult

logger = logging.getLogger(__name__)


class Agent:
    def __init__(
        self,
        llm: Callable[[list[dict], list[dict]], LLMResult],
        registry: ToolRegistry,
        system_prompt: str,
        name: str = "Agent",
        max_steps: int = 5,
        *,
        reserve_final: bool = False,
        max_history_turns: int = 5,
        mask_threshold: int | None = 200,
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
        self.reserve_final = reserve_final
        self.context = ContextManager(max_history_turns, mask_threshold=mask_threshold)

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
        except ToolInputError as e:
            return {"success": False, "error_type": "invalid_query", "message": str(e)}
        except ValueError as e:
            return{
                "success": False,
                "error_type": "value_error",
                "message": "值错误"
            }

    def run(
        self,
        user_input: str,
        *,
        session_id: str | None = None,
        emit: Callable | None = None
    ) -> str:
        history = load_history(session_id) if session_id is not None else []
        turn = self.run_turn(user_input, history, emit=emit)
        if session_id is not None:
            save_turn(session_id, turn)
        return turn[-1].get("content") or ""

    def run_turn(
        self,
        user_input: str,
        history: list[dict],
        *,
        emit: Callable | None = None,
        detailed: bool = False,
    ) -> list[dict]:
        # 将执行和保存分开，允许服务端在确认运行结束后提交完整轮次。
        # 每次用户提问只裁一次。后续工具调用仍能看到本轮全部消息。
        recent, context_stats = self.context.build_with_stats(history)
        messages = [{"role": "system", "content": self.system_prompt}, *recent]
        turn_start = len(messages)

        messages.append({
            "role": "user",
            "content": user_input
        })

        previous_call = None
        repeat_count = 0
        max_repeat = 3
        run_tokens: int | None = 0

        for step in range(self.max_steps):

            # 最后一轮只基于已有证据答复。临时指令不写入对话历史。
            final_only = self.reserve_final and step == self.max_steps - 1
            schemas = [] if final_only else self.registry.get_tool_schemas()
            request = messages
            if final_only:
                prompt = self.system_prompt + (
                    "\n本轮查询预算已用完。请仅依据已成功获得的结果直接回答，"
                    "逐项指出尚未查到的内容，禁止猜测、继续请求工具或声称未完成的查询已成功。"
                )
                request = [{"role": "system", "content": prompt}, *messages[1:]]
            if detailed and emit is not None:
                emit({"event": "llm_started", "step": step + 1, "final_only": final_only})
            start = perf_counter()
            try:
                result = self.llm(request, schemas)
                msg = result.message
            except Exception as e:
                # LLM 调用失败
                if emit is not None:
                    emit({
                        "event": "llm_error",
                        "step": step + 1,
                        "duration_ms": (perf_counter() - start) * 1000,
                        "error_type": type(e).__name__
                    })
                raise
            duration_ms = (perf_counter() - start) * 1000
            step_tokens = result.total_tokens

            if step_tokens is None or run_tokens is None:
                run_tokens = None
            else:
                run_tokens += step_tokens
            # LLM 调用成功
            if emit is not None:
                emit({
                    "event": "llm",
                    "step": step + 1,
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.completion_tokens,
                    "message_count": len(request),
                    **context_stats,
                    "available_tools": [] if final_only else self.registry.list_tools(),
                    "duration_ms": duration_ms,
                    "count": len(msg.tool_calls or []),
                    "step_tokens": step_tokens,
                    "run_tokens": run_tokens
                })
            messages.append(msg.model_dump(exclude_none=True))
            # 直接返回最终的自然语言回复
            if not msg.tool_calls:
                logger.info("最终回复:%s",msg.content or "")
                return messages[turn_start:]

            if final_only:
                break

            for tool_call in msg.tool_calls:
                name = tool_call.function.name
                args = tool_call.function.arguments
                call_id = tool_call.id

                try:
                    normalized_args = json.dumps(
                        json.loads(args),
                        sort_keys=True
                    )
                except json.JSONDecodeError:
                    normalized_args = args

                current_call = (name, normalized_args)
                if current_call == previous_call:
                    repeat_count += 1
                else:
                    repeat_count = 1

                previous_call = current_call
                if repeat_count >= max_repeat:
                    logger.warning("工具重复调用达到上限次数 %d 次",repeat_count)
                    if emit is not None:
                        emit({
                            "event": "blocked",
                            "step": step + 1,
                            "call_id": call_id,
                        })
                    raise RuntimeError(f"工具 {name} 连续重复调用 {repeat_count} 次，已停止")

                if detailed and emit is not None:
                    emit({"event": "tool_started", "step": step + 1,
                          "name": name, "call_id": call_id, "arguments": args})
                start = perf_counter()
                tool_result = self.execute_tool(name, args)
                duration_ms = (perf_counter() - start) * 1000

                if emit is not None:
                    emit({
                        "event": "tool",
                        "step": step + 1,
                        "name": name,
                        "call_id": call_id,
                        "duration_ms": duration_ms,
                        "success": tool_result["success"],
                        **({"result": tool_result} if detailed else {}),
                    })
                messages.append({
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": json.dumps(tool_result, ensure_ascii=False)
                })

        if emit is not None:
            emit({"event": "step_limit", "step": self.max_steps})
        raise RuntimeError("Agent 已达到最大执行步数")
