# TruE-mcp

[简体中文](README.md) | English

I have many sources of tokens and subscriptions. How can they work together smoothly? Gemini feels more human to talk to, Dot can control my computer from my phone, I have a $500 Codex subscription, and ChatGPT Chat and Dot have free allowances.
Messaging every agent UI directly is too much trouble. I want to control everything through Dot and use Codex when I micromanage. I want all three entry points to be able to call all the others and use up my subscription allowances.
This is exactly what MCP does. OpenClaw wanted to do this at the beginning of the year, but the models were not capable enough—now they are (the Dot dynasty is here).

## Start with one skill

Load the [TruE-mcp collaboration skill](skills/neon-agent-bridge/SKILL.md) and its reference files through the skill mechanism supported by your chosen product. It gives agents a common set of roles, calling instructions and receipt rules. The compatible installation name remains `neon-agent-bridge`.

Connect the MCP service or computer access available to that entry point, inspect `capabilities()`, and configure each route using the [provider guide](skills/neon-agent-bridge/references/providers.md). The skill supplies instructions; execution also needs configured tools, account authorization and a working adapter. The public package currently includes the fixture and an experimental read-only Codex route, with integration recipes for the other products.

## Recommended architecture: To-All collaboration

In the target architecture, Dot and AGY form the **conversation layer**. Codex, Claude Code, Verdent, and ChatGPT Chat / Dot with Remote Desktop Commander (RDC) form the **coding layer (heavy development)**. These are roles: Dot can hold the user conversation and also develop directly through RDC. Dot, AGY and Codex can each call any other authorized, connected agent through mcp. The user can also enter any coding session directly.

```mermaid
flowchart TB
    U["User"]
    subgraph TALK["Conversation layer"]
        direction LR
        D["Dot"]
        A["AGY"]
    end
    M["TruE-mcp: communication, context, tasks and receipts"]
    subgraph CODE["Coding layer (heavy development)"]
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
    U <-->|Send messages and read replies directly| CODE
```

### Three typical workflows

#### 1. Dot manages projects or starts 12 Chats for parallel development

Message Dot to follow Codex, Claude Code and Verdent projects, read progress, dispatch the next tasks and collect results. Alternatively, have Dot start 12 ordinary Chats, each writing code and running tests through RDC in an isolated workspace, while Dot splits the work and collects results. This route does not call Codex, so it does not use Codex task allowance; Chat's own usage and concurrency limits still apply.

#### 2. Discuss a project with AGY, then let it direct long-running Codex work

Discuss goals, design and acceptance criteria with AGY. It reuses the project's existing long-running Codex session, sends development tasks in stages, reads replies, tests and commits, and schedules the next step. ChatGPT can handle research; Verdent can take less urgent work where quality matters. Context and receipts stay with the task, so the user does not have to relay every exchange.

#### 3. Work deeply in Codex or directly steer another coding agent

Enter a persistent Codex session to send messages, read replies and guide implementation yourself. You can also work directly with Claude Code, Verdent, or ChatGPT Chat / Dot developing through RDC. Keep the original session and task IDs. Before Dot, AGY or another agent resumes coordination, it reconciles the latest human instructions and in-flight tasks. Codex can also call other connected agents.

| Layer | Agent | Recommended default responsibility |
| --- | --- | --- |
| Conversation | Dot | Everyday entry point, mobile conversation and computer access, cross-project follow-up |
| Conversation | AGY | Project discussion, planning, long-running delivery and acceptance |
| Coding (heavy development) | Codex | Intensive or urgent implementation; persistent sessions the user can steer directly |
| Coding (heavy development) | Claude Code | Project development, refactoring and testing; direct user guidance |
| Coding (heavy development) | ChatGPT Chat / Dot + RDC | Direct development, testing and parallel independent tasks through computer access |
| Coding (heavy development) | Verdent | Less urgent, quality-oriented substantial implementation |

ChatGPT can also handle research, literature review and independent verification; Gemini can provide independent analysis and multimodal research. These are routing preferences. In my experience, Verdent delivers high-quality work but takes longer, so I favor it for substantial development that is less urgent. Prefer the existing project session and its owner; otherwise choose by scope, urgency, availability, permissions, observed quality, latency and remaining budget. Prefer suitable allowances in existing subscriptions for authorized work; mark unavailable quota information as unknown. Honor explicit provider choices. Do not silently substitute another provider.

**To-All means authorized point-to-point collaboration, not broadcast or unrestricted access.** Maintain a shared registry of provider, native session ID or verified URL, host, workspace, project, owner, status and latest acknowledged turn. Use one logical task ID across handoffs and a stable request ID per send; record parent/delegation depth, acceptance criteria, and evidence. Keep one writer per worktree. Prevent self-delegation loops and repeated fan-out; transfer ownership explicitly. The operator may directly steer any persistent session: reconcile its latest human instructions and in-flight work before further dispatch. Read replies and project artifacts before treating work as accepted. Keep registry and journals private.

### What is implemented versus proposed

| Interface | Public implementation |
| --- | --- |
| Inspect adapters, submit a turn, query status, page captured events | `capabilities`, `start`, `status`, `read` |
| New fixture / opt-in read-only Codex turn | Included |
| Continue a known Codex session | Experimental `thread_id` support; only captured turns are returned |
| Dot, AGY, Claude Code, ChatGPT Chat / Dot + RDC, Verdent and other routes | Integration recipes and target architecture, not a complete set of bundled adapters |
| Dot starts 12 Chats for parallel development | Target workflow; no public validation of 12 concurrent workers |
| Unified session listing, cancellation, cross-provider resume, quota inspection and automatic routing, shared registry and human-steering synchronization | Recommended extensions, not implemented in this public sample |

For a production bridge, normalize create/send/read/list/status/cancel behind provider adapters, with explicit capability checks. Unsupported operations must return an explicit unsupported state. Never claim provider delivery from a queue receipt alone. Prefer native session APIs or supported CLI; use authorized browser control only when necessary. No automatic credentials transfer or login is required by the architecture.

## Run

Compatibility: existing MCP service identifiers, skill paths and state paths retain their legacy names to avoid breaking configured clients. Neon refers only to the AGY agent/model.

Use Python 3.11+ and run `./setup.sh`. Point your MCP client at this repository's absolute paths:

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

`capabilities()` lists adapters. Run `start(request_id="demo-1", prompt="hello")` to use the fixture (no network, model, or browser). Call `status("demo-1")`, then `read("demo-1", after=0, limit=50)`. Continue at `next_after` if `has_more` is true. The same ID and parameters read the existing receipt; a changed request cannot use that ID. An interrupted reservation is not retried automatically.

To enable the included **experimental Codex adapter**, set `NEON_CODEX_CWD` to one explicitly approved local workspace; optionally set `NEON_CODEX_BIN`. Invoke `start(..., adapter="codex")` only from a trusted local MCP client. Prompts and native events may contain private material. Keep the SQLite state private. This service is local stdio, not a public multi-tenant daemon. It never starts an authenticated browser, changes a provider's login, or transfers agent state to another machine.

[Reusable skill](skills/neon-agent-bridge/SKILL.md) · [Provider and complete-history runbook](skills/neon-agent-bridge/references/providers.md)

## What's included

- Tested fixture, durable idempotency, status and event pagination.
- Codex read-only CLI adapter with synthetic native-receipt tests; it does not import old Codex threads.
- Integration recipes for Dot, ChatGPT ordinary Chat, Chat / Dot + RDC coding, Claude Code, Verdent and Antigravity/Gemini. These are not interchangeable with a provider API and are not bundled adapters in this public sample.
- T3 Code comparison and a path from this local prototype to a persistent provider service. No external source is copied.

## Native products and subscriptions

The integration design uses each product's supported native UI, official CLI and MCP interfaces, with the original account, permissions and subscription allowance. Web products use authorized UI interaction; the bundled Codex adapter uses the official CLI. The project does not extract login credentials, turn subscriptions into a reverse-proxied model API, or bypass usage and access limits.

**UI interaction alone does not establish compliance with every service's terms.** For example, [section 6 of the Antigravity terms](https://antigravity.google/terms) permits the unmodified official harness through supported interfaces, while the [OpenAI Terms of Use](https://openai.com/policies/terms-of-use/) restrict activities such as automated content extraction and bypassing limits. Configure each route according to the applicable product's current terms.

The $500 subscription, conversation allowances and quality/speed preferences above describe the author's own setup and experience. [Dot's usage documentation](https://learn.chatgpt.com/docs/dots#access) also distinguishes conversations from delegated Work/Codex tasks, which still use their respective product allowances.

## Export one complete accessible ChatGPT history

After downloading your own official data export, run `python3 scripts/export_chatgpt_thread.py --input conversations.json --id EXACT_CONVERSATION_ID --out selected-thread.json` (ZIP is also accepted). This selects exactly one native record and preserves its message graph, branches, IDs and attachment references. It never copies other conversations or attachment binaries. Results are private. This script does not prove the provider export contains deleted turns or attachments not supplied by the provider.
