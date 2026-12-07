# mcp-true

简体中文 | [English](README.en.md)

我有很多token来源和订阅。如何丝滑地协作起来？Gemini说话更humanize，Dot可以在手机上操纵电脑，Codex我有500刀的订阅，ChatGPT的Chat和Dot有免费的额度。
直接给每种agent UI发送消息太麻烦了，我希望仅通过Dot来操纵一切，我自己micromanage的时候会用Codex，我希望这3种入口可以调动其他所有，并且用光订阅的额度。
这exactly就是MCP做的事情，今年年初的OpenClaw就想做这个，但是模型能力还不够——现在足够了（Dot王朝了）。

## 架构和使用方式

Skill 名称为 [`mcp-true`](skills/mcp-true/SKILL.md)。它是一个 all-to-all 系统：每个 agent 既能发起调用，也能被调用，没有中心 head。所有 agent 都用同一个命令 `a2a` 互相调用。

```mermaid
flowchart LR
    U["用户"]
    subgraph ALL["all：每个 agent 既是发起方也是接收方"]
        direction LR
        D["Dot"]
        A["Antigravity"]
        LO["Lor"]
        C["Codex"]
        L["Claude Code"]
        V["Verdent"]
        R["ChatGPT Chat / Gemini（+RDC）"]
    end
    X["a2a：统一调用 · 注册表 agents/*.md · 账本与回执"]
    U <--> ALL
    D & A & LO & C & L & V & R <--> X
```

渐进式披露，三层：

1. `a2a list`：列出当前调用方能调用的 agent、各自支持的操作和适用场景。
2. `a2a show <agent>`：显示某个 agent 的调用命令和接收规则，以及当前调用方作为发起方要注意的事项。每个 agent 对应一个文件 [`skills/mcp-true/agents/<id>.md`](skills/mcp-true/agents/INDEX.md)。
3. `a2a new|send|status|read|sessions <agent> …`：调用命令对所有 agent 都一样，底层由各 agent 文件声明的适配器执行。

新增 agent 只需添加一个文件，`SKILL.md` 不用改。每个人可以在本机私有目录 `~/.local/share/mcp-true/` 里定制自己的 all，包括启用或停用 agent、为不同调用方设置不同名单、覆盖路由、添加私有 agent。

所有本地 agent 共用一个 skills 目录 `~/.agents/skills`。`a2a skills sync` 会把它链接到 Claude Code、Codex、Antigravity、Verdent 各自的 skills 目录，Lor 直接读取这个目录。`a2a skills autosync` 会在这个目录变化时自动同步。安装方法见 [setup.md](skills/mcp-true/references/setup.md)。

### 开发依据的3种使用场景（欢迎开发者补充）

1. 从Dot分发任务，可以同时操纵所有的进程，比如说Codex，agy，Verdent。同时也可以启动12个ChatGPT Pro Session来作为subagents。ChatGPT，Dot，Gemini都配备了Remote Desktop Commander，分别可以操作我的电脑。

2. 从agy出发，多轮对话，讨论一个项目的设计，并且写出设计草案（agy写文档比较humanize）。然后让agy操纵Codex来进行重开发

3. 从Codex出发，我直接参与micromanage，多轮对话开发一个项目。项目内容发送给Dot让它知道我在做什么（当然我也可以直接让Dot查Codex的对应项目），后续项目稳定了，可以让agy或者Dot来持续监督Codex的执行。（Codex的Goal又耗费token又不好用）
