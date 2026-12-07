+++
# Copy to agents/<id>.md (shared) or ~/.local/share/mcp-true/agents/<id>.md (private to this machine/person).
# Nothing else needs editing: `a2a list` picks it up; run `a2a index --write` to refresh agents/INDEX.md.
id = "example"
name = "Example Agent"
aliases = ["ex"]
layer = "coding"            # conversation | coding | research
summary = "One line: what it is and where it runs."
best_for = "When to pick it."
enabled = true
requires = []               # human-readable prerequisites shown by `a2a doctor`
skills_dir = "~/.example/skills"  # where this agent loads skills; `a2a skills sync` links the shared ones here

[detect]                    # how `a2a whoami` recognises this agent as the caller
env = ["EXAMPLE_SESSION_ID"]
process = ['(^|/)example$']  # regex on ancestor process path, nearest ancestor wins

# Ops: new | send | status | read | sessions. cmd is argv; {name} is required, {name=default} has a default,
# a nested list is an optional group dropped when any of its placeholders is missing.
# Built-in vars: skill scripts python home state to request_id cwd project model title delivery host sandbox url wait from
[ops.send]
usage = "--to <session-id> [--request-id ID] < prompt"
cmd = ["{python}", "{scripts}/example_send.py", "--session", "{to}", "--request-id", "{request_id}"]
stdin = true
note = "Receipt = native message id in the target history."
+++

## 接收方须知

How the target behaves when it receives work: identity, receipts, steer/queue semantics, limits.

## 作为发起方

Notes that apply when THIS agent is the caller (shown by `a2a show <other> ` when run from this agent).
