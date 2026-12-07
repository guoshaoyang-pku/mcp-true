+++
id = "lor"
name = "Lor"
aliases = ["lor-agent"]
layer = "conversation"
summary = "Lor 会话（Mirendil）；在本机 Mac 沙箱里有 shell、桌面、浏览器、子代理与 GPU 任务。"
best_for = "跨项目跟进、长任务编排（子代理/后台任务）、需要 GPU/VM 或 Lor Task 记录的工作"
skills_dir = "~/.agents/skills"
requires = ["外部 agent 读 Lor（sessions/read）需本机 `lor login`", "外部 agent 写 Lor（send）需目标会话已登记 webhook 收件箱：在该会话内运行 `scripts/lor_inbox.py register`，再在 Settings › Automations 填入生成的密钥并开启"]

[detect]
env = ["LOR_SESSION_ID"]
self_id_env = ["LOR_SESSION_ID"]
process = ['/\.lor/runtime/']

[ops.send]
usage = "--to <lor-session-uuid> --request-id ID [--delivery steer|queue|interrupt] < prompt"
cmd = ["{python}", "{scripts}/lor_inbox.py", "send", "--session-id", "{to}", "--request-id", "{request_id}", "--from", "{from=?}", "--delivery", "{delivery=steer}"]
stdin = true
keep_caller_secrets = true
note = "Lor 会话内：原生 lor session send。Lor 外：POST 到目标会话登记的 webhook 收件箱（目标须先 register）。"

[ops.new]
usage = "--request-id ID [--cwd DIR] [--title T] [--model ID] < task      (仅限 Lor 会话内发起)"
cmd = ["{lor_bin}", "session", "start", "--type", "detached", "--key", "{request_id}", ["--working-directory", "{cwd}"], ["--title", "{title}"], ["--canonical-model-id", "{model}"], "--task", "@-"]
stdin = true
keep_caller_secrets = true
note = "Lor 外的 CLI 不能新建会话（需要发起会话）；外部 agent 请 send 到一个已登记收件箱的 Lor 会话，由它开新会话。"

[ops.read]
usage = "--to <lor-session-uuid> [--var limit=20]"
cmd = ["{lor_bin}", "session", "inspect", "--session-id", "{to}", "--limit", "{limit=20}"]
keep_caller_secrets = true

[ops.sessions]
usage = ""
cmd = ["{lor_bin}", "session", "list"]
keep_caller_secrets = true
+++

## 接收方须知

- **入站通道（2026-12 实测）**：`lor login` 后，Lor 外的 CLI 只能读（`session list/inspect`）；`session send` 和 `session start` 都要求一个发起会话，所以外部 agent 写入 Lor 走 webhook 收件箱。收件箱是绑定目标会话的 webhook 自动化（`oneSession` + `sessionId`），消息签名用 HMAC-SHA256，到达时是该会话的一次运行，内容按不可信数据处理。

- 身份：Lor 会话 UUID（`lor session list` 可查；Lor 自己的是 `$LOR_SESSION_ID`）。常用会话可写在本机私有的 `~/.local/share/mcp-true/agents/lor.md`。
- 送达语义：`--delivery steer`（默认，下个工具边界看到）、`queue`（本轮结束后）、`interrupt`（中止当前工作，慎用）。与 mcp-true 的“直接 Steer、不排队”原则一致。
- 回执：`lor session send` 返回 message_id 与队列结果 = provider 已接收；任务完成要看 Lor 的回复（`a2a read lor --to <id>`）和产物。
- 新任务：`a2a new lor` 启动 detached 会话。要它回话，在任务里写明回复路径，例如“完成后用 `a2a send codex --to <thread>` 回报”。
- Lor 运行在用户 Mac 的沙箱进程里：shell 是用户登录 shell，桌面是用户真实屏幕。

## 作为发起方

- 用 `python3 ~/.agents/skills/mcp-true/scripts/a2a.py …`（或 `a2a` 包装脚本）调用其他 agent；Lor 的每次 shell 调用都是新进程，长任务用后台 shell，按 request_id 回来收结果。
- a2a 会从子进程环境里去掉 `LOR_*TOKEN*` 等凭据，不要手动把 Lor 会话令牌传给其他 agent。
- 不要用 UI 回退去操作 Codex/AGY 窗口，除非用户明确要求：Lor 的桌面就是用户正在用的屏幕。
- Lor 内部的协作优先用原生 `lor session start/send`（子代理）；跨产品才走 a2a。
- 重型计算按 `cluster-access` 或 `lor compute`，不在本机跑。
