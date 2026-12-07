+++
id = "gemini"
name = "Gemini (web)"
layer = "research"
summary = "Gemini 网页对话；经 mcp-true 网关网页 worker 投递。"
best_for = "研究；配 RDC 时可直接编码"
requires = ["网页通道必须使用原生默认浏览器与已登录 profile、后台打开"]

[ops.new]
usage = "--request-id ID < prompt"
cmd = ["{python}", "{gateway_head}", "submit", "gemini", "{request_id}", "--host", "{host=m2}", "--timeout", "{timeout=300}"]
stdin = true

[ops.send]
usage = "--to <gemini conversation url> --request-id NEW_ID < prompt"
cmd = ["{python}", "{gateway_head}", "submit", "gemini", "{request_id}", "--host", "{host=m2}", "--url", "{to}", "--timeout", "{timeout=300}"]
stdin = true

[ops.status]
usage = "--request-id ID [--wait 45]"
cmd = ["{python}", "{gateway_head}", "result", "{request_id}", "--wait", "{wait=45}"]
+++

## 接收方须知

- Gemini 网页 worker 所在主机由网关决定（`--host`）；网页状态须在该主机核验。
- 新 UI 会话、MCP 握手、provider 回合确认是三件不同的事，分别取证。
- 共享网关规则见 `verdent.md`。
