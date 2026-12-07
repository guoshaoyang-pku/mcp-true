+++
id = "chatgpt"
name = "ChatGPT Chat / Pro (web)"
aliases = ["chat", "gpt", "pro"]
layer = "research"
summary = "用户已登录的 ChatGPT 网页对话；经 mcp-true 网关的网页 worker 投递，可配 RDC 直接写代码。"
best_for = "研究、长推理（Pro）；配 RDC 时可直接编码以节省 Codex 额度"
requires = ["网页通道必须使用原生默认浏览器与已登录 profile、后台打开（见 SKILL.md 浏览器规则）"]

[ops.new]
usage = "--request-id ID [--host m2|m5] [--var timeout=300] < prompt"
cmd = ["{python}", "{gateway_head}", "submit", "chat", "{request_id}", "--host", "{host=m2}", "--timeout", "{timeout=300}"]
stdin = true

[ops.send]
usage = "--to https://chatgpt.com/c/<id> --request-id NEW_ID [--host m2|m5] < prompt"
cmd = ["{python}", "{gateway_head}", "submit", "chat", "{request_id}", "--host", "{host=m2}", "--url", "{to}", "--timeout", "{timeout=300}"]
stdin = true
note = "续聊 = 新 request_id + 原私有 URL。"

[ops.status]
usage = "--request-id ID [--wait 45]"
cmd = ["{python}", "{gateway_head}", "result", "{request_id}", "--wait", "{wait=45}"]

[ops.read]
usage = "--to <exact chatgpt url>"
cmd = ["{python}", "{scripts}/default_browser.py", "read", "{to}"]
note = "只读已打开的精确标签页的可见文本；不会打开页面。"
+++

## 接收方须知

- 指定 Pro 时须在实际发送页面核对模型选择器；网关没有 model 参数，账号订阅/自报都不能证明本轮模型。
- 用户已有草稿、正在生成的回复、登录验证都保留，不替用户处理。旧 `web/mac_turn.py` 有发送现存草稿的分支，预检匹配时停用该旧路径。
- 旧网关若会启动专用 profile/无头浏览器，不能继续用于网页派单。
- 完整导出用官方 Data Export + `scripts/export_chatgpt_thread.py` 选定精确会话 ID（见 `references/setup.md`）。
- 共享网关规则见 `verdent.md` 的 “mcp-true 网关” 一节。

## 作为发起方

- 在带 Remote Desktop Commander 的 ChatGPT 对话里：选定目标主机，用其进程工具运行 `python3 ~/.agents/skills/mcp-true/scripts/a2a.py --from chatgpt list`，后续同一对话内 `a2a … status` 追结果。
- 用户为省 Codex 额度而选这条路线时，直接经 RDC 编码，不再转派给 Codex/Work。
- 每个并行 Chat worker 需要自己的对话、RDC 连接、隔离工作区和任务/回执 ID；12 路并发是目标而非已验证容量。
