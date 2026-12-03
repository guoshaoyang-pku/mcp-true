# mcp-true

简体中文 | [English](README.en.md)

我有很多token来源和订阅。如何丝滑地协作起来？Gemini说话更humanize，Dot可以在手机上操纵电脑，Codex我有500刀的订阅，ChatGPT的Chat和Dot有免费的额度。
直接给每种agent UI发送消息太麻烦了，我希望仅通过Dot来操纵一切，我自己micromanage的时候会用Codex，我希望这3种入口可以调动其他所有，并且用光订阅的额度。
这exactly就是MCP做的事情，今年年初的OpenClaw就想做这个，但是模型能力还不够——现在足够了（Dot王朝了）。

## 架构和使用方式

Skill 名称为 [`mcp-true`](skills/mcp-true/SKILL.md)，具体实现架构如下：

```mermaid
flowchart TB
    U["用户"]
    subgraph TALK["会话层"]
        direction LR
        D["Dot"]
        A["Antigravity"]
    end
    M["mcp-true：通信、上下文、任务与回执"]
    subgraph CODE["编码层（重开发层）"]
        direction LR
        C["Codex"]
        L["Claude Code"]
        R["ChatGPT Chat / Dot / Gemini + RDC"]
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

### 开发依据的3种使用场景（欢迎开发者补充）

1. 从Dot分发任务，可以同时操纵所有的进程，比如说Codex，agy，Verdent。同时也可以启动12个ChatGPT Pro Session来作为subagents。ChatGPT，Dot，Gemini都配备了Remote Desktop Commander，分别可以操作我的电脑。

2. 从agy出发，多轮对话，讨论一个项目的设计，并且写出设计草案（agy写文档比较humanize）。然后让agy操纵Codex来进行重开发

3. 从Codex出发，我直接参与micromanage，多轮对话开发一个项目。项目内容发送给Dot让它知道我在做什么（当然我也可以直接让Dot查Codex的对应项目），后续项目稳定了，可以让agy或者Dot来持续监督Codex的执行。（Codex的Goal又耗费token又不好用）
