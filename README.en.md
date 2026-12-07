# mcp-true

[简体中文](README.md) | English

I have many sources of tokens and subscriptions. How can they work together smoothly? Gemini feels more human to talk to, Dot can control my computer from my phone, I have a $500 Codex subscription, and ChatGPT Chat and Dot have free allowances.
Messaging every agent UI directly is too much trouble. I want to control everything through Dot and use Codex when I micromanage. I want all three entry points to be able to call all the others and use up my subscription allowances.
This is exactly what MCP does. OpenClaw wanted to do this at the beginning of the year, but the models were not capable enough—now they are (the Dot dynasty is here).

## Architecture and usage

The skill is named [`mcp-true`](skills/mcp-true/SKILL.md). It is all-to-all: every agent can call and be called, and there is no central head. Agents call each other with one command, `a2a`.

```mermaid
flowchart LR
    U["User"]
    subgraph ALL["all: every agent is both caller and callee"]
        direction LR
        D["Dot"]
        A["Antigravity"]
        LO["Lor"]
        C["Codex"]
        L["Claude Code"]
        V["Verdent"]
        R["ChatGPT Chat / Gemini (+RDC)"]
    end
    X["a2a: one calling convention · registry agents/*.md · ledger and receipts"]
    U <--> ALL
    D & A & LO & C & L & V & R <--> X
```

Details are disclosed in three steps:

1. `a2a list` shows which agents this caller can use, the operations each supports, and what each is best for.
2. `a2a show <agent>` shows how to call one agent and its receiving rules, plus notes for the current caller. Each agent has one file, [`skills/mcp-true/agents/<id>.md`](skills/mcp-true/agents/INDEX.md).
3. `a2a new|send|status|read|sessions <agent> …` works the same way for every agent; the adapter declared in that agent's file does the work.

Adding an agent means adding one file; `SKILL.md` stays unchanged. Each person can customize their own "all" in the private directory `~/.local/share/mcp-true/`: enable or disable agents, give each caller its own peer list, override routes, or add private agents.

All local agents share one skills directory, `~/.agents/skills`. `a2a skills sync` links it into the skills directories of Claude Code, Codex, Antigravity and Verdent; Lor reads it directly. `a2a skills autosync` syncs again whenever that directory changes. See [setup.md](skills/mcp-true/references/setup.md) for installation.

### Three use cases guiding development (developer contributions welcome)

1. Start from Dot to dispatch tasks and control all the processes at once, such as Codex, agy and Verdent. It can also launch 12 ChatGPT Pro sessions as subagents. ChatGPT, Dot and Gemini each have Remote Desktop Commander and can operate my computer.

2. Start from agy, discuss a project's design over multiple turns and write a design draft (agy writes more humanized documents). Then have agy direct Codex on heavy development.

3. Start from Codex, where I micromanage a project through multiple rounds of development. Send the project context to Dot so it knows what I am doing (or I can ask Dot to inspect the corresponding Codex project). Once the project is stable, let agy or Dot keep supervising Codex. (Codex Goal burns tokens and does not work well for me.)
