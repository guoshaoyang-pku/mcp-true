# TruE-mcp

简体中文 | [English](README.en.md)

**我有很多 AI 订阅和 token 来源，想让它们丝滑地协作，用足已有额度，而不用每天在各个 Agent 的 UI 里来回发消息。**

在我的使用体验里，Gemini 说话更像人，适合讨论项目；Dot 让我在手机上就能继续交流、操作已连接的电脑；Codex 是我亲自参与开发时的主力，我为它购买了 500 美元的订阅。ChatGPT Chat 和 Dot 也有我已有套餐中的对话额度。每个产品各有所长，我希望把它们放进同一个工作流。

我要的用法很简单：**平时只找 Dot 安排工作，讨论项目时可以找 AGY，亲手开发时进入 Codex 的长期 Session。** 这三个入口都应能调动其他已接入的 Agent：急的重编码交给 Codex，调研交给 ChatGPT，不那么急、重质量的开发交给 Verdent。上下文跟着任务走，结果回到我正在使用的入口，尽量把已有订阅额度用在实际工作上。

**这就是 TruE-mcp（简称 mcp）要做的事情：让已有的 Agent 和订阅协作起来。** Skill 说明如何分工和调用，MCP 服务负责提供工具，适配器负责实际操作各产品，实际捕获的任务记录与回执保存在本地。下面的架构描述目标用法；公开版已提供的能力见[当前实现与扩展目标](#当前实现与扩展目标)。

## 为什么现在做

[OpenClaw 在 2026 年初已经探索了从常用聊天入口使用本地个人 Agent 的方向](https://openclaw.ai/blog/introducing-openclaw)。我的判断是：当时的模型还不足以稳定承担我希望交给它们的工作，现在已经足以把这种协作逐步接进日常工作了——“dot 王朝了”。

## 从一份 Skill 开始

在你使用的入口，通过该产品支持的 Skill 机制加载 [TruE-mcp 协作 Skill](skills/neon-agent-bridge/SKILL.md) 及其参考文件，Agent 就能读到同一套角色分工、调用方法和回执规则。兼容安装名仍为 `neon-agent-bridge`。

接好当前入口可用的 MCP 或电脑连接后，先查询 `capabilities()`，再按[接入指南](skills/neon-agent-bridge/references/providers.md) 配置相应通道。Skill 提供操作规则；实际调用需要已配置的工具、账号授权和可用适配器。当前公开版包含 fixture 和实验性只读 Codex 通道，其他产品仍提供接入配方。

接通相应通道后，希望可以这样交代：

> 你负责推进这个项目。沿用现有 Codex Session 处理紧急编码，让 ChatGPT 调研相关方法，把不急的重开发交给 Verdent。传递我的约束和必要上下文，记录任务编号与回执，收齐结果后在这里汇报。

## 推荐架构：To-All 协作

目标架构中，Dot 是日常默认入口，AGY 和 Codex 保留各自的长期对话。三个入口均可向其他已授权、已接入的 Agent 发起协作，也可以互相协作。用户从任何一个入口接手，已有任务、上下文和回执都应能继续沿用。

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
| Dot | 日常默认入口、手机沟通与电脑操作、跨项目跟进 |
| AGY Neon | 项目讨论、规划、长程推进和验收 |
| Codex | 高强度或紧急编码；用户可以直接进入长期 Session 指导开发 |
| Verdent | 不紧急、重质量的大规模开发 |
| ChatGPT Chat / Pro | 科研、文献调研、理论推导与独立审计 |
| Gemini | 补充独立分析及多模态研究 |

上述分工只是调度偏好。基于我的体验，Verdent 交付质量高但较慢，因此优先承担不紧急的重开发。优先复用现有项目 Session 及负责人；否则根据任务范围、紧急程度、在线状态、权限、历史质量、耗时和剩余额度选择。优先将已授权工作分配到合适的现有订阅额度；读取不到额度时如实标记。尊重用户明确指定的 Agent，不静默替换。

**To-All 指有授权的点对点协作，而非广播或无限访问。** 建议维护共享 Session 登记表，包括 provider、原生会话 ID 或已核实的 URL、主机、工作区、项目、负责人、状态与最近确认的对话轮次。同一逻辑任务跨交接沿用 task ID，每次发送使用稳定 request ID；记录父任务、转派深度、验收条件和证据。同一 worktree 只允许一个写入者；防止循环派单与重复扇出，明确移交负责人。用户可直接指导任一长期 Session，继续派单前须同步最新人工指令和进行中的任务。读取实际回复和项目产物后才能验收。登记表及日志仅保存在私有环境。

### 当前实现与扩展目标

| 接口或能力 | 公开版状态 |
| --- | --- |
| 查询适配器、提交一轮任务、查询状态、分页读事件 | `capabilities`、`start`、`status`、`read` |
| 本地测试适配器 / 可选只读 Codex 调用 | 已提供 |
| 继续已知 Codex Session | 实验性 `thread_id` 支持，仅返回桥接捕获的轮次 |
| Dot、AGY 与其他 provider 间互通 | 接入设计，未内置完整网状适配器 |
| 统一 Session 列表、取消、跨 provider 续聊、额度读取与自动选人、共享登记表与人工指令同步 | 推荐扩展，公开版尚未实现 |

生产版建议将 create/send/read/list/status/cancel 统一为 provider adapter 接口，先检查能力，不支持的操作明确返回 unsupported。不能仅凭队列回执声称 provider 已收到任务。优先使用原生 Session API 或受支持的 CLI，必要时才使用授权浏览器操作。架构不要求自动复制登录凭据或登录状态。

## 运行

兼容性说明：现有 MCP 服务标识、Skill 目录和状态路径仍保留旧名称，避免中断已配置客户端。Neon 仅指 AGY 中的 Agent / 模型。

使用 Python 3.11+，执行 `./setup.sh`。在 MCP 客户端配置仓库的绝对路径：

```json
{
  "mcpServers": {
    "neon-agent-bridge": {
      "command": "/path/to/true-mcp/.venv/bin/python",
      "args": ["/path/to/true-mcp/bridge.py"],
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

## 原生产品与订阅

接入设计围绕各产品支持的原生 UI、官方 CLI 和 MCP 展开，沿用原有账号、授权与订阅额度。网页产品通过获准的界面操作；当前内置 Codex 适配器使用官方 CLI。项目不提取登录凭据、不把订阅反向代理成模型 API，也不绕过额度或访问限制。

**通过 UI 操作并不自动代表符合所有服务条款。** 例如，[Antigravity 条款第 6 节](https://antigravity.google/terms)允许通过受支持接口调用未修改的官方 harness；[OpenAI 使用条款](https://openai.com/policies/terms-of-use/)仍对自动提取内容、绕过限制等行为作出约束。每条通道应按对应产品的当前条款配置。

文中的 500 美元订阅、对话额度和质量／速度偏好描述的是作者自己的配置与体验。[Dot 的额度说明](https://learn.chatgpt.com/docs/dots#access)也区分对话和它派发的 Work／Codex 任务；后者仍使用相应产品额度。

## 导出一个完整可访问的 ChatGPT 对话

从官方渠道下载自己的数据导出后，运行 `python3 scripts/export_chatgpt_thread.py --input conversations.json --id EXACT_CONVERSATION_ID --out selected-thread.json`（也支持 ZIP）。脚本只选择一条原生会话记录，保留消息图、分支、ID 及附件引用，不复制其他会话或附件二进制文件。结果仅供私有使用。脚本不能证明导出中包含已删除轮次或 provider 未提供的附件。
