# Gemini 网页与 AI Studio：如何派单

先用 `a2a show gemini` 或 `a2a show aistudio` 看当前机器实际支持的入口。两个 provider 独立：Gemini 保留现有默认；仅在任务明确选 AI Studio 时用 `aistudio`。不改变其他 provider 的路由、权限或回执。

## 目前支持哪些

公开仓库的共享注册见 [生成清单](../agents/INDEX.md)；本机覆盖、安装状态和调用者范围，以 `a2a list` 为准。注册不代表 worker 在线或有权限。

| 入口 | 公开注册的操作 |
| --- | --- |
| Antigravity、Codex | `new`、`send`、`status` |
| ChatGPT、Dot | `new`、`send`、`status`、`read` |
| Claude Code、Lor | `new`、`send`、`read`、`sessions` |
| Gemini | `new`、`send`、`status`（共享配置走网页 worker） |
| Verdent | `new`、`status`、`sessions`（需项目 worker 领单） |
| AI Studio | 可选 macOS Chrome 路由：`new`、`send`、`status`、`read` |

## Gemini：使用当前安装提供的入口

公开共享配置使用 `a2a new gemini --request-id ID < prompt.md` 和 `a2a status gemini --request-id ID`；详细参数先看 [Gemini agent](../agents/gemini.md)。以下是启用了本机直连扩展时的额外用法：

- 纯研究：`a2a new gemini --request-id ID --var connector=none < prompt.md`。
- 开发：`a2a new gemini --request-id ID < prompt.md`。优先网页「任务」，每条需要本机操作的消息都要实际选中 Desktop Commander Remote MCP。看见连接器标签才算挂接，输入 @ 文字或插件链接不算。开发优先 Neon，深审和文案可选 Carbon；以网页显示的型号为准，不凭 CLI 假定。
- 查进度：`a2a status gemini --request-id ID --wait 0`。先约好工作路径、写入边界和验收命令；派单方读回产物，不让 Gemini 为报告额外开终端或跨应用发送。有审批就报告阻塞，其他任务继续，不重发。

## AI Studio：显式启用的网页路由，不替换现有线路

- 在 macOS 上，使用已登录 Ultra 的默认 Chrome，浏览器需允许来自 Apple Events 的 JavaScript；确认网页没有选择 API Key。通用新任务默认 Neon + Extra High；型号或档位未核实就不提交。不要加付费 Key 或收费 fallback。
- `a2a new aistudio --request-id ID < prompt.md` 只生成本机草稿。显式 `--var run=manual` 可准备网页草稿，网页提交仍需人工点 Run；它不是无人值守工作流。
- 显式加 `--var run=subscription` 才自动提交。加 `--var tools=development` 可开启 Code execution、Google Search、URL context；它们都是云端工具。续聊用 `send --to <保存的URL> --var source=<已完成请求ID>`，并给续问新的请求 ID。
- Neon + Extra High 开发配置已实测新开、续聊并完整读回。隐藏标签不一定渲染正文；已发未读时保留原标签，等 `completed` 后才可关页。不会因读回失败自动重发或切付费，也不会主动把 Chrome 拉到前台。
- `a2a status aistudio --request-id ID` 查状态，`a2a read aistudio --request-id ID` 读该请求结果。只看到消息出现算送达，不算生成成功；`provider_rejected` 应停下，不自动试付费。产物必须按原 ID 独立验收。

## 只有需要文件时再看这里

单独安装与配置的 AI Studio Chrome 扩展可接本机文件服务器 `studio-files`；仅有获准路径的 `read_text`、`write_text`，不是 Desktop Commander 或终端。授权逐任务、限文件名和期限，写入只创建新文件。Google 云端 Code execution、Search grounding、URL context 与本机 MCP 无关；用到时独立核实订阅与费用，不作为默认必开。

本次网页收发组件不包含本机执行器；Code execution 不是终端。扩展 Project memory 留空，不持久记忆项目或授权。任务正文只带本次所需上下文；真实代码、私有文件和凭据不得作为连通测试。新路线先用合成输入，按原请求 ID 验证浏览器回复和输出哈希，验过再替换特定 provider 的提交实现；不重启或改写其他入口。
