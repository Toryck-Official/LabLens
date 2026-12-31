"""只读分析本轮选中的 JSONL，原始行留在本机。"""
import json
from collections import Counter
from functools import partial
from core.registry import ToolInputError
from tools.query import (AggregateArgs, ProfileArgs, QueryArgs,
                         aggregate, profile_column, query_records)

from pydantic import BaseModel, ConfigDict, ValidationError

from tools.analysis import Record, _path, summarize_experiment


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


def read_rows(filename: str):
    with _path(filename).open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                raise ValueError(f"第 {line_no} 行 JSON 无效") from None
            if not isinstance(row, dict):
                raise ValueError(f"第 {line_no} 行应为 JSON 对象")
            yield row


def inspect_schema(filename: str) -> dict:
    fields = {}
    total = 0
    standard = True
    for row in read_rows(filename):
        total += 1
        for key, value in row.items():
            if len(fields) >= 100 and key not in fields or len(key) > 100:
                raise ValueError("字段超过 100 个或字段名过长")
            counts = fields.setdefault(key, Counter())
            counts["null" if value is None else type(value).__name__] += 1
        if standard:
            try:
                Record.model_validate(row)
            except ValidationError:
                standard = False
    if not total:
        raise ValueError("实验文件为空")
    return dict(rows=total, supports_summary=standard, fields={
        key: dict(types=dict(counts), missing=total - sum(counts.values()))
        for key, counts in fields.items()
    })


def register_dataset(registry, filename: str, *, allow_records: bool = False):
    schema = inspect_schema(filename)

    def bind(operation):
        def run(**args):
            names = [args.get("field"), args.get("group_by"), args.get("also_count_true"), *args.get("columns", [])]
            names.extend(f["field"] for f in args["filters"])
            for name in names:
                if name is not None and name not in schema["fields"]:
                    raise ToolInputError(f"未知字段 {name}，请根据当前文件顶层字段修正。")
            try:
                result = operation(read_rows(filename), **args)
                json.dumps(result, allow_nan=False)
                return result
            except (OverflowError, ValueError) as exc:
                raise ToolInputError("数据格式无效或数值超出可计算范围，请检查文件。") from exc
        return run

    registry.register("inspect_schema", lambda: schema,
                      "查看总行数、顶层字段、类型分布和缺失数。", NoArgs)
    registry.register("aggregate", bind(aggregate),
                      "按条件计算行数、去重数、数值指标或布尔真值数，可分组排名。"
                      "overall 覆盖筛选后全部行，group_count 为不同有效组数。"
                      "空白、非标量、超过80字符的组名不参与分组。数值计算忽略非数值。", AggregateArgs)
    registry.register("profile_column", bind(profile_column),
                      "查看筛选后单列的缺失、类型、不同标量数和数字最小值、最大值、均值。", ProfileArgs)
    if allow_records:
        registry.register("query_records", bind(query_records),
                          "按文件顺序读取筛选后前几行指定列，省略嵌套值和超过160字符的文本。", QueryArgs)
    if schema["supports_summary"]:
        registry.register("summarize_experiment", partial(summarize_experiment, filename),
                          "汇总标准实验记录的成功率、Token 和耗时。", NoArgs)
