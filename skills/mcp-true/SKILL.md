---
name: mcp-true
description: Coordinate authorized To-All collaboration among Dot, Antigravity, Codex, Claude Code, ChatGPT Chat, Verdent and Gemini using an authorized local agent bridge. Use for multi-agent handoff, Claude Code session history and reply subscriptions, proving delivery, resuming an exact conversation, or exporting a complete transcript. Do not use for account setup, bypassing access controls, or publishing transcripts.
---

# mcp-true

## Local setup

If the operator has supplied `~/.local/share/mcp-true/local-runtime.md`, read it for configured gateways, private paths and machine-specific instructions before dispatch. Verify those settings against current tool capabilities. Keep that file private and preserve existing gateway and session identities.

## Collaboration policy

Dot, Antigravity (agy) and Codex are peer entry points: the current conversation may initiate work with any authorized adapter; never require a central head. Dot and agy form the conversation layer. The coding layer includes Codex, Claude Code, Verdent, and ChatGPT Chat / Dot / Gemini with Remote Desktop Commander (RDC). These are roles: Dot can coordinate a project or develop directly through RDC. Default to Dot for personal and cross-project follow-up, agy for long-running project management, Codex for intensive/urgent coding, Claude Code for implementation and testing, and Verdent for less urgent quality-oriented development. ChatGPT and Gemini can do research or direct coding through an available RDC connection. Prefer the existing project owner and native session, honor explicit choices and check real worker readiness, permissions and budget. These are recommendations, not bundled full-mesh capabilities.

For parallel Chat development, each worker needs its own verified conversation, working computer connection, authorized scope, isolated workspace and task/receipt IDs. Dispatch only within observed availability and concurrency limits. Twelve Chats is a target workflow, not a validated public capacity. If the user chooses this route to preserve Codex allowance, have Chat execute directly through RDC; do not delegate that work to Codex or Work.

Use a shared private session/task registry when available. Record logical task ID, owner, native session, host, worktree, parent task, delegation depth and acceptance evidence. Use one writer per worktree, avoid self-delegation and cyclic fan-out, and transfer ownership explicitly. If a human directly steers a persistent session, reconcile the latest human turn before another automated send. Do not silently switch providers or retry ambiguous sends with new IDs. Check capabilities before dispatch; report unsupported routes.

## Codex: send now by default

For an existing Codex conversation, use ordinary **Send** when idle and **Steer** while a turn is running. **Queue is opt-in only when the user explicitly asks to wait.** This includes the `codex queue` command: never use it as the default send or as a fallback for a busy/locked thread. Inspect the actual send action before submitting. Where configurable, `desktop.followUpQueueMode = "steer"` is the intended default. Never assume a modifier shortcut means Steer: Cmd/Ctrl+Shift+Enter can invert the current mode and accidentally queue the message.

Verify the input was accepted into the intended active turn; a pending Queue item or a gateway `queued` receipt is not delivery. If the same authorized message was accidentally queued, use that item's Steer/send-now action after verifying its identity; do not type it again. Preserve unrelated queued messages.

A supported connection to the owning Codex app-server can use `turn/steer` with the exact `threadId` and current `expectedTurnId`. A fresh `codex exec`, a later `exec resume`, or a new gateway job cannot steer an already running UI turn. Use the existing session's supported send route; do not stop the running task merely to deliver an update.

## Claude Code: discover, read, subscribe, and live cross-session send

For CC conversation titles and contents, use `cc_list_sessions` and `cc_read_session`. Bind the selected Desktop session ID to its native CC UUID; a matching project or title alone is not enough. Read every requested page and saved segment. Use `cc_subscribe`, `cc_poll` and `cc_unsubscribe` to follow new replies, and `cc_subscriptions` to inspect saved subscriptions. The included `scripts/cc_sessions.py` supplies the same read/subscription operations when this caller has local process access but no `cc_*` tools.

To deliver a plain-text update or handoff to a **live local interactive Claude Code / Desktop Code session** (without stealing window focus or clobbering UI drafts), resolve its exact `sessionId` via `claude agents --json` and send via `scripts/cc_send.py --session-id <uuid> --message "..." --json` (uses official Claude Code `ListAgents` + `SendMessage` over local Unix domain sockets; verify `"status": "sent"` and a zero-error `SendMessage` `msg_id` receipt). Remember cross-session `SendMessage` delivers into the target session's native inbox (processed immediately when `idle`, or at its cross-session boundary when `busy`) and never bypasses permissions or executes slash commands. Never substitute a new CLI worker pretending to be that existing Desktop session.

## Antigravity peer conversations

Between Antigravity conversations in the same runtime, peer `send_message(Recipient="<conversation-id>", Message="...")` delivers messages natively across existing conversations (verify acceptance and peer ACK). For cold reads, inspect `<appDataDir>/brain/<conversation-id>/.system_generated/logs/transcript.jsonl` (or `ConversationService/GetConversation`).

An older `neon-workers` gateway may lack CC sending while these read/subscription operations are available. Do not infer one capability from the other. Follow the [Claude Code runbook](references/claude-code.md) for IDs, pagination, reply cursors, live `cc_send.py` delivery, and the supported local scope.

## Browser policy

Every web page, including ChatGPT, Dot, Gemini, authentication and reference pages, uses the user's existing native default browser and signed-in profile. Open in the background. Do not substitute a cloud browser, an automation browser, a dedicated profile, a headless instance, or another installed browser.

On macOS use `scripts/default_browser.py open <url>` for a background open and `read <exact-url>` for loaded visible text. The opener requests no activation; `status=requested` does not confirm a loaded page. When the default browser is already frontmost it returns `browser_frontmost` without opening, because a native URL-open can select a tab. Reuse an existing exact tab read-only, or use an adapter verified to create an inactive tab in that same default browser. Never briefly switch tabs/apps and then restore them. Other platforms and browser adapters must prove the same behavior before use. Keep authentication handoffs in the same browser; any foreground interaction must follow an explicit user request.

The reader supports Chrome and Safari only when they are the actual default browser. It never falls back to another browser, opens a missing tab, changes JavaScript permissions, or picks arbitrarily between duplicate URLs. An unconfirmed open must be inspected before retrying.

## Dispatch and evidence

1. Record host, provider, real project/task, allowed scope and a unique `request_id`. A retry of the same operation reuses the same ID and unchanged parameters. A follow-up gets a new ID and the same verified provider thread ID. An ambiguous send is read-only until reconciled.
2. Prefer an official session/CLI adapter. Any web step follows the browser policy above, including steps started by another agent or an existing gateway. Verify its opening behavior before dispatch; a legacy gateway configuration is not permission to launch a different browser or profile. Respect an existing draft or running turn; do not submit to another tab, switch Chat to Work, or dismiss authentication/verification.
3. Verify three different things: the bridge accepted a request; the provider received it; the task actually completed. Record the provider's native thread/message ID where available, a terminal event or exact final reply, and separate tests/PR/files for the task result.
4. For reads, resolve a user-supplied exact thread URL or provider ID. Page all event cursors, not just what is visible on screen. If only a tail, active branch, or current turn is available, say so. Do not export unrelated chats, credentials, browser profiles or local databases.
5. Read [setup and implementation status](references/setup.md) for installation and current capabilities, and the [provider runbook](references/providers.md) for the adapter and export path. The included public MCP is local stdio; it ships a fixture, an opt-in read-only Codex CLI adapter, local Claude Code session listing/history/reply subscriptions (`scripts/cc_sessions.py`), live local Claude Code cross-session delivery (`scripts/cc_send.py`), and `scripts/codex_send.py` for non-app-held Codex resume. RDC coding, Verdent, and live Codex app-server steering remain integration recipes; no accounts or automatic login are bundled.
