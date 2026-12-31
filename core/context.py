import json


MASKED_RESULT = '{"success":true,"masked":true,"note":"历史工具结果已省略"}'


class ContextManager:
    """只处理已完成的历史。system 消息和当前轮由 Agent 单独添加。"""

    def __init__(self, max_history_turns: int = 5, *, mask_threshold: int | None = 200):
        if max_history_turns < 0:
            raise ValueError("历史轮数不能为负数")
        self.max_history_turns = max_history_turns
        self.mask_threshold = mask_threshold  # 字符数。None 表示只用滑动窗口。

    def split_turns(self, history: list[dict]) -> list[list[dict]]:
        """遇到 user 开启新轮次，其后的 assistant 和 tool 都属于这一轮。"""
        turns = []
        for message in history:
            if message["role"] == "user":
                turns.append([])
            if not turns:
                raise ValueError("历史必须从 user 消息开始")
            turns[-1].append(message)
        return turns

    def mask_observation(self, message: dict) -> dict:
        """只替换较长的成功工具结果，保留原消息和 tool_call_id。"""
        if message["role"] != "tool" or self.mask_threshold is None:
            return message
        content = message.get("content")
        if not isinstance(content, str) or len(content) <= max(self.mask_threshold, len(MASKED_RESULT)):
            return message
        # 离线轨迹的成功状态可能在正文之外，保留原文字数和阈值口径。
        if "tool_success" in message:
            success = message["tool_success"]
        else:
            try:
                result = json.loads(content)
            except ValueError:
                return message
            success = result.get("success") if isinstance(result, dict) else None
        if success is not True:
            return message
        return {**message, "content": MASKED_RESULT}

    def build_with_stats(self, history: list[dict]) -> tuple[list[dict], dict]:
        turns = self.split_turns(history)
        recent = turns[-self.max_history_turns:] if self.max_history_turns else []
        messages = []
        masked = 0
        saved_chars = 0
        for index, turn in enumerate(recent):
            keep_full = index == len(recent) - 1
            for original in turn:
                message = original if keep_full else self.mask_observation(original)
                if message is not original:
                    masked += 1
                    saved_chars += len(original["content"]) - len(message["content"])
                messages.append(message)

        return messages, {
            "history_turns": len(turns),
            "kept_turns": len(recent),
            "dropped_messages": len(history) - len(messages),
            "masked_tools": masked,
            "masked_chars": saved_chars,
        }

    def build(self, history: list[dict]) -> list[dict]:
        messages, _ = self.build_with_stats(history)
        return messages
