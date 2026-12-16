+++
id = "aistudio"
name = "Google AI Studio (subscription web)"
aliases = ["ai-studio", "studio"]
layer = "research"
summary = "显式选择 AI Studio：本机草稿，或已登录 Ultra 且未选 API Key 的网页对话；不更改计费。"
best_for = "订阅内纯对话和审阅，不用于执行本机命令。"
requires = ["现有 Chrome 登录 Ultra，且 Playground 显示 No API key selected；不绑定付费工具。"]

[ops.new]
usage = "--request-id ID [--var run=manual] [--var run=subscription] [--model gemini-4-neon] [--var tools=development] < prompt"
cmd = ["{python}", "{scripts}/aistudio_handoff.py", "new", "--request-id", "{request_id}", ["--model", "{model}"], ["--connector", "{connector}"], ["--run", "{run}"], ["--tools", "{tools}"], ["--source", "{source}"]]
stdin = true
note = "默认校验型号 Neon 与思考档 Extra High，仅准备本机草稿；run=manual 在无 Key 的订阅网页填入草稿，用户点 Run，再用原 request_id 读回。run=subscription 显式启用自动提交；遇平台拒绝不要重发或切付费。开发可显式用 tools=development，校验 Code execution、Search grounding 和 URL context；无 Key/Ultra 门禁保持。"

[ops.send]
usage = "--to <精确 Studio prompt URL> --request-id ID --var source=<已完成请求ID> --var run=subscription < prompt"
cmd = ["{python}", "{scripts}/aistudio_handoff.py", "send", "--url", "{to}", "--request-id", "{request_id}", ["--model", "{model}"], ["--connector", "{connector}"], ["--run", "{run}"], ["--tools", "{tools}"], ["--source", "{source}"]]
stdin = true

[ops.status]
usage = "--request-id ID"
cmd = ["{python}", "{scripts}/aistudio_handoff.py", "status", "--request-id", "{request_id}", ["--wait", "{wait}"]]

[ops.read]
usage = "--request-id ID"
cmd = ["{python}", "{scripts}/aistudio_handoff.py", "read", "--request-id", "{request_id}", ["--wait", "{wait}"]]
note = "返回对应的本机草稿，或浏览器回执和回复。"
+++

## 接收方须知

- 不路由默认新任务，现有 Gemini/Antigravity 路由不变。默认只准备本地草稿；查询状态只读取网页回执，不会重投。投递只在当前无 Key 的 Ultra 账号、所选模型和工具配置都经页面校验后进行。默认工具全关；开发任务显式传 `--var tools=development`，开启 Code execution、Google Search 与 URL context，不开启 Function calling。
- 新任务用 `a2a new aistudio`，不要传 `source` 或 `--to`。续原会话用 `a2a send aistudio --to <saved-url> --var source=<已完成请求ID>`，并给续问一个新请求 ID。
- `completed` 才代表正文已读回。初次调用在等待期内完成会直接返回正文；否则用原请求 ID 调用 `status` / `read`，不自动推送，也不重复提交。后台标签未渲染正文时，状态保留为已提交但未读回。
- 官方 Ultra 第三方试点不授权 mcp-true 自行兑换 Google OAuth。不得拷贝浏览器身份、挂付费 API Key、把云工具冒充本机 Desktop Commander，或自动切换收费后端。
- 实机验收需要在已登录的官方 Playground 明示的免费路径里，核实选定型号、无付费密钥和无付费工具，从新会话提交无私密数据的 nonce，检查消息、回复和用量。通过后才可接自动提交与回执；Neon 和 Carbon 分别验收。

### Google 官方额度口径

- [AI Studio 订阅说明](https://aistudio.google.com/docs/google-ai-plans)：网页 Playground 有按天重置的独立额度；Pro 含 Neon，Ultra 含 Neon 和 Carbon。官方没有在该页公布具体请求数。已选付费密钥时不要执行；Deep Research 与 Antigravity Preview 不走 Playground 订阅额度。
- [Gemini CLI 消费者通道退役说明](https://developers.google.com/gemini-code-assist/docs/deprecations/code-assist-individuals)：旧版 Gemini CLI 的个人 Ultra Google 登录通道已于 2026-06-18 停用；旧文档的 2,000 次模型请求/日不是 AI Studio 的额度。

### 把本机文件权限交给一个 Studio 任务

[Google AI Studio Tools](https://github.com/sharknado55/Google-AI-Studio-Tools) 提供浏览器扩展和仅监听 loopback 的 stdio→HTTP 桥，不是 Google 原生 MCP 客户端。不要原样暴露完整 RDC；禁用全自动批准，将 HTTP 入口限制到测试过的扩展 ID，保留本机人工批准。不要开公网隧道或转发原始浏览器凭据。

本机 `scripts/aistudio_file_bridge.py grant` 创建指定输入文件、指定输出文件、期限和快照哈希的授权。只有明确被授权分享给 Google 的文件才能加入读列表；GD Save 可能保留对话上下文。给测试扩展的本地 MCP 配置只启动 `scripts/aistudio_workspace_mcp.py --grant <授权文件>`（使用安装了本仓库 requirements 的 Python），其 STDIO 只提供 `read_text` 和 `write_text`。写操作只创建授权的新产物，不覆盖原文件、不开终端。安装浏览器扩展或授予浏览器权限作为单独一步确认。

付费状态、模型和已启用工具在网页提交前分别校验。背景页只确认 DOM 真实出现请求标记；如果 Chrome 虚拟化回执、或 `new_chat` 尚未保存，不把投递当回复、不重投、不伪造原生存档链接。
