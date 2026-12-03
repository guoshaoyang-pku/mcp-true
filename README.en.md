# TruE-mcp

[简体中文](README.md) | English

A small, local MCP boundary for multi-agent work: start once, verify with provider evidence, read captured events by cursor. The CLI/provider is the transport; MCP exposes the same contract to different heads.

## Recommended architecture: To-All collaboration

TruE-mcp (mcp for short) is a shared communication and coordination layer, not a mandatory central head. The operator can talk directly to Dot, Antigravity (AGY Neon), or long-running Codex sessions. Each can initiate collaboration with any authorized provider, including the other two, without routing every request through Dot.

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
| Dot | Daily conversation, personal priorities, cross-project follow-up |
| AGY Neon | Project discussion, planning, long-running project delivery and acceptance |
| Codex | Intensive or urgent implementation; persistent sessions the operator can enter directly |
| Verdent | Less urgent, quality-oriented substantial implementation |
| ChatGPT Chat / Pro | Research, literature review, reasoning and independent verification |
| Gemini | Additional independent analysis and multimodal research |

These are routing preferences, not restrictions on who may initiate work. Prefer the existing project session and its owner; otherwise choose by scope, urgency, availability, permissions, observed quality, latency and remaining budget. Honor explicit provider choices. Do not silently substitute another provider.

**To-All means authorized point-to-point collaboration, not broadcast or unrestricted access.** Maintain a shared registry of provider, native session ID or verified URL, host, workspace, project, owner, status and latest acknowledged turn. Use one logical task ID across handoffs and a stable request ID per send; record parent/delegation depth, acceptance criteria, and evidence. Keep one writer per worktree. Prevent self-delegation loops and repeated fan-out; transfer ownership explicitly. The operator may directly steer any persistent session: reconcile its latest human instructions and in-flight work before further dispatch. Read replies and project artifacts before treating work as accepted. Keep registry and journals private.

### What is implemented versus proposed

| Interface | Public implementation |
| --- | --- |
| Inspect adapters, submit a turn, query status, page captured events | `capabilities`, `start`, `status`, `read` |
| New fixture / opt-in read-only Codex turn | Included |
| Continue a known Codex session | Experimental `thread_id` support; only captured turns are returned |
| Dot, AGY and other provider-to-provider messaging | Integration design, not a bundled full mesh |
| Unified session listing, cancellation, cross-provider resume, automatic routing, shared registry and human-steering synchronization | Recommended extensions, not implemented in this public sample |

For a production bridge, normalize create/send/read/list/status/cancel behind provider adapters, with explicit capability checks. Unsupported operations must return an explicit unsupported state. Never claim provider delivery from a queue receipt alone. Prefer native session APIs or supported CLI; use authorized browser control only when necessary. No automatic credentials transfer or login is required by the architecture.

## Run

Compatibility: existing MCP service identifiers, skill paths and state paths retain their legacy names to avoid breaking configured clients. Neon refers only to the AGY agent/model.

Use Python 3.11+ and run `./setup.sh`. Point your MCP client at this repository's absolute paths:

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

`capabilities()` lists adapters. Run `start(request_id="demo-1", prompt="hello")` to use the fixture (no network, model, or browser). Call `status("demo-1")`, then `read("demo-1", after=0, limit=50)`. Continue at `next_after` if `has_more` is true. The same ID and parameters read the existing receipt; a changed request cannot use that ID. An interrupted reservation is not retried automatically.

To enable the included **experimental Codex adapter**, set `NEON_CODEX_CWD` to one explicitly approved local workspace; optionally set `NEON_CODEX_BIN`. Invoke `start(..., adapter="codex")` only from a trusted local MCP client. Prompts and native events may contain private material. Keep the SQLite state private. This service is local stdio, not a public multi-tenant daemon. It never starts an authenticated browser, changes a provider's login, or transfers agent state to another machine.

[Reusable skill](skills/neon-agent-bridge/SKILL.md) · [Provider and complete-history runbook](skills/neon-agent-bridge/references/providers.md)

## What's included

- Tested fixture, durable idempotency, status and event pagination.
- Codex read-only CLI adapter with synthetic native-receipt tests; it does not import old Codex threads.
- Integration recipes for Dot, ChatGPT ordinary Chat, Verdent and Antigravity/Gemini. These are not interchangeable with a provider API and are not bundled adapters in this public sample.
- T3 Code comparison and a path from this local prototype to a persistent provider service. No external source is copied.

## Export one complete accessible ChatGPT history

After downloading your own official data export, run `python3 scripts/export_chatgpt_thread.py --input conversations.json --id EXACT_CONVERSATION_ID --out selected-thread.json` (ZIP is also accepted). This selects exactly one native record and preserves its message graph, branches, IDs and attachment references. It never copies other conversations or attachment binaries. Results are private. This script does not prove the provider export contains deleted turns or attachments not supplied by the provider.
