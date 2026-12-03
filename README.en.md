# mcp-true

[简体中文](README.md) | English

I have many sources of tokens and subscriptions. How can they work together smoothly? Gemini feels more human to talk to, Dot can control my computer from my phone, I have a $500 Codex subscription, and ChatGPT Chat and Dot have free allowances.
Messaging every agent UI directly is too much trouble. I want to control everything through Dot and use Codex when I micromanage. I want all three entry points to be able to call all the others and use up my subscription allowances.
This is exactly what MCP does. OpenClaw wanted to do this at the beginning of the year, but the models were not capable enough—now they are (the Dot dynasty is here).

## Architecture and usage

The skill is named [`mcp-true`](skills/mcp-true/SKILL.md), and the implementation architecture is shown below:

```mermaid
flowchart TB
    U["User"]
    subgraph TALK["Conversation layer"]
        direction LR
        D["Dot"]
        A["Antigravity"]
    end
    M["mcp-true: communication, context, tasks and receipts"]
    subgraph CODE["Coding layer (heavy development)"]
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
    U <-->|Send messages and read replies directly| CODE
```

### Three use cases guiding development (developer contributions welcome)

1. Start from Dot to dispatch tasks and control all the processes at once, such as Codex, agy and Verdent. It can also launch 12 ChatGPT Pro sessions as subagents. ChatGPT, Dot and Gemini each have Remote Desktop Commander and can operate my computer.

2. Start from agy, discuss a project's design over multiple turns and write a design draft (agy writes more humanized documents). Then have agy direct Codex on heavy development.

3. Start from Codex, where I micromanage a project through multiple rounds of development. Send the project context to Dot so it knows what I am doing (or I can ask Dot to inspect the corresponding Codex project). Once the project is stable, let agy or Dot keep supervising Codex. (Codex Goal burns tokens and does not work well for me.)
