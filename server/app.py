import asyncio
import json
import sys
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import anyio
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sse_starlette import EventSourceResponse, JSONServerSentEvent
from starlette.middleware.trustedhost import TrustedHostMiddleware

from core import session
from core.llm import model, client
from tools.analysis import DATA_DIR, summarize_experiment

ROOT = Path(__file__).resolve().parents[1]


@asynccontextmanager
async def lifespan(app: FastAPI):
    session.initialize()
    yield


app = FastAPI(title="LabLens", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"])


@app.middleware("http")
async def local_api(request: Request, call_next):
    if request.url.path.startswith("/api/"):
        if request.headers.get("x-lablens") != "1":
            return JSONResponse({"detail": "请从本地客户端访问"}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


class Title(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=1, max_length=100)


class Prompt(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    message: str = Field(min_length=1, max_length=32000)
    file: str | None = None


@dataclass
class Run:
    process: asyncio.subprocess.Process | None = None
    stopped: bool = False

    def stop(self):
        self.stopped = True
        if self.process and self.process.returncode is None:
            with suppress(ProcessLookupError):
                self.process.kill()


active: dict[str, Run] = {}


def require_session(sid: str):
    if not session.exists(sid):
        raise HTTPException(404, "会话已删除")


def files():
    return sorted(p.name for p in DATA_DIR.glob("*.jsonl") if p.is_file() and not p.is_symlink())


@app.get("/api/workspace")
async def workspace():
    return dict(model=model, provider=client.base_url.host, files=files(), sessions=session.sessions())


@app.get("/api/preview")
def preview(file: str):
    if file not in files():
        raise HTTPException(404, "找不到实验文件")
    try:
        return summarize_experiment(file)
    except ValueError as exc:
        raise HTTPException(422, "实验文件为空，或记录格式不符合要求") from exc


@app.post("/api/sessions", status_code=201)
async def create(body: Title):
    sid = uuid4().hex
    session.set_title(sid, body.title, create=True)
    return {"id": sid, "title": body.title}


@app.get("/api/sessions/{sid}")
async def get_session(sid: str):
    require_session(sid)
    return session.transcripts(sid)


@app.patch("/api/sessions/{sid}")
async def rename(sid: str, body: Title):
    require_session(sid)
    session.set_title(sid, body.title)
    return {"id": sid, "title": body.title}


@app.delete("/api/sessions/{sid}")
async def remove(sid: str):
    require_session(sid)
    if sid in active:
        raise HTTPException(409, "请先停止当前运行")
    session.delete_session(sid)
    return {"id": sid}


@app.post("/api/sessions/{sid}/stop")
async def stop(sid: str):
    if sid not in active:
        raise HTTPException(409, "当前运行已经结束")
    active[sid].stop()
    return {"stopping": True}


async def reserve(sid: str, body: Prompt):
    require_session(sid)
    if sid in active:
        raise HTTPException(409, "此会话正在运行，请等待当前回复完成")
    if body.file is not None and body.file not in files():
        raise HTTPException(404, "找不到选中的实验文件")
    active[sid] = run = Run()
    try:
        yield body, run
    finally:
        # 浏览器可能在服务端发出第一个事件之前就已断开连接。
        if active.get(sid) is run:
            run.stop()
            del active[sid]
            with anyio.CancelScope(shield=True):
                if run.process:
                    await run.process.communicate()


async def events(sid: str, body: Prompt, run: Run):
    trace = []
    turn = None
    with anyio.CancelScope(shield=True):
        process = run.process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "server.worker", cwd=ROOT,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            limit=8 * 1024 * 1024,
        )
    if run.stopped:
        run.stop()
    else:
        process.stdin.write(json.dumps({"sid": sid, **body.model_dump()}).encode())
        process.stdin.close()
    yield JSONServerSentEvent(data={"event": "started"})
    async for line in process.stdout:
        if run.stopped:
            continue
        item = json.loads(line)
        if item["event"] == "completed":
            turn = item["messages"]
            continue
        if item["event"] != "delta":
            trace.append(item)
        yield JSONServerSentEvent(data=item)

    code = await process.wait()
    if run.stopped:
        result = {"event": "stopped"}
    elif code or turn is None:
        result = {"event": "failed"}
    else:
        turn_id = session.save_turn(sid, turn, events=trace, model=model)
        result = {"event": "result", "id": turn_id, "answer": turn[-1].get("content") or ""}
    del active[sid]
    yield JSONServerSentEvent(data=result)


@app.post("/api/sessions/{sid}/run")
async def start(sid: str, slot: tuple[Prompt, Run] = Depends(reserve)):
    body, run = slot
    return EventSourceResponse(events(sid, body, run), ping=10, send_timeout=30)


app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True, check_dir=False))
