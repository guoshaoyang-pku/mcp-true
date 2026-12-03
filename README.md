# TruE-mcp

简体中文 | [English](README.en.md)

我有很多token来源和订阅。如何丝滑地协作起来？Gemini说话更humanize，Dot可以在手机上操纵电脑，Codex我有500刀的订阅，ChatGPT的Chat和Dot有免费的额度。
直接给每种agent UI发送消息太麻烦了，我希望仅通过Dot来操纵一切，我自己micromanage的时候会用Codex，我希望这3种入口可以调动其他所有，并且用光订阅的额度。
这exactly就是MCP做的事情，今年年初的OpenClaw就想做这个，但是模型能力还不够——现在足够了（Dot王朝了）。

## 从一份 Skill 开始

在你使用的入口，通过该产品支持的 Skill 机制加载 [TruE-mcp 协作 Skill](skills/neon-agent-bridge/SKILL.md) 及其参考文件，Agent 就能读到同一套角色分工、调用方法和回执规则。兼容安装名仍为 `neon-agent-bridge`。

接好当前入口可用的 MCP 或电脑连接后，先查询 `capabilities()`，再按[接入指南](skills/neon-agent-bridge/references/providers.md) 配置相应通道。Skill 提供操作规则；实际调用需要已配置的工具、账号授权和可用适配器。当前公开版包含 fixture 和实验性只读 Codex 通道，其他产品仍提供接入配方。

## 推荐架构：To-All 协作

目标架构中，Dot、AGY 属于**会话层**；Codex、Claude Code、Verdent，以及接入 Remote Desktop Commander（RDC）的 ChatGPT Chat／Dot 属于**编码层（重开发层）**。这是使用角色的分层：Dot 既能与用户对话，也能通过 RDC 直接开发。Dot、AGY、Codex 三个入口都可通过 mcp 调用其他已授权、已接入的 Agent，用户也可直接进入任一编码会话。

```mermaid
flowchart TB
    U["用户"]
    subgraph TALK["会话层"]
        direction LR
        D["Dot"]
        A["AGY"]
    end
    M["TruE-mcp：通信、上下文、任务与回执"]
    subgraph CODE["编码层（重开发层）"]
        direction LR
        C["Codex"]
        L["Claude Code"]
        R["ChatGPT Chat / Dot + RDC"]
        V["Verdent"]
    end
    U <--> D
    U <--> A
    D <--> M
    A <--> M
    M <--> C
    M <--> L
    M <--> R
    M <--> V
    U <-->|直接发消息、看回复| CODE
```

### 三种典型使用场景

#### 1. Dot 操控项目，也能启动 12 个 Chat 并行开发

平时只给 Dot 发消息，让它跟进 Codex、Claude Code、Verdent 等项目，读取进度、分发下一步任务并汇总结果。也可以让 Dot 启动 12 个普通 Chat，各自通过 RDC 在独立工作区直接编写代码、运行测试，Dot 负责拆分任务与收回结果。这条路径不调用 Codex，因此不占用 Codex 任务额度；仍受 Chat 自身额度和并发限制约束。

#### 2. 和 AGY 聊项目，再由它指挥 Codex 长程推进

与 AGY 讨论目标、方案和验收条件。AGY 沿用项目已有的 Codex 长期 Session，分阶段交代开发任务，读取回复、测试与提交，再安排下一步。调研可交给 ChatGPT；不紧急、重质量的开发可交给 Verdent。上下文和回执随任务保留，省去用户反复转述。

#### 3. 直接进入 Codex，或亲自指导其他编码 Agent

深度开发时直接进入 Codex 的长期 Session，亲自发消息、看回复、调整实现。也可以直接使用 Claude Code、Verdent，或通过 RDC 开发的 ChatGPT Chat／Dot。保留原会话与任务编号；Dot、AGY 或其他 Agent 再次接手前，先同步最新人工指令和正在执行的任务。Codex 也可调用其他已接入 Agent。

| 层次 | Agent | 推荐默认职责 |
| --- | --- | --- |
| 会话层 | Dot | 日常默认入口、手机沟通与电脑操作、跨项目跟进 |
| 会话层 | AGY | 项目讨论、规划、长程推进和验收 |
| 编码层（重开发层） | Codex | 高强度或紧急编码；用户可直接进入长期 Session 指导开发 |
| 编码层（重开发层） | Claude Code | 项目开发、重构、测试；支持用户直接指导 |
| 编码层（重开发层） | ChatGPT Chat / Dot + RDC | 通过电脑连接直接开发、测试和并行处理独立任务 |
| 编码层（重开发层） | Verdent | 不紧急、重质量的大规模开发 |

ChatGPT 也可承担科研、文献调研和独立审计；Gemini 可提供独立分析及多模态研究。上述分工只是调度偏好。基于我的体验，Verdent 交付质量高但较慢，因此优先承担不紧急的重开发。优先复用现有项目 Session 及负责人；否则根据任务范围、紧急程度、在线状态、权限、历史质量、耗时和剩余额度选择。优先将已授权工作分配到合适的现有订阅额度；读取不到额度时如实标记。尊重用户明确指定的 Agent，不静默替换。

**To-All 指有授权的点对点协作，而非广播或无限访问。** 建议维护共享 Session 登记表，包括 provider、原生会话 ID 或已核实的 URL、主机、工作区、项目、负责人、状态与最近确认的对话轮次。同一逻辑任务跨交接沿用 task ID，每次发送使用稳定 request ID；记录父任务、转派深度、验收条件和证据。同一 worktree 只允许一个写入者；防止循环派单与重复扇出，明确移交负责人。用户可直接指导任一长期 Session，继续派单前须同步最新人工指令和进行中的任务。读取实际回复和项目产物后才能验收。登记表及日志仅保存在私有环境。

### 当前实现与扩展目标

| 接口或能力 | 公开版状态 |
| --- | --- |
| 查询适配器、提交一轮任务、查询状态、分页读事件 | `capabilities`、`start`、`status`、`read` |
| 本地测试适配器 / 可选只读 Codex 调用 | 已提供 |
| 继续已知 Codex Session | 实验性 `thread_id` 支持，仅返回桥接捕获的轮次 |
| Dot、AGY、Claude Code、ChatGPT Chat／Dot + RDC、Verdent 等通道 | 接入配方与目标架构，未内置完整适配器 |
| Dot 启动 12 个 Chat 并行开发 | 目标场景，公开版尚无 12 路并发验收记录 |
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
- Dot、普通 ChatGPT Chat、Chat／Dot + RDC 编码、Claude Code、Verdent、Antigravity / Gemini 接入指南；它们不是可互换的 provider API，公开版未内置这些适配器。
- T3 Code 架构对比以及从本地原型演进到持久化 provider 服务的建议，不复制外部源码。

## 原生产品与订阅

接入设计围绕各产品支持的原生 UI、官方 CLI 和 MCP 展开，沿用原有账号、授权与订阅额度。网页产品通过获准的界面操作；当前内置 Codex 适配器使用官方 CLI。项目不提取登录凭据、不把订阅反向代理成模型 API，也不绕过额度或访问限制。

**通过 UI 操作并不自动代表符合所有服务条款。** 例如，[Antigravity 条款第 6 节](https://antigravity.google/terms)允许通过受支持接口调用未修改的官方 harness；[OpenAI 使用条款](https://openai.com/policies/terms-of-use/)仍对自动提取内容、绕过限制等行为作出约束。每条通道应按对应产品的当前条款配置。

文中的 500 美元订阅、对话额度和质量／速度偏好描述的是作者自己的配置与体验。[Dot 的额度说明](https://learn.chatgpt.com/docs/dots#access)也区分对话和它派发的 Work／Codex 任务；后者仍使用相应产品额度。

## 导出一个完整可访问的 ChatGPT 对话

从官方渠道下载自己的数据导出后，运行 `python3 scripts/export_chatgpt_thread.py --input conversations.json --id EXACT_CONVERSATION_ID --out selected-thread.json`（也支持 ZIP）。脚本只选择一条原生会话记录，保留消息图、分支、ID 及附件引用，不复制其他会话或附件二进制文件。结果仅供私有使用。脚本不能证明导出中包含已删除轮次或 provider 未提供的附件。
