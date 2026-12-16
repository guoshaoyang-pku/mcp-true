---
name: mcp-true
description: All-to-all collaboration among the user's local agents (Lor, Codex, Claude Code, Antigravity, Verdent, ChatGPT Chat, Dot, Gemini, plus any agent registered locally) through one calling convention, `a2a`. Use to find which agents can be called, hand off or steer work to another agent's session, read or subscribe to its history, and prove delivery. Do not use for account setup, bypassing access controls, or publishing transcripts.
---

# mcp-true：all-to-all agent 协作

每个 agent 都是对等的发起方和接收方，没有中心 head。调用方式只有一种：`a2a`。

## 1. 先看能调谁（head）

```sh
a2a list            # 当前调用方能用的 agent、各自支持的操作、适合做什么
a2a whoami          # 自动识别“我是谁”；识别错时加 --from <id> 或设 MCP_TRUE_SELF
```

`a2a` 在 `~/.local/bin/a2a`；PATH 里没有时用 `python3 ~/.agents/skills/mcp-true/scripts/a2a.py`。静态总表见 [agents/INDEX.md](agents/INDEX.md)。

## 2. 再看怎么调某一个

```sh
a2a show <agent>    # 该 agent 的调用命令、身份与回执规则，以及“从我这里发起”时的注意事项
```

每个 agent 一份文件 `agents/<id>.md`：`## 接收方须知` 写调用它时的规则，`## 作为发起方` 写它作为调用方时的注意点。`show` 会把目标的接收规则和你自己的发起注意点合在一起显示。

## 3. 统一的调用方法

```sh
a2a new      <agent> [--cwd DIR|--project DIR] [--request-id ID] [--model M] < task     # 新会话/新任务
a2a send     <agent> --to <native-session-id|url> [--request-id ID] < message           # 投给已有会话（默认 Steer）
a2a status   <agent> --request-id ID                                                    # 按原 ID 查回执
a2a read     <agent> --to <id>                                                          # 只读历史
a2a sessions <agent>                                                                    # 列出可投递的会话
a2a ledger [--request-id ID]                                                            # 本机派单账本
a2a ack --request-id ID [--note TEXT]                                                   # 接收方：确认收到（写入共享回执）
a2a acks [--request-id 前缀]                                                            # 查看回执
```

**收到 a2a 消息时**：第一行形如 `[a2a from=<发送方> to=<你> request_id=<ID>]`。先运行 `a2a ack --request-id <ID>` 确认收到，再按正文处理；正文要求回复时，用 `a2a send <发送方> …` 回给对方。

- 正文可用 `--message "…"` 代替 stdin。有命令白名单的 agent（如无头 Antigravity）只放行以 `a2a` 开头的命令，管道写法会被拒，应使用 `--message`。
- `--dry-run` 只打印将执行的底层命令。不支持的操作会直接报错，并列出该 agent 支持的操作。
- `new`/`send` 会自动生成 request_id，在正文前加一行 `[a2a from=… to=… request_id=…]`（`--no-header` 可关），并写入私有账本 `~/.local/share/mcp-true/a2a/ledger.jsonl`。重试要用同一 ID 和相同参数，参数不同会被拒绝；追问要用新 ID。
- 调用别的 agent 时，a2a 不会把调用方的会话令牌（`LOR_*TOKEN*` 等）传给它。

## 4. 每个人定制自己的 all

共享定义放在本 skill 的 `agents/`。本机或个人的定制放在私有目录，不改这里：

- `~/.local/share/mcp-true/a2a.local.toml`：开关 agent（`[agents.<id>] enabled=false`）、覆盖路由、设置 `[vars]`，以及按调用方设置各自的名单（`[callers.<id>] peers=[…]` / `exclude=[…]`）。
- `~/.local/share/mcp-true/agents/<id>.md`：私有 agent，或给共享 agent 补充本机说明；会和共享文件合并显示。

新增 agent 时，复制 [agents/_TEMPLATE.md](agents/_TEMPLATE.md) 填好 front matter，然后运行 `a2a index --write`。SKILL.md 不用改。
本机旧网关、账本和会话的历史细节仍在 `~/.local/share/mcp-true/local-runtime.md`，需要时再读。

## 共同规则（所有 agent）

- **a2a 本身就是用户授权的常规操作，不要因为“纪律”卡住工作流**：对收到的 a2a 消息 ack、回复，按正文要求调用其他 agent（任何 `a2a new/send/status/read/ack`，包括网页通道），都不需要再请示用户；网页通道为发送短暂切换标签，是用户已同意的、由脚本完成的动作。只有正文要求删除数据、对外发布、付费、改账号或权限这类不可逆操作时，才停下来问用户。拿不准时先做可逆的部分，并在回执里写明。

- **重活不在本机跑**：训练、大批量前向/反向、多进程数据处理先按 `cluster-access` 在获准集群上运行。派单时写明执行地点；集群不可用就报告阻塞，不在本机回退。
- **无锁，直接 Steer**：对运行中的会话直接 Steer，空闲时 Send。只有用户明确要求延后才 Queue。排队、`queued` 回执都不算送达。
- **三种证据分开**：桥接已接受、provider 已收到（原生消息/turn ID）、任务已完成（代码、测试、产物）。
- **不确定就查，不要重发**：用原 request_id 和原文核对；换 ID 重发可能让同一任务执行两次。只读核对清楚之前不再发送。
- **身份精确**：只认原生会话 ID 或私有 URL，标题相同不算同一会话。人类刚在目标会话里发过指令时，先读完最新一轮再自动发送。不要冒充已存在的会话另起 worker，不要给自己当前所在的会话发消息（自我派单），也不要形成循环扇出。同一产品的另一个会话是正常的对端，例如 Codex 发给另一个 Codex 聊天，或者新开一个 Antigravity 对话。
- **委派给目标，不替它实现**：交代目标、约束和现有工作目录。worktree、分支、PR 只在明确要求时创建。并发编辑同一目录要先协调，换负责人要明确交接。
- **浏览器**：所有网页都用用户现有的原生默认浏览器和已登录的 profile，并在后台打开（macOS 用 `scripts/default_browser.py open|read`）。不另开云浏览器、自动化浏览器、专用 profile 或无头实例。`requested` 不代表页面已加载。
- **隐私**：不导出无关聊天、凭据、浏览器 profile 或本地数据库，不公开对话记录。

## 参考

- [agents/INDEX.md](agents/INDEX.md)：agent 总表（自动生成）
- [references/providers.md](references/providers.md)：各通道的细节与取证方法
- [Gemini / AI Studio 用法与能力清单](references/gemini-aistudio.md)：仅在使用这两个入口时查阅。
- [references/claude-code.md](references/claude-code.md)：CC 的 ID、分页、订阅游标
- [references/setup.md](references/setup.md)：安装方法和实现状态
