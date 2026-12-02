# Neon Agent Bridge

A small, local MCP boundary for multi-agent work: start once, verify with provider evidence, read captured events by cursor. The CLI/provider is the transport; MCP exposes the same contract to different heads.

## Run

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
- Integration recipes for ChatGPT ordinary Chat, Verdent and Antigravity/Gemini. These are not interchangeable with a provider API and are not bundled adapters in this public sample.
- T3 Code comparison and a path from this local prototype to a persistent provider service. No external source is copied.

## Export one complete accessible ChatGPT history

After downloading your own official data export, run `python3 scripts/export_chatgpt_thread.py --input conversations.json --id EXACT_CONVERSATION_ID --out selected-thread.json` (ZIP is also accepted). This selects exactly one native record and preserves its message graph, branches, IDs and attachment references. It never copies other conversations or attachment binaries. Results are private. This script does not prove the provider export contains deleted turns or attachments not supplied by the provider.
