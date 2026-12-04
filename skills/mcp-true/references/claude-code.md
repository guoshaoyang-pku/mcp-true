# Claude Code conversations and reply subscriptions

## Scope and identity

Use the included MCP tools or `scripts/cc_sessions.py` to list and read CC conversations saved on the configured computer. Listing joins official SDK session metadata with local Claude Desktop Code metadata so the Desktop title and its stable session ID can be resolved to the native CC UUID. Ordinary Claude Desktop Chat is a different product surface.

A Desktop ID such as `local_UUID` and a native UUID are different identifiers. Select an exact returned ID and retain its native mapping; a matching title or project folder is not enough. If a Desktop conversation has older native segments, read the reported segments explicitly with `native_session_id` or `--native-session-id`. A remote/cloud conversation without a locally available transcript does not have a local full-history result. Keep the reported scope and missing-history information.

The [official SDK session APIs](https://code.claude.com/docs/en/agent-sdk/python) read saved user/assistant messages and their content blocks without running a model. Read all requested pages; a page or current native segment alone is not the full conversation. Do not modify the original transcript, open a replacement session, or resume the agent merely to read it. Read results include visible text and tool results; hidden content blocks, tool inputs, binary payloads and private Desktop snapshots are omitted.

## MCP tools

| Tool | Arguments and use |
| --- | --- |
| `cc_list_sessions` | `query=""`, `offset=0`, `limit=50`, `include_archived=True`; discover locally available titles and IDs |
| `cc_read_session` | `session_id`, `offset=0`, `limit=50`, `native_session_id=None`; read one saved segment in order |
| `cc_subscribe` | `session_id`, `from_now=True`, `subscription_id=None`; create a subscription; the same explicit UUID makes retries idempotent |
| `cc_poll` | `subscription_id`, `after=0`, `limit=50`, `timeout_s=0`; read stored events after a cursor, optionally wait |
| `cc_unsubscribe` | `subscription_id`; stop that subscription |
| `cc_subscriptions` | No arguments; inspect saved subscriptions |

Resolve the conversation with `cc_list_sessions` first. Preserve the subscription ID and advance only to the cursor actually returned by a successful poll. If the transport loses a response, read again from the last confirmed cursor and deduplicate by event identity.

Each subscription has a UUID. Each stored event has an `event_id` in the form `SUBSCRIPTION_ID:seq`; reply events also retain the native session ID and message UUID. Pass the returned `next_after` to the next poll. `has_more` means more recorded events are available; `source_has_more` means the transcript scan has more work. Cancelling a subscription retains its receipts; it does not reactivate when its creation ID is retried.

The older `neon-workers` gateway's send-mode list does not determine whether these tools can read CC. If `cc_*` is not exposed in the current client but authorized local process access is available, use the included CLI with its configured Python interpreter.

## CLI

Use the repository's `.venv` or the interpreter specified in the private `local-runtime.md`; it must contain `claude-agent-sdk==0.2.189`. These are placeholder paths and IDs:

```sh
CC_PYTHON=/path/to/mcp-true/.venv/bin/python
CC_SCRIPT=/path/to/mcp-true/skills/mcp-true/scripts/cc_sessions.py
"$CC_PYTHON" "$CC_SCRIPT" list
"$CC_PYTHON" "$CC_SCRIPT" read SESSION_ID
"$CC_PYTHON" "$CC_SCRIPT" read SESSION_ID --native-session-id NATIVE_UUID
"$CC_PYTHON" "$CC_SCRIPT" subscribe SESSION_ID
"$CC_PYTHON" "$CC_SCRIPT" poll SUBSCRIPTION_ID --after 0 --timeout 30
"$CC_PYTHON" "$CC_SCRIPT" watch SUBSCRIPTION_ID --after 0 --duration 45
"$CC_PYTHON" "$CC_SCRIPT" subscriptions
"$CC_PYTHON" "$CC_SCRIPT" unsubscribe SUBSCRIPTION_ID
```

Place the optional global `--state-dir /path/to/private/cc-state` before the command. The default is `~/.local/share/mcp-true/cc`. Keep this state private because it contains observed replies and session identifiers.

`subscribe` follows new replies from the observed end by default. `watch` runs in the calling process for the requested bounded duration; it does not install a background service or create a ChatGPT notification. Resume later with the saved subscription ID and cursor. `subscribe --include-existing` also observes saved replies before the current end. The state database is bound to its Claude config and Desktop roots; use a separate `--state-dir` when switching those sources.

## Reply evidence and recovery

Subscriptions persist per-session file positions and read new complete records rather than reparsing the entire history on each poll. They deduplicate by message UUID and content version, survive restarts, and detect transcript resets and Desktop-to-native ID changes. Respect reset/rollover events instead of interpreting them as a successful reply or silently skipping the gap.

A stored assistant reply is an observation. Its `end_turn` marker is not proof that the requested development work succeeded; verify the resulting code, files, tests or other acceptance evidence. No new saved record does not prove the session is idle. Claude Code writes transcripts asynchronously, so the on-disk history can lag the live UI.

For a native CC-to-CC idle notice, prefer `ListAgents` and `SendMessage.notify_when_idle` when those tools are available. The [official cross-session mechanism](https://code.claude.com/docs/en/cross-session-messaging) is a one-time notice for another local main session, subject to both sessions' inbound controls and supported versions. It is separate from this bridge's persisted reply subscription.

If a native hook is already configured, [Stop and StopFailure](https://code.claude.com/docs/en/hooks) provide stronger turn-boundary evidence. A Stop hook's `last_assistant_message` can arrive before the corresponding transcript record. Do not replace existing hooks or change permission settings simply to read a conversation.

## Sending remains a separate capability

These tools do not send prompts or take over a running Desktop conversation. For an authorized follow-up, use the exact target session's supported native delivery or UI route, reconcile human edits, and verify the message there. A separately launched CLI worker, a session in the same project, or an MCP handshake is not delivery to the selected Desktop conversation.
