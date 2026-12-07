# Setup and implementation status

- [Install the skill](#install-the-skill)
- [What is implemented versus proposed](#what-is-implemented-versus-proposed)
- [Run](#run)
- [Claude Code history and reply subscriptions](#claude-code-history-and-reply-subscriptions)
- [What's included](#whats-included)
- [Native products and subscriptions](#native-products-and-subscriptions)
- [Export one complete accessible ChatGPT history](#export-one-complete-accessible-chatgpt-history)

## Install the skill

Keep one shared copy and let every agent load it from there:

```sh
git clone https://github.com/guoshaoyang-pku/mcp-true.git ~/.agents/src/mcp-true   # keep it out of ~/Desktop, ~/Documents and ~/Downloads
mkdir -p ~/.agents/skills ~/.local/bin
ln -s ~/.agents/src/mcp-true/skills/mcp-true ~/.agents/skills/mcp-true              # shared skills dir
ln -s ~/.agents/skills/mcp-true/scripts/a2a ~/.local/bin/a2a                # unified caller
a2a skills sync            # link every shared skill into each agent's own skills dir
a2a skills autosync        # macOS: re-sync automatically when ~/.agents/skills changes
a2a doctor && a2a list
```

macOS privacy protection covers `~/Desktop`, `~/Documents` and `~/Downloads`; sandboxed agent commands (for example a headless Antigravity started by another agent) get `Operation not permitted` there, so the live skill must not resolve into those folders. List the clone under `[skills] git_pull` in `a2a.local.toml` and `a2a skills sync` (and autosync) fast-forwards it.

`a2a` needs Python 3.11+ (it re-executes itself with a newer interpreter when `python3` is older). The skills directory of each agent comes from `skills_dir` in its `agents/<id>.md`: Claude Code `~/.claude/skills`, Codex `~/.codex/skills`, Antigravity `~/.gemini/config/skills`, Verdent `~/.verdent/skills`; Lor reads `~/.agents/skills` directly. `sync` only creates links, replaces identical copies (backed up under `~/.local/share/mcp-true/skill-backups/`) and prunes links to removed skills. A copy that differs from the shared skill is reported, not overwritten. `sync --adopt` moves skills that exist only in one agent's directory into the shared directory. List skills that must stay private to one agent under `[skills.agent_only]` in `~/.local/share/mcp-true/a2a.local.toml`.

Private, per-person configuration lives outside the repository:

- `~/.local/share/mcp-true/a2a.local.toml`: `[vars]` such as `cc_python` and `gateway_head`; `[agents.<id>]` overrides such as `enabled = false`; `[callers.<id>] peers = [...]` or `exclude = [...]` to give each caller its own "all"; `[skills]` settings.
- `~/.local/share/mcp-true/agents/<id>.md`: private agents, or machine notes merged into a shared agent's page.

The skill supplies instructions and adapters; account authorization and each product's own prerequisites (listed by `a2a doctor`) are still required. Inspect capabilities before dispatching work.

## What is implemented versus proposed

| Interface | Public implementation |
| --- | --- |
| Inspect adapters, submit a turn, query status, page captured events | `capabilities`, `start`, `status`, `read` |
| New fixture / opt-in read-only Codex turn | Included |
| Continue a known Codex session | Experimental `thread_id` support; only captured turns are returned |
| Send to an already running Codex UI turn | Default policy: Steer; requires the owning session's supported UI or app-server adapter, not bundled in the CLI sample |
| Local Claude Code session titles and contents | Included: `cc_list_sessions`, `cc_read_session` and the `cc_sessions.py` CLI |
| Claude Code reply subscriptions | Included: `cc_subscribe`, `cc_poll`, `cc_unsubscribe`, `cc_subscriptions`; persistent cursors and bounded CLI watch |
| Direct inbound delivery to an existing Claude Desktop Code conversation | Separate native/UI route; not provided by the read/subscription adapter |
| Dot, agy, ChatGPT Chat / Dot / Gemini + RDC, Verdent and other routes | Integration recipes and target architecture, not a complete set of bundled adapters |
| Dot starts 12 ChatGPT Pro sessions for parallel development | Target workflow; no public validation of 12 concurrent workers |
| One calling convention for every agent (`a2a list/show/new/send/status/read/sessions`), per-agent registry files, per-caller rosters, private overlays and a request ledger | Included: `scripts/a2a.py` and `agents/*.md`; each route wraps the adapter listed in that agent's file |
| Lor as caller and callee | Included route via the official `lor session send/start/inspect` CLI; external callers need `lor login` once |
| One shared skills directory for all local agents | Included: `a2a skills status/sync/autosync` |
| Cancellation, cross-provider resume, quota inspection, automatic routing and human-steering synchronization | Recommended extensions, not implemented in this public sample |

For a production bridge, normalize create/send/read/list/status/cancel behind provider adapters, with explicit capability checks. Unsupported operations must return an explicit unsupported state. Never claim provider delivery from a queue receipt alone. Prefer native session APIs or supported CLI; use authorized browser control only when necessary. No automatic credentials transfer or login is required by the architecture.

## Run

The skill is named `mcp-true`. Existing MCP service identifiers and state paths retain their legacy names to avoid breaking configured clients.

Use Python 3.11+ and run `./setup.sh`. Point your MCP client at this repository's absolute paths:

```json
{
  "mcpServers": {
    "neon-agent-bridge": {
      "command": "/path/to/mcp-true/.venv/bin/python",
      "args": ["/path/to/mcp-true/bridge.py"],
      "env": {"NEON_STATE": "/path/to/private-neon-state"}
    }
  }
}
```

`capabilities()` lists adapters. Run `start(request_id="demo-1", prompt="hello")` to use the fixture (no network, model, or browser). Call `status("demo-1")`, then `read("demo-1", after=0, limit=50)`. Continue at `next_after` if `has_more` is true. The same ID and parameters read the existing receipt; a changed request cannot use that ID. An interrupted reservation is not retried automatically.

To enable the included **experimental Codex adapter**, set `NEON_CODEX_CWD` to one explicitly approved local workspace; optionally set `NEON_CODEX_BIN`. Invoke `start(..., adapter="codex")` only from a trusted local MCP client. Prompts and native events may contain private material. Keep the SQLite state private. This service is local stdio, not a public multi-tenant daemon. It never starts an authenticated browser, changes a provider's login, or transfers agent state to another machine.

[Reusable skill](../SKILL.md) · [Provider and complete-history runbook](providers.md)

## Claude Code history and reply subscriptions

Run `./setup.sh` to install the repository's Python dependencies, including `claude-agent-sdk==0.2.189`. The MCP server and the installed `scripts/cc_sessions.py` helper must use that environment, or another configured interpreter with the pinned SDK. Follow the private `local-runtime.md` when it supplies the machine's interpreter; the system `python3` may not have the SDK.

Use `cc_list_sessions()` to discover exact IDs, then `cc_read_session(session_id)` to page the saved conversation. `cc_subscribe(session_id)` starts at the currently observed end by default; `cc_poll(subscription_id, after=0, limit=50, timeout_s=30)` returns new stored events. Keep the returned cursor for the next read. `cc_subscriptions()` lists saved subscriptions and `cc_unsubscribe(subscription_id)` stops one.

The CLI also provides a bounded `watch` command. Subscription state defaults to `~/.local/share/mcp-true/cc`; override it with the CLI's global `--state-dir`. State and reply contents remain private. These operations read local history and do not need model calls, credentials or UI control. See the [Claude Code runbook](claude-code.md) for all tool arguments, CLI examples, Desktop/native ID mapping and limits.

## What's included

- Tested fixture, durable idempotency, status and event pagination.
- A macOS native default-browser helper (`skills/mcp-true/scripts/default_browser.py`): `open` requests a background open through the bundled `default_browser_open.m`, using NSWorkspace with activation disabled and a native completion handler. It requires an existing Xcode or Command Line Tools installation; it never prompts to install tools automatically. It refuses a new open when that browser is already frontmost, to avoid selecting a new tab. `read` uses only the actual default browser (Chrome or Safari), matches the complete URL and returns loaded visible text without opening or selecting a tab. Neither command starts another browser/profile. An open receipt means requested, not page loaded.
- Local Claude Code session listing, saved history and reply subscriptions, using the official SDK plus Desktop metadata; a standalone `cc_sessions.py` helper is included.
- Codex read-only CLI adapter with synthetic native-receipt tests; it does not import old Codex threads.
- Integration recipes for Dot, ChatGPT ordinary Chat, Chat / Dot + RDC coding, Claude Code inbound delivery, Verdent and Antigravity/Gemini. These are not interchangeable with a provider API and are not bundled adapters in this public sample.
- T3 Code comparison and a path from this local prototype to a persistent provider service. No external source is copied.

## Native products and subscriptions

The integration design uses each product's supported native UI, official CLI and MCP interfaces, with the original account, permissions and subscription allowance. Web products use authorized UI interaction in the user's existing native default browser and signed-in profile, with background opening for every page. Cloud browsers, separate profiles and headless instances are not substitutes. Verify older gateways obey this rule before using their web routes. The bundled Codex adapter uses the official CLI. The project does not extract login credentials, turn subscriptions into a reverse-proxied model API, or bypass usage and access limits.

**UI interaction alone does not establish compliance with every service's terms.** For example, [section 6 of the Antigravity terms](https://antigravity.google/terms) permits the unmodified official harness through supported interfaces, while the [OpenAI Terms of Use](https://openai.com/policies/terms-of-use/) restrict activities such as automated content extraction and bypassing limits. Configure each route according to the applicable product's current terms.

The $500 subscription, conversation allowances and quality/speed preferences above describe the author's own setup and experience. [Dot's usage documentation](https://learn.chatgpt.com/docs/dots#access) also distinguishes conversations from delegated Work/Codex tasks, which still use their respective product allowances.

## Export one complete accessible ChatGPT history

After downloading your own official data export, run `python3 scripts/export_chatgpt_thread.py --input conversations.json --id EXACT_CONVERSATION_ID --out selected-thread.json` (ZIP is also accepted). This selects exactly one native record and preserves its message graph, branches, IDs and attachment references. It never copies other conversations or attachment binaries. Results are private. This script does not prove the provider export contains deleted turns or attachments not supplied by the provider.
