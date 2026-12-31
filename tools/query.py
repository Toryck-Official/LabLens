"""单文件、顶层标量查询。所有操作都从同一组过滤条件开始。"""
from collections import Counter
from math import isfinite
import operator
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Name = Annotated[str, Field(min_length=1, max_length=100)]
Scalar = int | float | bool | Annotated[str, Field(max_length=160)]
OPS = {"gt": operator.gt, "gte": operator.ge, "lt": operator.lt, "lte": operator.le}


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Filter(Args):
    field: Name
    op: Literal["eq", "ne", "gt", "gte", "lt", "lte", "is_null", "missing", "present"]
    value: Scalar | None = None

    @model_validator(mode="after")
    def check_value(self):
        if self.op in OPS and type(self.value) not in (int, float):
            raise ValueError("数值比较需要数字 value")
        if self.op in ("eq", "ne") and self.value is None:
            raise ValueError("eq/ne 需要非空 value，判断 null 请用 is_null")
        if self.op in ("is_null", "missing", "present") and self.value is not None:
            raise ValueError("存在性检查不接受 value")
        return self


class Filtered(Args):
    filters: list[Filter] = Field(default_factory=list, max_length=8,
        description="全部条件同时满足。missing 为缺字段，is_null 为显式空值，present 为存在且非空。")


class AggregateArgs(Filtered):
    operation: Literal["count", "count_distinct", "sum", "mean", "min", "max", "count_true"]
    field: Name | None = Field(None, description="count 统计行数时省略，其他操作必填。")
    group_by: Name | None = Field(None, description="可选分组字段，省略时计算整体值。")
    also_count_true: Name | None = Field(None, description="可选布尔列，附带统计同一批行中为 true 的行数，不影响排序。")
    order: Literal["asc", "desc"] = "desc"
    limit: int = Field(10, ge=1, le=30, description="按结果排序后返回的组数上限")

    @model_validator(mode="after")
    def check_field(self):
        if (self.operation == "count") != (self.field is None):
            raise ValueError("count 只计行数，不传 field。其他操作必须指定 field。")
        return self


class ProfileArgs(Filtered):
    field: Name


class QueryArgs(Filtered):
    columns: list[Name] = Field(min_length=1, max_length=6, description="只返回指定的顶层标量列")
    limit: int = Field(5, ge=1, le=10)


def numeric(x):
    return type(x) is int or (type(x) is float and isfinite(x))


def scalar(x):
    return type(x) in (str, bool) or numeric(x)


def keyed(x):
    # Python 默认认为 True == 1，JSON 分组时要分开。
    return ("number" if numeric(x) else type(x).__name__, x)


def matches(row, condition):
    key, op, target = condition["field"], condition["op"], condition["value"]
    if op == "missing":
        return key not in row
    if key not in row:
        return False
    x = row[key]
    if op == "is_null":
        return x is None
    if op == "present":
        return x is not None
    if op in OPS:
        return numeric(x) and OPS[op](x, target)
    return scalar(x) and ((keyed(x) == keyed(target)) if op == "eq" else (keyed(x) != keyed(target)))


def select(rows, filters):
    for row in rows:
        if all(matches(row, condition) for condition in filters):
            yield row


class Metric:
    def __init__(self):
        self.rows = self.valid = self.total = 0
        self.true_count = self.boolean_rows = 0
        self.low = self.high = None
        self.unique = set()

    def add(self, op, value, flag=None):
        self.rows += 1
        if type(flag) is bool:
            self.boolean_rows += 1
            self.true_count += int(flag)
        if op == "count":
            self.total += 1
        elif op == "count_distinct" and scalar(value):
            self.unique.add(keyed(value))
        elif op == "count_true" and type(value) is bool:
            self.total += int(value)
        elif op in ("sum", "mean", "min", "max") and numeric(value):
            self.total += value
            self.low = value if self.low is None else min(self.low, value)
            self.high = value if self.high is None else max(self.high, value)
        else:
            return
        self.valid += 1

    def result(self, op):
        if op == "count_distinct":
            return len(self.unique)
        if op == "count":
            return self.total
        if not self.valid:
            return None
        if op == "mean":
            return self.total / self.valid
        if op == "min":
            return self.low
        if op == "max":
            return self.high
        return self.total


def aggregate(rows, operation, field, group_by, order, limit, filters, also_count_true):
    groups = {}
    overall = Metric()
    skipped = 0
    for row in select(rows, filters):
        value = row.get(field)
        flag = row.get(also_count_true)
        overall.add(operation, value, flag)
        if group_by is None:
            continue
        group = row.get(group_by)
        if not scalar(group) or (isinstance(group, str) and (not group.strip() or len(group) > 80)):
            skipped += 1
            continue
        key = keyed(group)
        if key not in groups:
            groups[key] = Metric()
        groups[key].add(operation, value, flag)

    result = dict(matched_rows=overall.rows, valid_rows=overall.valid,
                  overall=overall.result(operation))
    if also_count_true:
        result.update(true_count=overall.true_count, boolean_rows=overall.boolean_rows)
    if group_by is None:
        return result
    # 两次稳定排序保证指标相同时按组名升序，零有效值的组不参与排名。
    ranked = []
    for key, metric in sorted(groups.items()):
        value = metric.result(operation)
        if metric.valid:
            item = dict(group=key[1], value=value, valid_rows=metric.valid)
            if also_count_true:
                item.update(true_count=metric.true_count, boolean_rows=metric.boolean_rows)
            ranked.append(item)
    ranked.sort(key=lambda item: item["value"], reverse=order == "desc")
    return dict(**result, skipped_group_rows=skipped, group_count=len(groups),
                groups_without_values=len(groups) - len(ranked),
                truncated=len(ranked) > limit, groups=ranked[:limit])


def profile_column(rows, field, filters):
    types = Counter()
    missing = 0
    numbers = Metric()
    distinct = Metric()
    for row in select(rows, filters):
        if field not in row:
            missing += 1
            continue
        x = row[field]
        types["null" if x is None else type(x).__name__] += 1
        numbers.add("mean", x)
        distinct.add("count_distinct", x)
    return dict(matched_rows=missing + types.total(), missing=missing, types=dict(types),
                distinct_scalars=len(distinct.unique), numeric_rows=numbers.valid,
                minimum=numbers.low, maximum=numbers.high, mean=numbers.result("mean"))


def query_records(rows, columns, filters, limit):
    records = []
    count = 0
    omitted = 0
    for row in select(rows, filters):
        count += 1
        if count > limit:
            continue
        record = {}
        for col in columns:
            if col not in row:
                continue
            x = row[col]
            if (x is not None and not scalar(x)) or (isinstance(x, str) and len(x) > 160):
                omitted += 1
                continue
            record[col] = x
        records.append(record)
    return dict(matched_rows=count, records=records, truncated=count > limit, omitted_cells=omitted)
