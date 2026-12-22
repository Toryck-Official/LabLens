from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class ExperimentArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(description="data 目录下的 JSONL 文件名")


class Record(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    task_id: str = Field(min_length=1)
    success: bool
    tokens: int = Field(ge=0)
    latency: float = Field(ge=0)


def _path(filename: str) -> Path:
    path = DATA_DIR / filename
    if (Path(filename).name != filename or path.suffix != ".jsonl"
            or path.is_symlink() or not path.is_file()):
        raise ValueError("请指定 data 目录下存在的 JSONL 文件")
    return path


def load_experiment(filename: str) -> list[dict]:
    with _path(filename).open(encoding="utf-8") as stream:
        return [Record.model_validate_json(line).model_dump()
                for line in stream if line.strip()]


def summarize_experiment(filename: str) -> dict:
    records = load_experiment(filename)
    n = len(records)
    if not n:
        raise ValueError("实验文件为空")
    successes = sum(row["success"] for row in records)
    tokens = sum(row["tokens"] for row in records)
    return dict(total_tasks=n, successful_tasks=successes,
                success_rate=successes / n, total_tokens=tokens,
                avg_tokens=round(tokens / n, 2),
                avg_latency=round(sum(r["latency"] for r in records) / n, 2))


def register_analysis(registry):
    registry.register("summarize_experiment", summarize_experiment,
                      "统计指定实验的任务数、成功率、Token 和耗时。", ExperimentArgs)
