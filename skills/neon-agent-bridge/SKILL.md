---
name: neon-agent-bridge
description: Coordinate authorized To-All collaboration among Dot, Antigravity, Codex, ChatGPT Chat, Verdent and Gemini using an authorized local agent bridge. Use for multi-agent handoff, proving delivery, resuming an exact conversation, or exporting a complete transcript. Do not use for account setup, bypassing access controls, or publishing transcripts.
---

# TruE-mcp agent collaboration

## Collaboration policy

Dot, AGY Neon and Codex are peer entry points: the current conversation may initiate work with any authorized adapter; never require a central head. Default to Dot for personal and cross-project follow-up, AGY for long-running project management, Codex for intensive/urgent coding, Verdent for less urgent quality-oriented development, ChatGPT for research, Gemini for independent analysis. Prefer the existing project owner and native session, honor explicit choices and check real worker readiness, permissions and budget. These are recommendations, not bundled full-mesh capabilities.

Use a shared private session/task registry when available. Record logical task ID, owner, native session, host, worktree, parent task, delegation depth and acceptance evidence. Use one writer per worktree, avoid self-delegation and cyclic fan-out, and transfer ownership explicitly. If a human directly steers a persistent session, reconcile the latest human turn before another automated send. Do not silently switch providers or retry ambiguous sends with new IDs. Check capabilities before dispatch; report unsupported routes.

## Dispatch and evidence

1. Record host, provider, real project/task, allowed scope and a unique `request_id`. A retry of the same operation reuses the same ID and unchanged parameters. A follow-up gets a new ID and the same verified provider thread ID. An ambiguous send is read-only until reconciled.
2. Prefer an official session/CLI adapter. Use a supported browser control on a signed-in profile only for a product without a usable session API. Respect an existing draft or running turn; do not submit to another tab, switch Chat to Work, or dismiss authentication/verification.
3. Verify three different things: the bridge accepted a request; the provider received it; the task actually completed. Record the provider's native thread/message ID where available, a terminal event or exact final reply, and separate tests/PR/files for the task result.
4. For reads, resolve a user-supplied exact thread URL or provider ID. Page all event cursors, not just what is visible on screen. If only a tail, active branch, or current turn is available, say so. Do not export unrelated chats, credentials, browser profiles or local databases.
5. Read [provider runbook](references/providers.md) for the adapter and export path. The included public MCP is local stdio; it ships a fixture and an opt-in read-only Codex CLI adapter. Browser, Verdent and Antigravity paths are reference integration recipes, not bundled accounts or automatic login.
