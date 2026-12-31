"""
	管理可调用工具，统一处理工具注册与动态分发。
"""

from dataclasses import dataclass
from collections.abc import Callable
from typing import Any
from pydantic import BaseModel


class ToolInputError(ValueError):
    """可安全回传给模型的工具参数错误。"""


@dataclass
class Tool:
    name: str
    func: Callable[..., Any]
    description: str
    schema: type[BaseModel]


class ToolRegistry:

    def __init__(self):
        self.tools: dict[str, Tool] = {}

    def register(
        self, 
        name: str, 
        func: Callable,
        description: str,
        schema: type[BaseModel]
        ) -> None:
        """注册工具。"""
        if name in self.tools:
            raise KeyError(f"工具 {name!r} 已存在")
        if not callable(func):
            raise TypeError("传入对象不可被调用")

        self.tools[name] = Tool(name,func,description,schema)

    def execute(
        self,
        name: str,
        arguments: str
    ) -> Any:

        if name not in self.tools:
            raise KeyError(f"工具 {name!r} 不存在")

        tool = self.tools[name]
        params = tool.schema.model_validate_json(arguments)
        return tool.func(**params.model_dump())

    def get_tool_schemas(self) -> list[dict]:
        """自动生成工具描述列表(供 LLM 参考)"""
        schemas = []

        for tool in self.tools.values():

            schemas.append({
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.schema.model_json_schema()
                }
            })

        return schemas

    def list_tools(self) -> list[str]:
        """列出当前已经注册的工具名称。"""
        return list(self.tools.keys())

    def unregister(self, name: str) -> None:
        """删除已经注册的工具。"""
        if name not in self.tools:
            raise KeyError("工具名不存在")
        self.tools.pop(name)