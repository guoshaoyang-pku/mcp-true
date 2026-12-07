+++
id = "chatgpt"
name = "ChatGPT Chat / Pro (web)"
aliases = ["chat", "gpt", "pro"]
layer = "research"
summary = "用户自己 Chrome 里已登录的 ChatGPT 对话；mcp-true 在隐藏窗口里后台投递和读取，可配 RDC 直接写代码。"
best_for = "研究、长推理（Pro）；配 RDC 时可直接编码以节省 Codex 额度"

requires = ["默认浏览器是 Google Chrome，并开启 View › Developer › Allow JavaScript from Apple Events", "Chrome 已登录 ChatGPT"]

[ops.new]
usage = "--request-id ID [--var clear_draft='草稿开头'] < prompt"
cmd = ["{python}", "{scripts}/chatgpt_web.py", "new", "--kind", "chat", "--request-id", "{request_id}", ["--clear-foreign-draft", "{clear_draft}"]]
stdin = true
note = "在 mcp-true 专用的隐藏 Chrome 窗口里操作（用户自己的 Chrome 和登录），不抢前台、不动用户的窗口和标签。"

[ops.send]
usage = "--to <对话 URL> --request-id NEW_ID < prompt"
cmd = ["{python}", "{scripts}/chatgpt_web.py", "send", "--kind", "chat", "--url", "{to}", "--request-id", "{request_id}", ["--clear-foreign-draft", "{clear_draft}"]]
stdin = true

[ops.status]
usage = "--request-id ID [--wait 60]"
cmd = ["{python}", "{scripts}/chatgpt_web.py", "status", "--request-id", "{request_id}", "--wait", "{wait=60}"]
note = "delivered = 消息已出现在对话里（带原生消息 ID）；completed = 已有完整回复。"

[ops.read]
usage = "--to <对话 URL>"
cmd = ["{python}", "{scripts}/chatgpt_web.py", "read", "--url", "{to}"]
+++

## 接收方须知

- **通道**：`scripts/chatgpt_web.py` 使用用户自己的默认 Chrome 和已登录账号，但只在 mcp-true 专用的隐藏窗口（`visible=false`）里开标签。不弹窗、不切换用户的窗口或标签，也不占用前台。窗口 ID 记在 `~/.local/share/mcp-true/web/window.json`。
- **草稿（系统性处理）**：
  - 每条消息以 `⟦a2a:<request_id>⟧` 开头，输入和发送在同一次调用里完成。
  - 点了发送没有成功时，会立即把自己输入的文字删掉，不留下草稿去挡后来的发送方。
  - 输入框里若是带 `⟦a2a:…⟧` 的残留，说明是 mcp-true 自己留下的，会自动清除。
  - 不带标记的草稿可能是用户的，一律不碰，返回 blocked。确认是其他 agent 的残留后，才用 `--var clear_draft='<草稿开头>'` 清除，清除前会先备份到 `~/.local/share/mcp-true/web/`。
- **回执**：`delivered` = 带标记的消息已出现在对话里，附原生消息 ID；`completed` = 回复已经完整，附回复正文和页面显示的模型。中途中断的发送，用 `status` 按原 ID 从对话记录核对，不要重发。
- 指定 Pro 时，以 `status` 返回的 `model`（页面上的模型选择器，例如 `6 Pro`）为准；账号订阅或模型自报都不算证据。
- 正在生成的对话不会被插入消息，返回 blocked；登录或验证页面也不处理，留给用户。
- 完整导出用官方 Data Export + `scripts/export_chatgpt_thread.py` 选定精确会话 ID（见 `references/setup.md`）。
- 旧 neon 网页 worker（专用 Chrome profile）已停用，不要再用 `head.py submit chat`。

## 作为发起方

- 经 Remote Desktop Commander 在本机运行 a2a 时，进程看不出你是谁，命令前加 `--from chatgpt`，例如 `a2a --from chatgpt ack --request-id …`。

- 在带 Remote Desktop Commander 的 ChatGPT 对话里：选定目标主机，用其进程工具运行 `python3 ~/.agents/skills/mcp-true/scripts/a2a.py --from chatgpt list`，后续同一对话内 `a2a … status` 追结果。
- 用户为省 Codex 额度而选这条路线时，直接经 RDC 编码，不再转派给 Codex/Work。
- 每个并行 Chat worker 需要自己的对话、RDC 连接、隔离工作区和任务/回执 ID；12 路并发是目标而非已验证容量。
