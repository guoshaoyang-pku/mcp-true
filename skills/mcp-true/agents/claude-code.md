+++
id = "claude-code"
name = "Claude Code (CLI / Desktop Code)"
aliases = ["cc", "claude"]
layer = "coding"
summary = "Claude Code 本机会话；可列出/读取/订阅历史，并向在线会话直接投递消息。"
best_for = "实现与测试"
skills_dir = "~/.claude/skills"
requires = ["读/订阅需要装有 claude-agent-sdk==0.2.189 的解释器：在 a2a.local.toml [vars] cc_python 配置"]

[detect]
env = ["CLAUDECODE"]
process = ['(^|/)claude$']

[ops.sessions]
usage = ""
cmd = ["claude", "agents", "--json"]
note = "在线会话：sessionId / pid / cwd / name / status(idle|busy)。历史会话用 cc_sessions.py list。"

[ops.send]
usage = "--to <session-uuid> < prompt"
cmd = ["{python}", "{scripts}/cc_send.py", "--session-id", "{to}", "--message-file", "/dev/stdin", "--json"]
stdin = true
note = "官方 ListAgents+SendMessage；成功需 status=sent 且有 msg_id。busy 时进入其跨会话 inbox。"

[ops.new]
usage = "--cwd <abs dir> [--model M] [--var permission_mode=acceptEdits] < task"
cmd = ["claude", "-p", "--output-format", "json", ["--model", "{model}"], ["--permission-mode", "{permission_mode}"]]
cwd = "{cwd}"
stdin = true
note = "无头一次性回合（会话会保存，可在 Desktop/CLI 续聊）。不要用它冒充已存在的会话。"

[ops.read]
usage = "--to <session-id> [--var page_offset=0]"
cmd = ["{cc_python}", "{scripts}/cc_sessions.py", "read", "{to}", "--offset", "{page_offset=0}"]
+++

## 接收方须知

- 身份：`claude agents --json` 的 `sessionId`（在线）或 `cc_sessions.py list` 的 ID（含 Desktop `local_UUID` ↔ 原生 UUID 映射）。标题相同不算同一会话。
- `send` 只投递纯文本，不执行斜杠命令、不绕过权限、不抢焦点、不改草稿。busy 时在跨会话边界处理。
- 订阅回复：`{cc_python} scripts/cc_sessions.py subscribe <ID>` → `poll <SUB> --after <cursor> --timeout 30`；游标只按成功返回的 `next_after` 前进。
- 回复里的 `end_turn` 只是观察，开发是否完成要看代码、测试和产物。磁盘历史可能滞后于 UI。
- 详细：`references/claude-code.md`。

## 作为发起方

- 本机 CC 的 `ANTHROPIC_API_KEY` 等环境会让 claude.ai 连接器失效；这不影响 a2a 的 shell 通道。
- CC 内向另一 CC 会话，可直接用原生 `ListAgents` / `SendMessage`；跨产品走 `a2a`。
- CC 未挂载 neon MCP 时，经 `a2a` 走网关 CLI 即可（见 `verdent.md`）。
- 对已存在的 Codex 聊天用 `a2a send codex`（默认 Steer），不要用 `codex exec resume` 冒充。
