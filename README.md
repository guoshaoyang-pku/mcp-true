# TruE-mcp

简体中文 | [English](README.en.md)

用于多 Agent 协作的轻量本地 MCP 桥接层：以唯一请求 ID 派单，以原生回执验证交付，按游标读取已记录事件。CLI / provider 负责实际通信，MCP 为不同对话入口提供统一接口。

## 推荐架构：To-All 协作

TruE-mcp（简称 mcp）是共享通信与协调层，而不是唯一总控。用户可以直接与 Dot、Antigravity（AGY Neon）或长期运行的 Codex Session 对话。三者均可向任意已授权的 Agent 发起协作，包括彼此；不要求所有任务经过 Dot。

```mermaid
flowchart LR
    U[用户] <--> D[Dot]
    U <--> A[AGY Neon]
    U <--> C[Codex 长期 Session]
    D <--> N[TruE-mcp 桥接与共享状态]
    A <--> N
    C <--> N
    N <--> V[Verdent]
    N <--> P[ChatGPT]
    N <--> G[Gemini]
```

| Agent | 推荐默认职责 |
| --- | --- |
| Dot | 日常交流、个人优先级、跨项目跟进 |
| AGY Neon | 项目讨论、规划、长程推进和验收 |
| Codex | 高强度或紧急编码；用户可以直接进入长期 Session 指导开发 |
| Verdent | 不紧急、重质量的大规模开发 |
| ChatGPT Chat / Pro | 科研、文献调研、理论推导与独立审计 |
| Gemini | 补充独立分析及多模态研究 |

上述分工只是调度偏好，不限制谁能发起协作。优先复用现有项目 Session 及负责人；否则根据任务范围、紧急程度、在线状态、权限、历史质量、耗时和剩余额度选择。尊重用户明确指定的 Agent，不静默替换。

**To-All 指有授权的点对点协作，而非广播或无限访问。** 建议维护共享 Session 登记表，包括 provider、原生会话 ID 或已核实的 URL、主机、工作区、项目、负责人、状态与最近确认的对话轮次。同一逻辑任务跨交接沿用 task ID，每次发送使用稳定 request ID；记录父任务、转派深度、验收条件和证据。同一 worktree 只允许一个写入者；防止循环派单与重复扇出，明确移交负责人。用户可直接指导任一长期 Session，继续派单前须同步最新人工指令和进行中的任务。读取实际回复和项目产物后才能验收。登记表及日志仅保存在私有环境。

### 当前实现与扩展目标

| 接口或能力 | 公开版状态 |
| --- | --- |
| 查询适配器、提交一轮任务、查询状态、分页读事件 | `capabilities`、`start`、`status`、`read` |
| 本地测试适配器 / 可选只读 Codex 调用 | 已提供 |
| 继续已知 Codex Session | 实验性 `thread_id` 支持，仅返回桥接捕获的轮次 |
| Dot、AGY 与其他 provider 间互通 | 接入设计，未内置完整网状适配器 |
| 统一 Session 列表、取消、跨 provider 续聊、自动选人、共享登记表与人工指令同步 | 推荐扩展，公开版尚未实现 |

生产版建议将 create/send/read/list/status/cancel 统一为 provider adapter 接口，先检查能力，不支持的操作明确返回 unsupported。不能仅凭队列回执声称 provider 已收到任务。优先使用原生 Session API 或受支持的 CLI，必要时才使用授权浏览器操作。架构不要求自动复制登录凭据或登录状态。

## 运行

兼容性说明：现有 MCP 服务标识、Skill 目录和状态路径仍保留旧名称，避免中断已配置客户端。Neon 仅指 AGY 中的 Agent / 模型。

使用 Python 3.11+，执行 `./setup.sh`。在 MCP 客户端配置仓库的绝对路径：

```json
{
  "mcpServers": {
    "neon-agent-bridge": {
      "command": "/path/to/neon-agent-bridge/.venv/bin/python",
      "args": ["/path/to/neon-agent-bridge/bridge.py"],
      "env": {"NEON_STATE": "/path/to/private-neon-state"}
    }
  }
}
```

调用 `capabilities()` 查看适配器；调用 `start(request_id="demo-1", prompt="hello")` 运行本地 fixture（无需网络、模型或浏览器）。随后调用 `status("demo-1")`、`read("demo-1", after=0, limit=50)`。若 `has_more` 为真，使用 `next_after` 继续读取。同一 ID 和相同参数返回已有回执；参数变化不得复用 ID。中断的预留请求不会自动重试。

启用内置的**实验性 Codex 适配器**时，将 `NEON_CODEX_CWD` 指向一个明确授权的本地工作区，可选配置 `NEON_CODEX_BIN`。仅从可信本地 MCP 客户端调用 `start(..., adapter="codex")`。提示词及原生事件可能包含私有信息，SQLite 状态必须保密。该服务使用本地 stdio，不是面向公众的多租户服务；不会自动启动已登录浏览器、修改 provider 登录或跨机器传输 Agent 状态。

[可复用 Skill](skills/neon-agent-bridge/SKILL.md) · [Provider 接入与完整历史读取指南（英文）](skills/neon-agent-bridge/references/providers.md)

## 当前包含

- 已测试的 fixture、持久化去重、状态查询及事件分页。
- 只读 Codex CLI adapter 与合成原生回执测试，不导入旧 Codex 线程。
- Dot、普通 ChatGPT Chat、Verdent、Antigravity / Gemini 接入指南；它们不是可互换的 provider API，公开版未内置这些适配器。
- T3 Code 架构对比以及从本地原型演进到持久化 provider 服务的建议，不复制外部源码。

## 导出一个完整可访问的 ChatGPT 对话

从官方渠道下载自己的数据导出后，运行 `python3 scripts/export_chatgpt_thread.py --input conversations.json --id EXACT_CONVERSATION_ID --out selected-thread.json`（也支持 ZIP）。脚本只选择一条原生会话记录，保留消息图、分支、ID 及附件引用，不复制其他会话或附件二进制文件。结果仅供私有使用。脚本不能证明导出中包含已删除轮次或 provider 未提供的附件。
