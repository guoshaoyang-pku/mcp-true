# TruE-mcp

[简体中文](README.md) | English

**I have several AI subscriptions and sources of tokens, and I want them to work together smoothly, use the allowances I already have, and save me from messaging every agent UI separately.**

In my experience, Gemini feels more natural to talk to, so I like it for project discussions. Dot lets me keep the conversation going and operate a connected computer from my phone. Codex is where I work directly on code, and I have bought a $500 subscription for it. My existing plans also include conversation allowances for ChatGPT Chat and Dot. Each product has its strengths; I want them in one workflow.

The workflow I want is simple: **talk to Dot for everyday work, discuss projects with AGY, and enter a long-running Codex session when I want to code hands-on.** All three entry points should be able to call the other connected agents: Codex for urgent, intensive coding; ChatGPT for research; Verdent for substantial development where quality matters more than speed. Context should travel with the task, results should return to the conversation I am using, and existing subscription allowances should go toward useful work.

**That is what TruE-mcp, or mcp for short, is being built to do: make existing agents and subscriptions work together.** The skill explains roles and delegation, the MCP service exposes tools, adapters operate the products, and captured task records and receipts stay local. The architecture below describes the intended workflow; see [What is implemented versus proposed](#what-is-implemented-versus-proposed) for the public implementation.

## Why now

[OpenClaw was already exploring a local personal agent reached through familiar chat apps in early 2026](https://openclaw.ai/blog/introducing-openclaw). My view is that the models at the time were not reliable enough for the work I wanted to delegate. They are now capable enough for me to start bringing this kind of collaboration into everyday work—the “Dot dynasty,” as I call it.

## Start with one skill

Load the [TruE-mcp collaboration skill](skills/neon-agent-bridge/SKILL.md) and its reference files through the skill mechanism supported by your chosen product. It gives agents a common set of roles, calling instructions and receipt rules. The compatible installation name remains `neon-agent-bridge`.

Connect the MCP service or computer access available to that entry point, inspect `capabilities()`, and configure each route using the [provider guide](skills/neon-agent-bridge/references/providers.md). The skill supplies instructions; execution also needs configured tools, account authorization and a working adapter. The public package currently includes the fixture and an experimental read-only Codex route, with integration recipes for the other products.

Once the relevant routes are connected, the intended interaction is:

> Take responsibility for this project. Reuse the existing Codex session for urgent coding, ask ChatGPT to research relevant methods, and give Verdent the substantial work that can wait. Pass along my constraints and the necessary context, record task IDs and receipts, and report the results here.

## Recommended architecture: To-All collaboration

In the target architecture, Dot is the everyday default, while AGY and Codex retain their own long-running conversations. Each entry point can collaborate with any other authorized, connected agent, including the other two. Tasks, context and receipts should carry over when the user takes over through a different entry point.

```mermaid
flowchart LR
    U[User] <--> D[Dot]
    U <--> A[AGY Neon]
    U <--> C[Codex sessions]
    D <--> N[TruE-mcp bridge and shared state]
    A <--> N
    C <--> N
    N <--> V[Verdent]
    N <--> P[ChatGPT]
    N <--> G[Gemini]
```

| Agent | Recommended default responsibility |
| --- | --- |
| Dot | Everyday entry point, mobile conversation and computer access, cross-project follow-up |
| AGY Neon | Project discussion, planning, long-running project delivery and acceptance |
| Codex | Intensive or urgent implementation; persistent sessions the operator can enter directly |
| Verdent | Less urgent, quality-oriented substantial implementation |
| ChatGPT Chat / Pro | Research, literature review, reasoning and independent verification |
| Gemini | Additional independent analysis and multimodal research |

These are routing preferences. In my experience, Verdent delivers high-quality work but takes longer, so I favor it for substantial development that is less urgent. Prefer the existing project session and its owner; otherwise choose by scope, urgency, availability, permissions, observed quality, latency and remaining budget. Prefer suitable allowances in existing subscriptions for authorized work; mark unavailable quota information as unknown. Honor explicit provider choices. Do not silently substitute another provider.

**To-All means authorized point-to-point collaboration, not broadcast or unrestricted access.** Maintain a shared registry of provider, native session ID or verified URL, host, workspace, project, owner, status and latest acknowledged turn. Use one logical task ID across handoffs and a stable request ID per send; record parent/delegation depth, acceptance criteria, and evidence. Keep one writer per worktree. Prevent self-delegation loops and repeated fan-out; transfer ownership explicitly. The operator may directly steer any persistent session: reconcile its latest human instructions and in-flight work before further dispatch. Read replies and project artifacts before treating work as accepted. Keep registry and journals private.

### What is implemented versus proposed

| Interface | Public implementation |
| --- | --- |
| Inspect adapters, submit a turn, query status, page captured events | `capabilities`, `start`, `status`, `read` |
| New fixture / opt-in read-only Codex turn | Included |
| Continue a known Codex session | Experimental `thread_id` support; only captured turns are returned |
| Dot, AGY and other provider-to-provider messaging | Integration design, not a bundled full mesh |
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
- Integration recipes for Dot, ChatGPT ordinary Chat, Verdent and Antigravity/Gemini. These are not interchangeable with a provider API and are not bundled adapters in this public sample.
- T3 Code comparison and a path from this local prototype to a persistent provider service. No external source is copied.

## Native products and subscriptions

The integration design uses each product's supported native UI, official CLI and MCP interfaces, with the original account, permissions and subscription allowance. Web products use authorized UI interaction; the bundled Codex adapter uses the official CLI. The project does not extract login credentials, turn subscriptions into a reverse-proxied model API, or bypass usage and access limits.

**UI interaction alone does not establish compliance with every service's terms.** For example, [section 6 of the Antigravity terms](https://antigravity.google/terms) permits the unmodified official harness through supported interfaces, while the [OpenAI Terms of Use](https://openai.com/policies/terms-of-use/) restrict activities such as automated content extraction and bypassing limits. Configure each route according to the applicable product's current terms.

The $500 subscription, conversation allowances and quality/speed preferences above describe the author's own setup and experience. [Dot's usage documentation](https://learn.chatgpt.com/docs/dots#access) also distinguishes conversations from delegated Work/Codex tasks, which still use their respective product allowances.

## Export one complete accessible ChatGPT history

After downloading your own official data export, run `python3 scripts/export_chatgpt_thread.py --input conversations.json --id EXACT_CONVERSATION_ID --out selected-thread.json` (ZIP is also accepted). This selects exactly one native record and preserves its message graph, branches, IDs and attachment references. It never copies other conversations or attachment binaries. Results are private. This script does not prove the provider export contains deleted turns or attachments not supplied by the provider.
