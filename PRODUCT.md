# LabLens

## Platform
本地浏览器中的中文 Agent 工作台，桌面与移动端均可使用。

## Stack
React、TypeScript、Vite、Tailwind CSS、FastAPI、SQLite 和 SSE。

## Users
开发和学习 Agent 的使用者，负责核查实验结果、调试工具调用及演示执行过程。

## Product Purpose
在对话中分析实验文件，依据当次模型和工具的调用记录核实答案。

## Operating Context
用户在本地运行服务，使用已配置的模型，连续阅读和调试多个轮次。

## Capabilities and Constraints
保留已有 Python Agent 与完整轮次存储。模型配置限于服务端。区分实验的 Token 和本轮模型调用的 Token。

## Brand Commitments
中文极简界面，保留代码原名。会话栏可以折叠，执行详情按需展开。

## Evidence on Hand
已有 summarize_experiment 工具、JSONL 实验记录、SQLite 会话和事件回调。

## Product Principles
在消息附近展示执行状态。工具的参数、结果和耗时可追溯。没有统计值时明确标注。

## Accessibility & Inclusion
键盘操作、可见焦点、减少动态效果、浅色与深色主题、可换行的长文本。
