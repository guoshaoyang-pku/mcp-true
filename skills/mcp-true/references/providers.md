# Agent transport and evidence

## All web routes

Use the existing native default browser and its signed-in profile for every web page, regardless of provider or caller. Open in the background; never launch a cloud browser, another browser, a dedicated profile or a headless instance. Native app/session and CLI routes remain available without opening a page.

On macOS, `scripts/default_browser.py open <url>` uses the bundled native helper with native NSWorkspace and `activates = false`. If the default browser is already frontmost it returns `browser_frontmost` without opening: a native URL-open can select a tab despite disabled app activation. Use an already open exact tab, or an existing adapter verified to create an inactive tab in that same default browser. Do not create/select a foreground tab and then restore the old one. `status=requested` confirms request submission only; verify the exact resulting page before reading or sending, and inspect an unconfirmed request before retrying.

`scripts/default_browser.py read <exact-url>` reads only the default browser, currently Chrome or Safari, without opening, navigating or selecting a tab. The full URL, including query and fragment, must match exactly. Duplicate matches, redirects, unsupported browsers and missing permissions require explicit resolution; they do not permit a browser/profile fallback. JavaScript from Apple Events must already be allowed. A live UI adapter for sending must preserve the same browser, identity and background behavior.

## Dot

Treat Dot as both a possible caller and an authorized peer, not a mandatory routing head. An RDC-enabled Dot can invoke an operator-approved local bridge; the bridge needs a separate supported delivery adapter to send to a Dot thread. Record the exact authorized conversation, distinguish a queued message from an acknowledged turn, and read back task evidence. Do not assume a timer wake or a child task is a completed reply. If no supported session control is available, report that route as unsupported; do not invent an API. This repository does not bundle a Dot adapter.

## Ordinary ChatGPT Chat / Pro

For a new conversation open ChatGPT home under the browser policy above (`scripts/default_browser.py open https://chatgpt.com/`). Confirm Chat mode, Pro if requested, no conflicting draft, and a single composer. Enter a stable marker plus the exact prompt and send once. Verify the exact sent user text in the transcript, a native message ID if exposed, and then the canonical private conversation URL. A provisional local conversation URL or a stop button is not evidence of a final answer. If the click times out, inspect that same tab and the conversation list; do not click a second time until reconciled. For a continuation, navigate directly to the known URL, verify owner and previous context, and use a new request ID. Do not substitute a new API-model request for a ChatGPT account thread.

Reading the latest turn and exporting a complete conversation are different. A supported account history connector can read an exact accessible URL without a tab when it offers that capability; a pure browser adapter needs a live page and must follow the same native background-opening policy; on macOS `scripts/default_browser.py read <exact-url>` returns that page's loaded visible text read-only. A missing page is not opened by `read`. A scrolled DOM snapshot may omit virtualized messages, deleted messages, other branches and attachments. For a complete account-authorized export use ChatGPT Data Export and select the exact conversation ID; preserve message IDs, edge/branch links, timestamps and attachment references, and record items the export does not contain. If using UI only, page/scroll to the earliest accessible turn, deduplicate by visible message IDs, record first/last and count, and label the scope as the visible branch. Never publish a transcript or create a share link as a substitute for local export.

## ChatGPT Chat / Dot / Gemini as coding workers via RDC

When the current conversation has an authorized, working Remote Desktop Commander connection, it can use that connection to read and edit project files, run commands and inspect results. Treat this as direct coding, not only research. Bind each worker to its verified conversation, host, project, isolated workspace, task ID and send/receipt IDs. Keep one writer per workspace and gather actual test results and artifacts before accepting a task. If the user wants to preserve Codex allowance, do not invoke Codex or delegate to Work on this route; Each product's own usage limits still apply.

For the target workflow of 12 ordinary Chats, confirm the tool connection and scope in each conversation, then dispatch only as many workers as the product and host actually permit. Record queued, running, blocked and completed work separately; twelve submitted tasks do not prove twelve concurrent workers. This repository does not bundle a Chat/RDC dispatcher or a 12-worker concurrency test.

## Codex

### Existing conversation: Send / Steer, not Queue by default

On this Mac, AGY/CC can send to an existing local desktop chat:
`python3 ~/.agents/skills/mcp-true/scripts/codex_send.py --desktop --thread "$thread_id" --request-id "$request_id" --json < "$prompt_file"`.
Use the target's top-level desktop UUID. This follows the chat's existing cwd, permissions and model. Idle chats can resume through the native API when available. Active bridge or daemon turns accept a turn-checked steer. If the desktop holds the writer, the accessibility fallback uses an already-displayed matching chat window and checks the actual Send/Steer control. If it is blocked, the receipt tells you whether to open Codex, show the target chat, or grant Accessibility to the app running `a2a`. It never opens or switches windows. Keep the same request ID when reconciling. A successful receipt gives the new native message ID and whether the turn stayed the same.

For an idle conversation use ordinary **Send**. For a running turn use **Steer** so the new instruction applies to that turn. Use **Queue** only when the user explicitly requests deferred delivery. Read the current action label and mode before submitting; the desktop preference is `desktop.followUpQueueMode = "steer"`. Cmd/Ctrl+Shift+Enter reverses the configured default, so it is not a fixed Steer shortcut.

Read back acceptance in the same active turn. A message still shown in Queue is pending, not delivered. Recover an accidentally queued, already authorized message through that exact item's Steer/send-now action; never duplicate the message or alter unrelated queue items.

With a supported connection to the app-server that owns the session, the [official `turn/steer` method](https://learn.chatgpt.com/docs/app-server#steer-an-active-turn) accepts `threadId`, `expectedTurnId` and `input`, and returns the accepted `turnId`. It must match the current running turn. If the turn has ended, re-read the session before deciding whether to start a new turn. The standalone exec/resume sample below cannot steer a desktop turn. `codex queue` is deferred delivery, not the default send. If a CLI resume reports an active-writer/thread-store conflict, return to the owning client's Send/Steer route; do not silently queue, start another writer or describe the queue as delivered.

### New local Codex project chats

Resolve the registered project by absolute root. If it contains several checkouts, choose the intended working directory explicitly. Desktop tool project IDs and app-server project IDs can differ for the same root. Use the ID returned by the interface performing the operation.

In Codex Desktop use `list_projects` and `create_thread` with the target project and authorized prompt. Antigravity and Claude Code can use the local gateway’s `codex_project_chat` and `codex_project_chat_status` tools when advertised. With shell access the same operation is available immediately from the installed skill directory. Supply the authorized task on stdin, preserving its text. Use `workspace-write` only for authorized editing work.

```sh
python3 scripts/codex_project_run.py start --project "$project_root" --request-id "$request_id" --title "$title" --sandbox workspace-write < "$prompt_file"
python3 scripts/codex_project_run.py status --request-id "$request_id"
```

The default model is `gpt-6.2-astra`. For an explicitly implementation-heavy task, append `--model gpt-6.2-sol` to the start command or pass the same `model` to the project MCP tool. In Desktop, pass the selected model to `create_thread`. Report the requested model separately from any model confirmed by the provider.

Keep the same request ID and inputs when checking an uncertain launch. Inspect the reported chat ID, first turn ID and default project list check. Return the chat link to the operator. An unconfirmed result requires inspecting the original chat and request. Do not launch a second worker to repair an uncertain first send.

For an existing local worker, `python3 scripts/codex_project.py attach --project "$project_root" --thread-id "$thread_id"` records project membership while preserving the working directory. Read `default_project_listed` separately. A legacy `exec` chat can be hidden by the default source filter. When the operator asks to show it, open the original chat link and use the desktop sidebar controls to pin it. Verify the original ID in the pinned list and report its location.

### Bounded CLI work

For a bounded CLI turn, run `codex exec --model "$codex_model" --json -` after setting `codex_model` to the ID selected under the skill’s model rule from the exact authorized working directory, prompt on stdin. Use a read-only sandbox unless explicitly granted write scope. Capture NDJSON; `thread.started` binds a native ID, `turn.completed` with matching thread and successful exit confirms the turn, and `item.completed` can hold answer text. A successful process launch or exit without a terminal provider event is not enough. `codex exec resume --json SESSION_ID -` continues one known session. This repository captures events for the commands it launches. It does not claim those events contain the provider's entire prior history, other branches, or hidden messages. For a higher-throughput persistent adapter, use supported app-server thread/turn APIs and notification events, not a terminal screen recorder.

## Claude Code

The included `cc_*` MCP tools and `scripts/cc_sessions.py` list locally discoverable CC conversations, read their saved contents and subscribe to new replies. They combine official SDK session reads with local Desktop metadata for title and identity mapping. Use the [Claude Code runbook](claude-code.md) to select the exact conversation, page its history and saved segments, and resume a subscription by cursor. Ordinary Claude Desktop Chat, remote-only histories and inbound message delivery are separate capabilities.

If an older `neon-workers` gateway supports only other send modes, use these read/subscription tools or the configured local CLI; missing CC sending does not make its locally available history unreadable. A subscription observes saved events and never starts a replacement worker. Check actual implementation artifacts before treating a reply as task completion.

Claude Code can also call this bridge as an MCP client; follow the [official MCP documentation](https://code.claude.com/docs/en/mcp) for registration. Native CC-to-CC `ListAgents` and `SendMessage.notify_when_idle` can provide an idle notice when supported. Loading an MCP server or reading a transcript does not create a direct inbound route into an existing Desktop conversation. For sending, use that exact session's supported native or authorized UI route, reconcile the latest human instructions, and verify receipt there.

## Verdent

Install a local stdio MCP in Verdent's MCP Settings, scoped to the operator's workspace. A common design is `claim(project)` from a native Task and `finish(request_id, receipt, status)` from the same claimant. The head submits via a stable ID and polls; an open app is not a polling worker. Receipt must bind the exact project and turn. If a Task has not claimed the request, report queued or blocked, not sent. A result receipt contains the worker's report, not its complete chat. For full history, prefer product export or a supported native/team history interface; if using an authorized local database snapshot, read only the required history without changing the live database. Do not replay claimed tasks on timeout.

## Antigravity / Gemini

Separate two roles. Antigravity can run as a peer MCP client with a plugin entry that starts a local stdio server; list tools first and make a read-only capability call. That proves registration, not that any Gemini turn ran. For an actual Gemini worker prefer a supported CLI or provider adapter; if using the signed-in native/browser product, use the same exact thread/visible receipt checks as ChatGPT. Treat a new UI session, an MCP server handshake and an acknowledged provider turn as separate facts. Do not copy credentials, cookies, active locks or task queues between machines.

### Existing Antigravity GUI conversations

Within one Antigravity runtime, a peer can use its native `send_message` tool. An external agent can use the official desktop UI through an authorized accessibility tool. The desktop accessibility tree has exposed the active conversation path and the `Message input` control. End-to-end delivery through this route still needs a verified send. CLI conversation discovery uses a separate session store in the tested setup. A CLI resume or a new CLI session does not establish delivery to a running GUI conversation.

1. Bind the request to the authorized host, target GUI conversation UUID and exact message. Read the active conversation's path. If navigation is needed, select the sidebar link whose path matches `/c/<uuid>` exactly, then recheck the active path after navigation. A title match alone does not identify a conversation.
2. Read the latest messages, running state, pending items and current `Message input` value. Preserve existing drafts. Reconcile any new human instruction or previous attempt before composing. If the identity, draft or action is ambiguous, stop before sending.
3. Enter the authorized text, recheck the active path and composer contents, and use the visible Send action once. If a running turn only offers Queue, report that state and queue only when authorized. Leave the running turn in place.
4. Record what the target shows. A queued item proves queue acceptance. The exact sent message in the intended conversation history proves delivery. A subsequent matching reply proves the agent responded. Capture a native message identifier when visible. If the UI times out or the receipt is unclear, re-read the target history and pending items before deciding whether any retry is needed.

### CLI messages for a running Antigravity App conversation

The App supports a [PreInvocation hook](https://antigravity.google/docs/hooks/#preinvocation) that receives the native conversation ID and transcript path. To enable the inbox for a workspace, add the entry below to its `.agents/hooks.json`, alongside any existing hooks. Replace the command with absolute, shell-quoted paths to your Python 3 interpreter and this installed skill’s `scripts/agy_inbox.py`. Keep the hook executable and its state under the operator’s control.

```json
{
  "mcp-true-inbox": {
    "PreInvocation": [
      {
        "type": "command",
        "command": "'/absolute/path/to/python3' '/absolute/path/to/mcp-true/scripts/agy_inbox.py' hook"
      }
    ]
  }
}
```

Run the commands below from the skill directory. Use a unique request ID for each authorized message. Keep the same ID and text if a sender retries.

```sh
python3 scripts/agy_inbox.py send --conversation-id "$conversation_id" --request-id "$request_id" --message "$message"
python3 scripts/agy_inbox.py status --conversation-id "$conversation_id" --request-id "$request_id" --verify-transcript
```

The recipient can pick up the message when its next model invocation starts. Queuing a message does not wake an idle session. For an idle target or immediate delivery use the verified desktop controls above. Count delivery only after the exact tagged message appears in the target transcript. Count an acknowledgement only after a matching subsequent agent reply. If the hook claimed the message but the transcript has no receipt, inspect the original request before sending anything else.

## Architecture reference: T3 Code

[T3 orchestration MCP](https://github.com/pingdotgg/t3code/blob/main/docs/orchestration-v2/orchestrator-mcp-server.md) · [Orchestration v2](https://github.com/pingdotgg/t3code/blob/main/docs/orchestration-v2/README.md) · [Provider integration](https://github.com/pingdotgg/t3code/blob/main/docs/internals/adding-a-provider.md)

T3 Code combines provider adapters, an app-owned orchestration service and an MCP interface. It configures its MCP into started, resumed and forked Codex threads, binds access to a provider-session token, and replays persisted events before following live events. MCP is the facade, not the provider/session transport. The transferable design is a durable event journal and normalized adapter contract; the official Codex app-server is a better production direction than turning every provider into clicks. This project is independent, not a fork. It does not assume that T3 provides an ordinary ChatGPT Pro or Verdent account adapter, and it does not vendor external source.

## Peer coordination contract

See [Architecture and usage](https://github.com/guoshaoyang-pku/mcp-true/blob/main/README.en.md#architecture-and-usage). The MCP bridge exposes capabilities/start/status/read and the provider-specific `cc_*` tools. Cross-provider calls use `scripts/a2a.py` (`new`, `send`, `status`, `read`, `sessions`), routed through each agent's registry file in `agents/`, with a private request ledger. Cancellation and a shared cross-machine session registry remain production extensions. For existing sessions, reconcile native identity, latest human turn and current ownership before sending. A receipt must distinguish bridge acceptance, provider delivery and task acceptance.
