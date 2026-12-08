+++
id = "verdent"
name = "Verdent"
layer = "coding"
summary = "Verdent 原生项目会话；任务写入本机队列，由项目里后台常驻接单的 Verdent Task 认领执行。"
best_for = "不急、重质量的开发"
skills_dir = "~/.verdent/skills"
requires = ["目标项目里有一个常驻接单的 Verdent Task（Verdent 已配置 mcp-true-verdent MCP）"]

[detect]
process = ['Verdent']

[ops.new]
usage = "--cwd <abs project dir on this Mac> --request-id ID [--var timeout=3600] < task"
cmd = ["{python}", "{scripts}/verdent_local.py", "submit", "--cwd", "{cwd}", "--request-id", "{request_id}", "--timeout", "{timeout=3600}"]
stdin = true
note = "写入本机 Verdent 接单队列，由该项目里常驻接单的 Verdent Task 认领；queued 表示还没被认领。"

[ops.status]
usage = "--request-id ID [--wait 60]"
cmd = ["{python}", "{scripts}/verdent_local.py", "result", "--request-id", "{request_id}", "--wait", "{wait=0}"]

[ops.sessions]
usage = ""
cmd = ["{python}", "{scripts}/verdent_local.py", "doctor"]
note = "polling_projects = 当前有 Task 在认领的项目。"
+++

## 接收方须知

- **后台常驻**：在目标项目里建一个 Verdent Task，告诉它“用 mcp-true-worker 常驻接单”（技能见 `~/.verdent/skills/mcp-true-worker`）。之后它在后台循环认领任务，不操作界面。`python3 ~/neon-array/verdent/worker.py doctor` 的 `polling_projects` 能看到正在认领的项目。
- 添加项目前，目录必须已经是 git 仓库（本机 Verdent 禁用了 git 初始化，会报 “Failed to add project”），先执行 `git init`。
- 打开 Verdent App 不等于有 worker 在轮询；未被认领的任务报告为 queued/blocked。
- 完成凭据：Verdent 完成回执 + 检查产物/测试。回执是 worker 的报告，不是完整聊天。
- 超时不要重放已认领的任务；用原 request_id 续取。
- 用户指定用 Verdent 额度时，保持该 provider，不要静默换成 Codex。

