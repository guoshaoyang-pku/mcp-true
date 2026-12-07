+++
id = "codex"
name = "Codex (Desktop / CLI)"
aliases = ["cx", "openai-codex"]
layer = "coding"
summary = "OpenAI Codex 桌面聊天与 CLI；已有聊天可直接 Send/Steer，可在指定项目下开新聊天。"
best_for = "高强度/紧急编码、诊断、评审"
skills_dir = "~/.codex/skills"

[detect]
env = ["CODEX_SESSION_ID"]
self_id_env = ["CODEX_SESSION_ID"]
process = ['(^|/)codex$', 'CodexCLI']

[ops.send]
usage = "--to <desktop-thread-uuid> --request-id ID < prompt"
cmd = ["{python}", "{scripts}/codex_send.py", "--desktop", "--thread", "{to}", "--request-id", "{request_id}", "--json"]
stdin = true
note = "空闲=Send，运行中=Steer（turn/steer）。回执 delivered 带原生 message/turn ID。"

[ops.new]
usage = "--project <abs project root> --request-id ID [--cwd DIR] [--model gpt-6.2-sol] [--sandbox workspace-write] [--title T] < task"
cmd = ["{python}", "{scripts}/codex_project_run.py", "start", "--project", "{project}", "--request-id", "{request_id}", "--model", "{model=gpt-6.2-astra}", "--sandbox", "{sandbox=read-only}", ["--cwd", "{cwd}"], ["--title", "{title}"]]
stdin = true
note = "开持久的项目聊天并跑首轮；返回聊天链接、首轮 ID、项目列表核验。"

[ops.status]
usage = "--request-id ID"
cmd = ["{python}", "{scripts}/codex_project_run.py", "status", "--request-id", "{request_id}"]
+++

## 接收方须知

- 身份：桌面顶层聊天 UUID。重用指名聊天；无指名时在项目下 `new`。
- 模型：派单方选。默认 `gpt-6.2-astra`；明确以大量实现/重构为主时 `--model gpt-6.2-sol`。重试保持原模型；Steer 不改模型。
- **无锁，直接 Steer**：空闲用 Send，运行中用 Steer。只有用户明确要求延后才 Queue（`codex_send.py --defer` / `codex queue`）。显示在 Queue 里或网关返回 `queued` 都不算送达。
- `codex exec` / `exec resume` 只开独立 CLI 回合，不能 Steer 正在运行的桌面回合；缺少 `turn/steer` 通道时如实报告。
- 委派时给目标、约束和现有工作目录，让 Codex 自己实现；worktree/分支/PR 仅在明确要求时创建。
- 送达凭据：目标历史中的消息 ID 与 turn ID。不确定时用同一 request_id、同一原文查回执，不换 ID 重发。
- 后台批量或跨机作业也可以走 mcp-true 网关：除 `a2a` 外，可直接调用网关 CLI `head.py submit codex <ID> --cwd <abs> --host <host>`，见 `verdent.md` 的同一通道。
- 深入资料：`references/providers.md#codex`。

## 作为发起方

- Codex Desktop 内开项目聊天优先用自带的 `list_projects` + `create_thread`；其余跨 agent 调用统一走 `a2a`（shell 可用时）。
- MCP `mcp-true` 会把 request_id 哈希成 `codex-m5-…`；用 MCP 提交的作业必须用 MCP `subagent_result` 收，不要用 `head.py result` 原 ID 查。
- Codex 沙箱若为 read-only/网络禁用，`a2a send lor`、`cc_send.py` 等需要网络或本地 socket 的通道可能失败；遇到权限错误如实报告，不要绕过。
- 不要对自己所在的聊天 `a2a send codex --to <自己>`（自我派单）。
