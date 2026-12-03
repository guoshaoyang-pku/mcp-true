---
name: mcp-true
description: Coordinate authorized To-All collaboration among Dot, Antigravity, Codex, Claude Code, ChatGPT Chat, Verdent and Gemini using an authorized local agent bridge. Use for multi-agent handoff, proving delivery, resuming an exact conversation, or exporting a complete transcript. Do not use for account setup, bypassing access controls, or publishing transcripts.
---

# mcp-true

## Local setup

If the operator has supplied `~/.local/share/mcp-true/local-runtime.md`, read it for configured gateways, private paths and machine-specific instructions before dispatch. Verify those settings against current tool capabilities. Keep that file private and preserve existing gateway and session identities.

## Collaboration policy

Dot, Antigravity (agy) and Codex are peer entry points: the current conversation may initiate work with any authorized adapter; never require a central head. Dot and agy form the conversation layer. The coding layer includes Codex, Claude Code, Verdent, and ChatGPT Chat / Dot / Gemini with Remote Desktop Commander (RDC). These are roles: Dot can coordinate a project or develop directly through RDC. Default to Dot for personal and cross-project follow-up, agy for long-running project management, Codex for intensive/urgent coding, Claude Code for implementation and testing, and Verdent for less urgent quality-oriented development. ChatGPT and Gemini can do research or direct coding through an available RDC connection. Prefer the existing project owner and native session, honor explicit choices and check real worker readiness, permissions and budget. These are recommendations, not bundled full-mesh capabilities.

For parallel Chat development, each worker needs its own verified conversation, working computer connection, authorized scope, isolated workspace and task/receipt IDs. Dispatch only within observed availability and concurrency limits. Twelve Chats is a target workflow, not a validated public capacity. If the user chooses this route to preserve Codex allowance, have Chat execute directly through RDC; do not delegate that work to Codex or Work.

Use a shared private session/task registry when available. Record logical task ID, owner, native session, host, worktree, parent task, delegation depth and acceptance evidence. Use one writer per worktree, avoid self-delegation and cyclic fan-out, and transfer ownership explicitly. If a human directly steers a persistent session, reconcile the latest human turn before another automated send. Do not silently switch providers or retry ambiguous sends with new IDs. Check capabilities before dispatch; report unsupported routes.

## Dispatch and evidence

1. Record host, provider, real project/task, allowed scope and a unique `request_id`. A retry of the same operation reuses the same ID and unchanged parameters. A follow-up gets a new ID and the same verified provider thread ID. An ambiguous send is read-only until reconciled.
2. Prefer an official session/CLI adapter. For a product without one, use the user's default browser in the background: `scripts/default_browser.py open <url>` opens it without activating the browser, `read <url>` returns the tab's visible text without focus. No dedicated profile is needed. Respect an existing draft or running turn; do not submit to another tab, switch Chat to Work, or dismiss authentication/verification.
3. Verify three different things: the bridge accepted a request; the provider received it; the task actually completed. Record the provider's native thread/message ID where available, a terminal event or exact final reply, and separate tests/PR/files for the task result.
4. For reads, resolve a user-supplied exact thread URL or provider ID. Page all event cursors, not just what is visible on screen. If only a tail, active branch, or current turn is available, say so. Do not export unrelated chats, credentials, browser profiles or local databases.
5. Read [setup and implementation status](references/setup.md) for installation and current capabilities, and the [provider runbook](references/providers.md) for the adapter and export path. The included public MCP is local stdio; it ships a fixture and an opt-in read-only Codex CLI adapter. Browser, RDC coding, Claude Code, Verdent and Antigravity paths are reference integration recipes, not bundled accounts or automatic login.
