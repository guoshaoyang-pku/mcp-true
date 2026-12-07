+++
id = "verdent"
name = "Verdent"
layer = "coding"
summary = "Verdent 原生项目会话；经 mcp-true 网关 (head.py) 排队，由配置为认领任务的 Verdent 会话执行。"
best_for = "不急、重质量的开发"
skills_dir = "~/.verdent/skills"
requires = ["目标 Mac 上有一个配置为认领任务的 Verdent 项目会话（neon verdent worker 在跑）"]

[detect]
process = ['Verdent']

[ops.new]
usage = "--cwd <abs project dir on target Mac> --request-id ID [--host m2|m5] [--var timeout=300] < task"
cmd = ["{python}", "{gateway_head}", "submit", "verdent", "{request_id}", "--host", "{host=m2}", "--cwd", "{cwd}", "--sandbox", "native", "--timeout", "{timeout=300}"]
stdin = true
note = "queued 表示等待 worker 认领，不是已送达。"

[ops.status]
usage = "--request-id ID [--wait 45]"
cmd = ["{python}", "{gateway_head}", "result", "{request_id}", "--wait", "{wait=45}"]
+++

## 接收方须知

- 打开 Verdent App 不等于有 worker 在轮询；未被认领的任务报告为 queued/blocked。
- 完成凭据：Verdent 完成回执 + 检查产物/测试。回执是 worker 的报告，不是完整聊天。
- 超时不要重放已认领的任务；用原 request_id 续取。
- 用户指定用 Verdent 额度时，保持该 provider，不要静默换成 Codex。

## mcp-true 网关（verdent / chatgpt / dot / gemini / 后台 codex 共用）

- mcp-true 网关是可选的本地网关（不随本仓库发布）。CLI 路径由 `[vars] gateway_head` 配置（默认 `~/neon-array/head.py`）：`head.py submit|batch|result`；MCP 服务器名为 `mcp-true`（主控，原 `neon_head`）和 `neon_workers_<host>`（各主机 worker）。
- 两个网关有独立账本；查件必须回原网关、原 request_id。MCP `mcp-true` 会把 ID 哈希成 `codex-m5-…`，因此 MCP 提交的不能用 CLI 原 ID 查。
- 回执状态：`queued/running` 续取；`completed` 核对 url/text 与产物；`unconfirmed/unknown_request` 先原网关查件，不换 ID 重发；`blocked` 读具体错误。
