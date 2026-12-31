<p align="center">
  <img src="web/public/lens.svg" width="72" height="72" alt="LabLens" />
</p>
<h1 align="center">LabLens</h1>
<p align="center">用自然语言分析本地实验日志，逐步查看模型如何选择工具、查询数据并生成回答。</p>

![LabLens 工作台，左侧为会话列表，中间为重试分布查询及分组表格，右侧为执行详情](docs/images/workspace.jpg)

*界面演示使用合成日志和模拟模型回复，分组计数由本地工具计算。图中的模型用量为演示数据。*

## 工作原理

- **工具调用**　自研 ReAct 执行循环。模型选择工具并生成参数，Pydantic 校验参数，Python 完成筛选与统计。工具返回结构化错误时，模型可以修正参数再试。
- **多轮对话**　按用户轮次截取历史，保留最近一轮的完整内容，遮蔽较早轮次中过长的成功工具结果。SQLite 保存完整对话及执行记录。
- **执行追踪**　FastAPI 通过 SSE 推送独立 Worker 的执行事件。点击工具名查看参数与结果，打开执行详情查看模型用量、耗时和上下文裁剪情况。
- **策略评测**　通过多轮问答检查回答是否正确，也可以离线回放已有的 LabLens 会话和 τ²-bench Retail 轨迹，比较不同策略下的上下文长度。

## 本地启动

在项目根目录创建 `.env`，填写模型服务提供的配置。请将密钥保留在本机。

```dotenv
LLM_API_KEY=your-api-key
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=your-model-name
```

在 LabLens 根目录执行以下命令。使用 Python 3.12 及以上版本、uv、Node.js 22.12 及以上版本和 npm。

```sh
uv sync --locked
npm --prefix web ci
npm --prefix web run build
uv run uvicorn server.app:app --host 127.0.0.1 --port 8787
```

打开 [LabLens](http://127.0.0.1:8787/)。前端构建完成后，再次启动只需执行最后一条命令。开发前端时另行执行 `npm --prefix web run dev`，Vite 会将 API 请求转发至本地 8787 端口。

客户端使用与 DeepSeek 兼容的流式 Chat Completions 接口。服务仅供本机单用户使用，使用一个 Uvicorn 工作进程维护运行中的会话。

## 试用截图中的查询

将[合成日志](examples/demo_events.jsonl)复制到本地数据目录，再在网页中点击「选择实验」，选中 `demo_events.jsonl`。

```sh
mkdir -p data
cp -n examples/demo_events.jsonl data/
```

> 每一行代表一次尝试，attempt 从 1 开始。哪些环节的重试最多？按重试次数排序，列出各环节的占比。

点击回复中的 `aggregate`，检查是否按 `attempt > 1` 筛选、按 `stage` 分组计数。实际模型可能采用不同的调用顺序和回答格式。发送问题会调用配置的模型服务，可能产生费用。

## 使用

- 按 Enter 发送消息，Shift + Enter 换行，⌘ K 或 Ctrl K 搜索会话标题。
- 将 UTF-8 的 `*.jsonl` 放入 `data/`，每个非空行应为 JSON 对象。最多 100 个顶层字段，字段名最长 100 字符。每轮只能操作本轮选择的一个文件。
- 预览在本地计算。发送后模型服务会收到问题、会话历史、文件名和工具返回值。即使未开启明细，分组键也可能包含标识符或文本原值。请先脱敏。开启明细后，本轮可以读取指定列，结果仍会写入会话历史。模型调用可能产生费用。
- 点击回复下方的用量或工具记录，展开当轮的参数、结果、耗时及模型用量。实验数据中的 Token 统计属于被分析的实验。
- 点击停止会终止当前本地执行进程。模型服务已处理的部分仍可能计费。完整轮次和执行记录一起写入 `data/sessions.sqlite3`。中止或失败的轮次不写入对话历史。运行失败时，服务在 `logs/failed_runs.jsonl` 写入步骤、工具名、错误类型等诊断元数据，不记录参数、问题或工具结果。
- 网页端最多进行 5 轮可使用工具的模型调用。若第 5 轮仍在查询，再调用一次模型，只汇总已有结果。连续第 3 次请求同名同参工具会提前中止。

## 工具与口径

| 工具 | 用途 |
| --- | --- |
| `inspect_schema` | 查看行数、顶层字段类型与缺失情况 |
| `profile_column` | 查看筛选后某列的类型、缺失、去重数及数值范围与均值 |
| `aggregate` | 计数、去重、布尔真值计数、求和、均值、极值，可按一列分组排序，最多返回 30 组 |
| `query_records` | 仅预览时勾选后可用，按文件顺序返回最多 10 行、6 列，省略嵌套值与超长字符串 |
| `summarize_experiment` | 全部行符合 task_id、success、tokens、latency 模式时启用，每行按一次任务记录统计 |

筛选条件以 AND 组合，最多 8 个。`missing` 表示键不存在，`is_null` 表示显式空值，`present` 表示存在且非空值。数字运算排除布尔值和数字字符串。分组忽略空白、超过 80 字符的字符串、空值和嵌套值，整体统计仍包含符合筛选条件的行。`group_count` 在截取排名前计算。若需同时统计同一组内某布尔列为真的行数，可指定 `also_count_true`。工具不推断业务口径，例如尝试序号的起点。

可用匿名数据验证两个不同问题。

- 对事件日志，只统计 event 等于 node_attempt 且 attempt_idx 大于 1 的行。按 task_id 统计行数，取前五名，同时统计各组 retry_exhausted 为真的行数。
- 对标准实验，按 success 分组计算 tokens 的平均值和有效记录数。

运行 `uv run python -m unittest discover` 执行离线测试。没有本地 VeriMAP 日志时会跳过两项依赖该文件的测试。若本地存在 `data/verimap_stage0_demo.jsonl`，测试会复制到临时目录并改名，用模拟模型调用 Worker，将结果和独立 SQLite 查询进行交叉检查。该检查不衡量真实模型选用工具的能力。

## 集成验证

在已完成前端构建的前提下，使用独立数据库启动测试服务。下面的命令会复制浏览器测试所需的合成样例，保留已有的同名文件。

```sh
mkdir -p .work data
cp -n examples/experiment_b2.jsonl data/
LABLENS_DB="$PWD/.work/client.sqlite3" uv run uvicorn server.app:app --host 127.0.0.1 --port 18787
```

在另一个终端运行 `uv run python tests/check_connections.py` 检查请求校验、会话互斥和断开连接。用已安装 Playwright 和 Chromium 的 Python 环境执行 `python3 tests/client_smoke.py` 检查浏览器交互。浏览器测试使用本地的 `data/experiment_b2.jsonl` 预览 5 条任务中的 3 条成功记录。在线测试向已配置的模型发送公开算术题。

## 上下文策略评测

在 LabLens 根目录运行。需要本地 data/verimap_stage0_demo.jsonl（未随仓库发布）。默认模式只核对标准答案并用固定查询轨迹统计历史消息正文字数。在线模式使用 .env 配置的模型，会提交问题、历史、工具定义及查询统计结果并产生 API 费用。仅在允许传输这些数据时运行。使用 SOCKS 代理的环境还需要安装 socksio。

```sh
uv run python eval_context.py
uv run python eval_context.py --online
```

每组独立运行 3 个会话，每个会话 10 题，分别覆盖单项计数、分组追问和跨轮指代。组间共享题目，组内沿用各自生成的历史。标准答案由 Python 独立逐行计数，并与 aggregate 结果交叉核对。只接受去除首尾空白后与标准整数完全一致的回复，UNKNOWN 计未答对。结果按题写入 logs/eval-*/，不写入用户会话。模型请求异常会中止评测，未完成的目录不作为完整结果。

## 导入执行轨迹并离线回放

在项目根目录运行。默认不联网，不重跑历史工具。支持 LabLens 的 SQLite 会话（只读）、单个 JSON 消息数组、含 messages 的对象、τ²-bench Retail 的 simulations[].messages。请按来源分文件提供，原始数据无需复制进项目。

```sh
uv run python -m evaluation.replay data/sessions.sqlite3
uv run python -m evaluation.replay ../tau2-bench/data/tau2/results/final/*retail*json
```

### 为新字段名生成映射

内置规则支持 LabLens 与 τ²-bench Retail。测试其他字段名可使用仓库中的合成样例。第一次加 `--llm`，第二次不加即可离线复用。

```sh
uv run python -m evaluation.replay --llm examples/renamed_trace.json
uv run python -m evaluation.replay examples/renamed_trace.json
```

- 默认先查本地缓存，再使用内置规则。显式指定 `--llm` 时，缓存未命中或失效会调用 .env 指定的模型，可能产生费用。只发送前 256 条消息的字段名、类型和必要的校验提示，不发送消息正文、参数值或工具结果。字段名本身也可能敏感，使用前请核对。使用 SOCKS 代理时需要 socksio。
- 模型只选择字段，程序不会执行生成的代码。名称可变，角色值仍需为 system、user、assistant、tool。支持调用对象中的直接字段或 function 子字段。状态限布尔型 error、failed、is_error、success、ok，或正文 JSON 中的 success。没有明确成功状态或工具 ID 不匹配时拒绝转换。映射不推断字段的业务含义。
- 首次规则校验失败时允许模型修正一次。全部轨迹验证通过才按字段结构写入 `.work/trace-rules/`，可用 `--cache` 指定其他目录。命中缓存也会校验全部消息。输出中的 builtin、generated 和 cache 分别表示内置、生成和复用。结构相同但语义变化时需人工复核规则。
- 每个 user 之后的 assistant 决策点，对已完成历史应用全量、最近五轮、长工具结果遮蔽及两者组合。开场白、当前轮保留，遮蔽策略始终保留最近一个完整历史轮次。仅在终端统计累计正文字符数和遮蔽次数，不计工具定义、调用参数或协议开销。固定轨迹回放不能衡量压缩后的真实模型正确率或 API 费用。
