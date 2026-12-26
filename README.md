# LabLens

在浏览器中与 Agent 对话，预览本地实验，查看模型和工具执行记录。

## 本地启动

在 LabLens 根目录执行以下命令。使用 Python 3.12 及以上版本、uv、Node.js 22.12 及以上版本和 npm。

```sh
uv sync --locked
npm --prefix web ci
npm --prefix web run build
uv run uvicorn server.app:app --host 127.0.0.1 --port 8787
```

打开 [LabLens](http://127.0.0.1:8787/)。前端构建完成后，再次启动只需执行最后一条命令。开发前端时另行执行 `npm --prefix web run dev`，Vite 会将 API 请求转发至本地 8787 端口。

服务端从项目根目录的 `.env` 读取 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`。客户端使用与 DeepSeek 兼容的流式 Chat Completions 接口。服务仅供本机单用户使用，使用一个 Uvicorn 工作进程维护运行中的会话。

## 使用

- 按 Enter 发送消息，Shift + Enter 换行，⌘ K 或 Ctrl K 搜索会话标题。
- 将实验文件放在 `data/` 目录。每行 JSON 需要 `task_id`、`success`、`tokens` 和 `latency` 四个字段，分别为非空字符串、布尔值、非负整数和非负秒数。
- 点击“选择实验”在本地查看统计值。选择文件并发送后，模型可以调用 `summarize_experiment` 获取选中文件的汇总。模型服务会收到用户消息、历史上下文、所选文件名和工具返回的汇总数据。模型调用可能产生费用。
- 点击回复下方的用量或工具记录，展开当轮的参数、结果、耗时及模型用量。实验数据中的 Token 统计属于被分析的实验。
- 点击停止会终止当前本地执行进程。模型服务已处理的部分仍可能计费。完整轮次和执行记录一起写入 `data/sessions.sqlite3`。中止或失败的轮次只在当前页面显示。

## 集成验证

在已完成前端构建的前提下，使用独立数据库启动测试服务。

```sh
mkdir -p .work
LABLENS_DB="$PWD/.work/client.sqlite3" uv run uvicorn server.app:app --host 127.0.0.1 --port 18787
```

在另一个终端运行 `uv run python tests/check_connections.py` 检查请求校验、会话互斥和断开连接。用已安装 Playwright 和 Chromium 的 Python 环境执行 `python3 tests/client_smoke.py` 检查浏览器交互。浏览器测试使用本地的 `data/experiment_b2.jsonl` 预览 5 条任务中的 3 条成功记录。在线测试向已配置的模型发送公开算术题。
