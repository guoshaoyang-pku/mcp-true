+++
id = "antigravity"
name = "Antigravity (agy)"
aliases = ["agy", "gemini-ide"]
layer = "conversation"
summary = "Google Antigravity App 对话；外部经工作区 PreInvocation hook 的 inbox 投递。"
best_for = "长期项目管理、对话层协调"
skills_dir = "~/.gemini/config/skills"
requires = ["目标工作区 .agents/hooks.json 已启用 mcp-true-inbox hook（见 references/providers.md）"]

[detect]
env = ["ANTIGRAVITY_CONVERSATION_ID"]
process = ['Antigravity', '(^|/)language_server$', '(^|/)agy$']

[ops.send]
usage = "--to <conversation-uuid> --request-id ID < prompt"
cmd = ["{python}", "{scripts}/agy_inbox.py", "send", "--conversation-id", "{to}", "--request-id", "{request_id}"]
stdin = true
note = "只是本地排入 inbox；对方下一次模型调用时才拾取，不会唤醒空闲对话。"

[ops.new]
usage = "--cwd <abs dir> [--model M] [--var mode=accept-edits|auto|plan] < task"
cmd = ["agy", "--output-format", "json", ["--model", "{model}"], ["--mode", "{mode}"], "-p"]
cwd = "{cwd}"
stdin = true
prompt_as_arg = true
note = "无头 CLI 新对话，跑完一轮返回（CLI 会话与 GUI 会话分属不同存储）。"

[ops.status]
usage = "--to <conversation-uuid> --request-id ID"
cmd = ["{python}", "{scripts}/agy_inbox.py", "status", "--conversation-id", "{to}", "--request-id", "{request_id}", "--verify-transcript"]
note = "送达 = 带标记的消息出现在目标 transcript；确认 = 之后有匹配的 agent 回复。"
+++

## 接收方须知

- 身份：GUI 对话 UUID（`/c/<uuid>`）。标题匹配不算。
- inbox 的局限：空闲对话不会被唤醒；需要立即送达时只能经授权的桌面无障碍操作（见 `references/providers.md#existing-antigravity-gui-conversations`），且须用户允许操作其屏幕。
- **无头 CLI 权限**：`agy -p` 不能交互审批，命令会被自动拒绝。要在 `~/.gemini/antigravity-cli/settings.json` 的 `permissions.allow` 里放行 `command(a2a)`（以及 `~/.local/bin/a2a` 等写法），无头对话才能执行 `a2a ack` 和 `a2a send`。白名单按命令前缀匹配，所以要用 `--message` 传正文，不要用管道。
- 冷读历史：`<appDataDir>/brain/<conversation-id>/.system_generated/logs/transcript.jsonl`。
- 已被 hook 认领但 transcript 无回执时，先核对原请求，不再发。

## 作为发起方

- 同一运行时内的 AGY 对话之间用原生 `send_message(Recipient="<conversation-id>", Message="...")`，并等对方 ACK。
- 跨产品走 `a2a`；AGY 的 skill 副本是 `~/.gemini/config/skills/mcp-true`（指向同一目录的符号链接）。
- AGY 可作为 MCP 客户端加载本地 stdio 服务器；握手成功只证明注册，不证明任何 Gemini 回合已运行。
