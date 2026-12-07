+++
id = "dot"
name = "Dot (ChatGPT)"
layer = "conversation"
summary = "ChatGPT Dot（账号共享主线程）；mcp-true 在你现有 Chrome 窗口的后台标签里投递和读取，Dot 可经 RDC 在本机执行命令。"
best_for = "个人事务与跨项目跟进"

requires = ["默认浏览器是 Google Chrome，并开启 View › Developer › Allow JavaScript from Apple Events", "Chrome 已登录 ChatGPT"]

[ops.new]
usage = "--request-id ID [--var clear_draft='草稿开头'] < prompt（Dot 的 new 即发到共享主线程）"
cmd = ["{python}", "{scripts}/chatgpt_web.py", "new", "--kind", "dot", "--request-id", "{request_id}", ["--clear-foreign-draft", "{clear_draft}"]]
stdin = true
note = "在用户现有 Chrome 窗口里开后台标签操作（用户自己的 Chrome 和登录），从不新建窗口。"

[ops.send]
usage = "--to <对话 URL> --request-id NEW_ID < prompt"
cmd = ["{python}", "{scripts}/chatgpt_web.py", "send", "--kind", "dot", "--url", "{to}", "--request-id", "{request_id}", ["--clear-foreign-draft", "{clear_draft}"]]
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

- **通道**：`scripts/chatgpt_web.py` 使用用户自己的默认 Chrome 和登录，在用户已有的一个普通窗口里开后台标签（只用自己开的标签，记在 `~/.local/share/mcp-true/web/tabs.json`），从不新建窗口。新建窗口会继承全屏，变成一个黑屏的 Space。
- **抢占**：读取和 Dot 投递全程在后台完成。Chat 发送需要页面渲染，会把那个标签切到前面约 3 秒（窗口被挡住时再短暂激活 Chrome），然后恢复原来的标签和前台应用。
- **草稿（系统性处理）**：
  - 每条消息以 `⟦a2a:<request_id>⟧` 开头，输入和发送在同一次调用里完成。
  - 点了发送没有成功时，会立即把自己输入的文字删掉，不留下草稿去挡后来的发送方。
  - 输入框里若是带 `⟦a2a:…⟧` 的残留，说明是 mcp-true 自己留下的，会自动清除。
  - 不带标记的草稿可能是用户的，一律不碰，返回 blocked。确认是其他 agent 的残留后，才用 `--var clear_draft='<草稿开头>'` 清除，清除前会先备份到 `~/.local/share/mcp-true/web/`。
- **回执**：`delivered` = 带标记的消息已出现在对话里，附原生消息 ID；`completed` = 回复已经完整，附回复正文和页面显示的模型。中途中断的发送，用 `status` 按原 ID 从对话记录核对，不要重发。
- 指定 Pro 时，以 `status` 返回的 `model`（页面上的模型选择器，例如 `6 Pro`）为准；账号订阅或模型自报都不算证据。
- 正在生成的对话不会被插入消息，返回 blocked；登录或验证页面也不处理，留给用户。
- Dot 的 `new` 发到账号共享的主线程；Dot 另开的任务按它返回的链接验收。Dot 可以只执行请求、不回文字，这时以 `a2a acks` 里的回执为准。
- 旧 neon 网页 worker（专用 Chrome profile）已停用，不要再用 `head.py submit dot`。

## 作为发起方

- 经 Remote Desktop Commander 在本机运行 a2a 时，进程看不出你是谁，命令前加 `--from dot`，例如 `a2a --from dot ack --request-id …`。

- 启用 RDC 的 Dot 可在目标主机上运行 `python3 ~/.agents/skills/mcp-true/scripts/a2a.py --from dot list` 进入同一套调用方式。
- Dot 自己没有被外部直接投递的官方会话 API；对外承诺回复路径时写明 `a2a send <agent> --to …`。
