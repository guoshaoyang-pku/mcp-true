#!/usr/bin/env python3
"""a2a: one calling convention for every agent in the mcp-true roster.

Progressive disclosure:
  a2a list                      who can I call (the head)
  a2a show <agent>              how to call that agent, plus notes for my caller
  a2a <op> <agent> ...          call it the same way for every agent

Ops: new | send | status | read | sessions   (each agent declares the ones it supports)

Registry = skill agents/*.md  +  local overlay (private, per machine/person):
  ~/.local/share/mcp-true/a2a.local.toml   enable/disable, vars, per-caller peers, overrides
  ~/.local/share/mcp-true/agents/*.md      private agents or private notes for a shared agent
"""
from __future__ import annotations

import os
import shutil
import sys


def _ensure_tomllib():
    try:
        import tomllib  # noqa: F401
        os.environ.pop("A2A_REEXEC", None)  # never leak the re-exec guard into agents we launch
        return
    except ModuleNotFoundError:
        pass
    if os.environ.get("A2A_REEXEC") == str(os.getpid()):  # execv keeps the pid: we already re-executed once
        sys.exit("a2a needs Python >= 3.11 (tomllib)")
    for cand in ("/opt/homebrew/bin/python3.14", "/opt/homebrew/bin/python3.13", "/opt/homebrew/bin/python3",
                 "/usr/local/bin/python3", "python3.14", "python3.13", "python3.12", "python3.11"):
        path = cand if os.path.isabs(cand) else shutil.which(cand)
        if path and os.path.exists(path) and path != sys.executable:
            os.environ["A2A_REEXEC"] = str(os.getpid())
            os.execv(path, [path, os.path.abspath(__file__), *sys.argv[1:]])
    sys.exit("a2a needs Python >= 3.11 (tomllib); none found")


_ensure_tomllib()

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402
import tomllib  # noqa: E402
import uuid  # noqa: E402
from pathlib import Path  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent
HOME = Path.home()
STATE = Path(os.environ.get("MCP_TRUE_STATE", HOME / ".local/share/mcp-true"))
LOCAL_TOML = STATE / "a2a.local.toml"
LOCAL_AGENTS = STATE / "agents"
LEDGER = STATE / "a2a" / "ledger.jsonl"
OPS = ("new", "send", "status", "read", "sessions")


# ---------------------------------------------------------------- registry

def parse_agent_file(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"\A\+\+\+\n(.*?)\n\+\+\+\n?(.*)\Z", text, re.S)
    if not m:
        return {}, text
    meta = tomllib.loads(m.group(1))
    return meta, m.group(2)


def deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_local() -> dict:
    if LOCAL_TOML.exists():
        return tomllib.loads(LOCAL_TOML.read_text(encoding="utf-8"))
    return {}


def load_registry() -> tuple[dict, dict]:
    local = load_local()
    agents: dict[str, dict] = {}
    for src, origin in ((SKILL / "agents", "shared"), (LOCAL_AGENTS, "local")):
        if not src.is_dir():
            continue
        for f in sorted(src.glob("*.md")):
            if f.name.upper() in ("INDEX.MD", "README.MD", "_TEMPLATE.MD"):
                continue
            meta, body = parse_agent_file(f)
            aid = meta.get("id") or f.stem
            entry = agents.get(aid, {"id": aid, "docs": [], "origin": origin})
            entry = deep_merge(entry, {k: v for k, v in meta.items()})
            entry["docs"] = entry.get("docs", []) + [{"path": str(f), "body": body, "origin": origin}]
            if origin == "local" and aid not in agents:
                entry["origin"] = "local"
            agents[aid] = entry
    for aid, over in (local.get("agents") or {}).items():
        agents[aid] = deep_merge(agents.get(aid, {"id": aid, "docs": [], "origin": "local"}), over)
    return agents, local


def resolve(agents: dict, name: str) -> dict:
    key = name.lower()
    if key in agents:
        return agents[key]
    for a in agents.values():
        if key in [x.lower() for x in a.get("aliases", [])]:
            return a
    sys.exit(f"unknown agent '{name}'. Known: {', '.join(sorted(agents))}")


# ---------------------------------------------------------------- who am I

def detect_self(agents: dict, local: dict) -> tuple[str | None, str]:
    if os.environ.get("MCP_TRUE_SELF"):
        return os.environ["MCP_TRUE_SELF"], "env MCP_TRUE_SELF"
    # nearest ancestor process wins (env vars leak into children, e.g. Lor launching claude -p)
    try:
        pid = os.getppid()
        for _ in range(25):
            out = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
            if not out:
                break
            ppid, comm = out.split(None, 1)
            for a in agents.values():
                for pat in a.get("detect", {}).get("process", []):
                    if re.search(pat, comm):
                        return a["id"], f"ancestor process {Path(comm).name}"
            if ppid in ("0", "1"):
                break
            pid = int(ppid)
    except Exception:
        pass
    for a in agents.values():
        for var in a.get("detect", {}).get("env", []):
            if os.environ.get(var):
                return a["id"], f"env {var}"
    me = (local.get("me") or {}).get("id")
    if me:
        return me, "a2a.local.toml [me]"
    return None, "unknown (set MCP_TRUE_SELF or pass --from)"


def peers_for(caller: str | None, agents: dict, local: dict) -> list[str]:
    enabled = [a for a, v in agents.items() if v.get("enabled", True)]
    callers = local.get("callers") or {}
    conf = callers.get(caller or "", {}) or callers.get("*", {}) or {}
    peers = conf.get("peers")
    if peers:
        enabled = [p for p in peers if p in agents and agents[p].get("enabled", True)]
    excl = set(conf.get("exclude", []))
    return [p for p in enabled if p not in excl]


# ---------------------------------------------------------------- templating

PH = re.compile(r"\{([a-z_]+)(?:=([^}]*))?\}")


def build_vars(local: dict, args_vars: dict) -> dict:
    v = {
        "skill": str(SKILL),
        "scripts": str(SKILL / "scripts"),
        "python": sys.executable,
        "home": str(HOME),
        "state": str(STATE),
        "lor_bin": shutil.which("lor") or str(HOME / ".lor/bin/lor"),
        "gateway_head": str(HOME / "neon-array/head.py"),
    }
    v.update({k: os.path.expanduser(str(x)) for k, x in (local.get("vars") or {}).items()})
    if "neon_head" in (local.get("vars") or {}) and "gateway_head" not in (local.get("vars") or {}):
        v["gateway_head"] = v["neon_head"]  # legacy name
    v.update({k: x for k, x in args_vars.items() if x is not None})
    return v


def fill(token: str, vars_: dict, strict: bool) -> str | None:
    missing = []

    def rep(m):
        name, default = m.group(1), m.group(2)
        if name in vars_ and vars_[name] not in (None, ""):
            return str(vars_[name])
        if default is not None:
            return default
        missing.append(name)
        return ""

    out = PH.sub(rep, token)
    if missing:
        if strict:
            raise KeyError(missing[0])
        return None
    return out


def render(cmd: list, vars_: dict) -> list[str]:
    argv: list[str] = []
    for item in cmd:
        if isinstance(item, list):  # optional group: dropped if any placeholder is missing
            parts = [fill(t, vars_, strict=False) for t in item]
            if all(p is not None for p in parts):
                argv.extend(parts)
        else:
            argv.append(fill(item, vars_, strict=True))
    return argv


# ---------------------------------------------------------------- ledger

def ledger_append(row: dict):
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.chmod(LEDGER, 0o600)


def ledger_find(request_id: str) -> list[dict]:
    if not LEDGER.exists():
        return []
    rows = []
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("request_id") == request_id:
            rows.append(r)
    return rows


# ---------------------------------------------------------------- commands

def cmd_list(agents, local, args):
    me, how = detect_self(agents, local) if not args.from_ else (args.from_, "--from")
    peers = peers_for(me, agents, local)
    if args.json:
        print(json.dumps({"self": me, "self_detected_by": how, "agents": [
            {k: agents[p].get(k) for k in ("id", "name", "layer", "summary", "best_for", "origin", "hold")}
            | {"ops": sorted((agents[p].get("ops") or {}).keys()), "self": p == me}
            for p in peers]}, ensure_ascii=False, indent=1))
        return
    print(f"caller: {me or '?'}  ({how})")
    print(f"roster: {len(peers)} agent(s); details: a2a show <id> ; call: a2a <op> <id> ...\n")
    w = max([len(p) for p in peers] + [4])
    for p in peers:
        a = agents[p]
        ops = ",".join(o for o in OPS if o in (a.get("ops") or {})) or "-"
        tag = " (you)" if p == me else (" [local]" if a.get("origin") == "local" else "")
        print(f"  {p:<{w}}  {a.get('summary', '')}{tag}")
        if a.get("hold"):
            print(f"  {'':<{w}}  ⛔ on hold: {a['hold']}")
        print(f"  {'':<{w}}  ops: {ops}   best for: {a.get('best_for', '-')}")
    hidden = sorted(set(agents) - set(peers))
    if hidden:
        print(f"\nhidden for this caller (disabled or not in peers): {', '.join(hidden)}")


def section(body: str, heading_re: str) -> str:
    """Return the text of '## <heading>' sections matching heading_re."""
    out, keep = [], False
    for line in body.splitlines():
        if line.startswith("## "):
            keep = bool(re.match(heading_re, line[3:].strip(), re.I))
        if keep:
            out.append(line)
    return "\n".join(out).strip()


def strip_sections(body: str, heading_re: str) -> str:
    out, drop = [], False
    for line in body.splitlines():
        if line.startswith("## "):
            drop = bool(re.match(heading_re, line[3:].strip(), re.I))
        if not drop:
            out.append(line)
    return "\n".join(out)


def preview(cmd: list, vars_: dict) -> str:
    parts = []
    for item in cmd:
        if isinstance(item, list):
            filled = [fill(t, vars_, strict=False) for t in item]
            if all(x is not None for x in filled):
                parts.append(" ".join(_q(x) for x in filled))
            else:
                parts.append("[" + " ".join(PH.sub(lambda m: f"<{m.group(1)}>", t) for t in item) + "]")
        else:
            x = fill(item, vars_, strict=False)
            parts.append(_q(x) if x is not None else PH.sub(lambda m: f"<{m.group(1)}>", item))
    return " ".join(parts)


def cmd_show(agents, local, args):
    a = resolve(agents, args.agent)
    me = args.from_ or detect_self(agents, local)[0]
    print(f"# {a.get('name', a['id'])} ({a['id']})  layer={a.get('layer', '-')}")
    print(f"{a.get('summary', '')}\n")
    if a.get("hold"):
        print(f"⛔ ON HOLD (new/send refused): {a['hold']}\n")
    for req in a.get("requires", []):
        print(f"⚠ prerequisite: {req}")
    if a.get("requires"):
        print()
    ops = a.get("ops") or {}
    vars_ = build_vars(local, {})
    print("## Unified calls")
    for op in OPS:
        if op not in ops:
            continue
        spec = ops[op]
        print(f"- a2a {op} {a['id']} {spec.get('usage', '')}".rstrip())
        print(f"    -> {preview(spec['cmd'], vars_)}" + ("   [stdin: prompt]" if spec.get("stdin") else ""))
        if spec.get("note"):
            print(f"    note: {spec['note']}")
    for d in a.get("docs", []):
        body = d["body"] if me == a["id"] else strip_sections(d["body"], r"(as caller|作为发起方)")
        print(f"\n<!-- {d['origin']}: {d['path']} -->")
        print(body.strip())
    if me and me != a["id"] and me in agents:
        notes = "\n\n".join(section(d["body"], r"(as caller|作为发起方)") for d in agents[me].get("docs", []))
        if notes.strip():
            print(f"\n<!-- caller notes from agents/{me}.md -->\n{notes}")


def _q(s: str) -> str:
    return s if re.fullmatch(r"[A-Za-z0-9_./:=@,+-]+", s) else json.dumps(s, ensure_ascii=False)


def cmd_op(agents, local, args):
    a = resolve(agents, args.agent)
    op = args.op
    spec = (a.get("ops") or {}).get(op)
    if not spec:
        sys.exit(f"{a['id']} has no '{op}' route. Supported: {', '.join((a.get('ops') or {}).keys()) or 'none'}. "
                 f"See: a2a show {a['id']}")
    me = args.from_ or detect_self(agents, local)[0]
    if a.get("hold") and op in ("new", "send") and not args.override_hold:
        sys.exit(f"{a['id']} is on hold on this machine: {a['hold']}\n"
                 "Nothing was sent. Only the user can lift this (a2a.local.toml), or pass --override-hold "
                 "when the user explicitly asked for this send.")
    own_ids = {os.environ.get(v) for v in a.get("detect", {}).get("self_id_env", [])} - {None, ""}
    if op == "send" and me == a["id"] and args.to and args.to in own_ids and not args.allow_self:
        sys.exit(f"refusing to send to your own session {args.to} (pass --allow-self if intended)")
    extra = dict(kv.split("=", 1) for kv in args.var or [])
    request_id = args.request_id
    if op in ("new", "send") and not request_id:
        request_id = uuid.uuid4().hex
    vars_ = build_vars(local, {
        "to": args.to, "request_id": request_id, "cwd": args.cwd, "project": args.project,
        "model": args.model, "title": args.title, "delivery": args.delivery, "host": args.host,
        "sandbox": args.sandbox, "url": args.url, "wait": args.wait, "from": me, **extra,
    })
    try:
        argv = render(spec["cmd"], vars_)
    except KeyError as e:
        sys.exit(f"missing --{str(e).strip(chr(39))} for: a2a {op} {a['id']} {spec.get('usage', '')}")
    prompt = None
    if spec.get("stdin"):
        prompt = args.message if args.message is not None else (sys.stdin.read() if not sys.stdin.isatty() else None)
        if not prompt:
            sys.exit("prompt required on stdin or --message")
        if spec.get("header", True) and args.header and op in ("new", "send"):
            prompt = f"[a2a from={me or '?'} to={a['id']} request_id={request_id}]\n{prompt}"
    run_cwd = fill(spec["cwd"], vars_, strict=False) if spec.get("cwd") else None
    fingerprint = hashlib.sha256(json.dumps([a["id"], op, argv, prompt], ensure_ascii=False).encode()).hexdigest()
    if args.dry_run:
        print(json.dumps({"agent": a["id"], "op": op, "from": me, "request_id": request_id,
                          "argv": argv, "cwd": run_cwd, "stdin_chars": len(prompt or "")}, ensure_ascii=False, indent=1))
        return
    if op in ("new", "send"):
        prior = [r for r in ledger_find(request_id) if r.get("op") in ("new", "send")]
        if prior and any(r.get("fingerprint") != fingerprint for r in prior):
            sys.exit(f"request_id {request_id} was already used with different parameters; "
                     "a retry must reuse identical inputs, a follow-up needs a new ID")
    t0 = time.time()
    env = dict(os.environ)
    if not spec.get("keep_caller_secrets"):
        # never hand one agent's session credentials to another agent's process
        for k in list(env):
            if re.search(r"(TOKEN|SECRET|REFRESH_PROOF|API_KEY)", k) and k.startswith(("LOR_", "CODEX_", "CLAUDE_CODE_")):
                env.pop(k)
    try:
        if spec.get("prompt_as_arg"):  # CLIs such as `agy -p` take the prompt as the last argument
            argv, stdin_text = argv + [prompt], None
        else:
            stdin_text = prompt
        proc = subprocess.run(argv, input=stdin_text, text=True, capture_output=True, cwd=run_cwd, env=env)
    except FileNotFoundError as e:
        sys.exit(f"adapter not found: {e.filename}. Run: a2a doctor")
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    ledger_append({
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "from": me, "to": a["id"], "op": op,
        "request_id": request_id, "target": args.to, "cwd": args.cwd or run_cwd, "project": args.project,
        "exit": proc.returncode, "seconds": round(time.time() - t0, 1), "fingerprint": fingerprint,
        "stdout_tail": proc.stdout[-400:],
    })
    if request_id and op in ("new", "send"):
        print(f"\n[a2a] request_id={request_id} exit={proc.returncode} ledger={LEDGER}", file=sys.stderr)
    sys.exit(proc.returncode)


def cmd_whoami(agents, local, args):
    me, how = detect_self(agents, local)
    print(json.dumps({"self": me, "detected_by": how, "peers": peers_for(me, agents, local),
                      "local_config": str(LOCAL_TOML), "local_agents": str(LOCAL_AGENTS)}, indent=1))


def cmd_ledger(agents, local, args):
    if not LEDGER.exists():
        return
    lines = LEDGER.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(x) for x in lines if x.strip()]
    if args.request_id:
        rows = [r for r in rows if r.get("request_id") == args.request_id]
    for r in rows[-args.limit:]:
        print(json.dumps({k: r.get(k) for k in ("ts", "from", "to", "op", "request_id", "target", "exit")}, ensure_ascii=False))


ACKS = STATE / "a2a" / "acks.jsonl"


def cmd_ack(agents, local, args):
    me, how = (args.from_, "--from") if args.from_ else detect_self(agents, local)
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "request_id": args.request_id, "by": me,
           "detected_by": how, "note": args.note or ""}
    ACKS.parent.mkdir(parents=True, exist_ok=True)
    with ACKS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.chmod(ACKS, 0o600)
    print(json.dumps(dict(row, status="acked"), ensure_ascii=False))


def cmd_acks(agents, local, args):
    if not ACKS.exists():
        return
    for line in ACKS.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if not args.request_id or r.get("request_id", "").startswith(args.request_id):
            print(line)


def cmd_index(agents, local, args):
    lines = ["# Agent index (generated by `a2a index --write`; do not edit by hand)", "",
             "Live, per-caller view: `a2a list`. Details: `a2a show <id>` or the linked file.", "",
             "| id | agent | layer | ops | best for |", "| --- | --- | --- | --- | --- |"]
    for aid in sorted(agents):
        a = agents[aid]
        if a.get("origin") == "local":
            continue
        ops = ", ".join(o for o in OPS if o in (a.get("ops") or {}))
        lines.append(f"| `{aid}` | [{a.get('name', aid)}]({aid}.md) | {a.get('layer', '')} | {ops} | {a.get('best_for', '')} |")
    text = "\n".join(lines) + "\n"
    if args.write:
        (SKILL / "agents" / "INDEX.md").write_text(text, encoding="utf-8")
        print(f"wrote {SKILL / 'agents' / 'INDEX.md'}")
    else:
        print(text)


def cmd_doctor(agents, local, args):
    vars_ = build_vars(local, {})
    me, how = detect_self(agents, local)
    print(f"self={me} ({how})  python={sys.executable}")
    for aid in sorted(agents):
        a = agents[aid]
        problems = []
        for op, spec in (a.get("ops") or {}).items():
            exe = spec["cmd"][0] if spec.get("cmd") else None
            if isinstance(exe, str):
                path = fill(exe, vars_, strict=False)
                if path is None:
                    problems.append(f"{op}: unresolved {exe}")
                elif not (shutil.which(path) or os.path.exists(path)):
                    problems.append(f"{op}: missing {path}")
            for item in spec.get("cmd", [])[1:3]:
                if isinstance(item, str) and item.endswith(".py"):
                    p = fill(item, vars_, strict=False)
                    if p and not os.path.exists(p):
                        problems.append(f"{op}: missing {p}")
        for req in a.get("requires", []):
            problems.append(f"note: {req}")
        state = "on" if a.get("enabled", True) else "off"
        if a.get("hold"):
            state += ", HOLD"
        print(f"- {aid:<12} [{state}] " + ("ok" if not problems else "; ".join(problems)))


# ---------------------------------------------------------------- shared skills

SKILL_IGNORE_DEFAULT = [".system", "synced", "dist", ".DS_Store"]
LAUNCHD_LABEL = "io.github.mcp-true.skills-sync"


def _tree_digest(path: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(path.rglob("*")):
        if "__pycache__" in f.parts or f.name == ".DS_Store" or not f.is_file():
            continue
        h.update(str(f.relative_to(path)).encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def _is_skill(path: Path) -> bool:
    return path.is_dir() and (path / "SKILL.md").is_file()


def skills_plan(agents: dict, local: dict, adopt: bool) -> tuple[Path, list[dict]]:
    conf = local.get("skills") or {}
    canonical = Path(os.path.expanduser(conf.get("canonical", "~/.agents/skills"))).resolve()
    ignore = set(conf.get("ignore", SKILL_IGNORE_DEFAULT))
    per_agent_ignore = conf.get("agent_only") or {}  # {agent_id: [skill names kept private to that agent]}
    shared = {p.name: p for p in canonical.iterdir() if _is_skill(p) and p.name not in ignore} if canonical.is_dir() else {}
    actions: list[dict] = []
    extras: dict[str, list[tuple[str, Path]]] = {}
    for aid in sorted(agents):
        a = agents[aid]
        if not a.get("enabled", True) or not a.get("skills_dir"):
            continue
        d = Path(os.path.expanduser(a["skills_dir"]))
        if d.resolve() == canonical:
            continue
        private = set(per_agent_ignore.get(aid, []))
        for name, src in sorted(shared.items()):
            if name in private:
                continue
            t = d / name
            if t.is_symlink():
                if Path(os.path.realpath(t)) == src.resolve():
                    continue
                if not t.exists():
                    actions.append({"agent": aid, "skill": name, "do": "relink", "path": str(t), "why": "broken link"})
                else:
                    actions.append({"agent": aid, "skill": name, "do": "conflict", "path": str(t),
                                    "why": f"links elsewhere: {os.readlink(t)}"})
            elif t.exists():
                same = _is_skill(t) and _tree_digest(t) == _tree_digest(src)
                actions.append({"agent": aid, "skill": name, "do": "replace" if same else "conflict", "path": str(t),
                                "why": "identical copy" if same else "local copy differs from shared"})
            else:
                actions.append({"agent": aid, "skill": name, "do": "link", "path": str(t)})
        if d.is_dir():
            for t in sorted(d.iterdir()):
                if t.name in shared or t.name in ignore or t.name in private or t.name.startswith("."):
                    continue
                if t.is_symlink() and not t.exists():
                    if os.readlink(t).startswith(str(canonical)):
                        actions.append({"agent": aid, "skill": t.name, "do": "prune", "path": str(t), "why": "shared skill removed"})
                    continue
                if _is_skill(t) and not t.is_symlink():
                    extras.setdefault(t.name, []).append((aid, t))
    for name, owners in sorted(extras.items()):
        digests = {_tree_digest(p) for _, p in owners}
        who = ", ".join(a for a, _ in owners)
        if len(digests) > 1:
            actions.append({"agent": who, "skill": name, "do": "conflict", "path": "; ".join(str(p) for _, p in owners),
                            "why": "agent-only skill with different copies; merge by hand"})
        else:
            actions.append({"agent": who, "skill": name, "do": "adopt" if adopt else "agent-only",
                            "path": "; ".join(str(p) for _, p in owners),
                            "why": "move to shared dir and link back" if adopt else "only this agent sees it (sync --adopt to share)"})
    return canonical, actions


def cmd_skills(agents, local, args):
    if args.skills_cmd == "autosync":
        return skills_autosync(args)
    if args.skills_cmd == "sync":
        # shared skills that are git checkouts follow their upstream (fast-forward only)
        for repo in (local.get("skills") or {}).get("git_pull", []):
            r = subprocess.run(["git", "-C", os.path.expanduser(repo), "pull", "--ff-only", "-q"],
                               capture_output=True, text=True)
            if r.returncode:
                print(f"git pull failed in {repo}: {(r.stderr or r.stdout).strip()[:300]}")
    canonical, actions = skills_plan(agents, local, adopt=getattr(args, "adopt", False))
    if args.skills_cmd == "status" or getattr(args, "dry_run", False):
        print(f"shared skills dir: {canonical}")
        todo = [x for x in actions]
        if not todo:
            print("all agents in sync")
        for x in todo:
            print(f"  {x['do']:<10} {x['agent']:<12} {x['skill']:<28} {x.get('why', '')}")
        return
    backup = STATE / "skill-backups" / time.strftime("sync-%Y%m%dT%H%M%S")
    done = 0
    for x in actions:
        t = Path(x["path"].split("; ")[0])
        if x["do"] == "link":
            t.parent.mkdir(parents=True, exist_ok=True)
            t.symlink_to(canonical / x["skill"])
        elif x["do"] == "relink":
            t.unlink()
            t.symlink_to(canonical / x["skill"])
        elif x["do"] == "prune":
            t.unlink()
        elif x["do"] == "replace":
            backup.mkdir(parents=True, exist_ok=True)
            shutil.move(str(t), backup / f"{x['agent']}--{x['skill']}")
            t.symlink_to(canonical / x["skill"])
        elif x["do"] == "adopt":
            paths = [Path(p) for p in x["path"].split("; ")]
            dest = canonical / x["skill"]
            shutil.copytree(paths[0], dest, symlinks=True)
            backup.mkdir(parents=True, exist_ok=True)
            for p, aid in zip(paths, x["agent"].split(", ")):
                shutil.move(str(p), backup / f"{aid}--{x['skill']}")
                p.symlink_to(dest)
        else:
            continue
        done += 1
        if not args.quiet:
            print(f"{x['do']:<8} {x['agent']:<12} {x['skill']}")
    if any(x["do"] == "adopt" for x in actions):
        args.adopt = False
        return cmd_skills(agents, local, args)  # link the newly shared skills into every other agent
    left = [x for x in actions if x["do"] in ("conflict", "agent-only")]
    if not args.quiet or left:
        print(f"applied {done} change(s); {len(left)} left for review (a2a skills status)"
              + (f"; backups in {backup}" if backup.exists() else ""))


def skills_autosync(args):
    plist = HOME / "Library/LaunchAgents" / f"{LAUNCHD_LABEL}.plist"
    if args.uninstall:
        subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
        plist.unlink(missing_ok=True)
        print(f"removed {plist}")
        return
    conf = load_local().get("skills") or {}
    canonical = os.path.expanduser(conf.get("canonical", "~/.agents/skills"))
    log = STATE / "a2a" / "skills-sync.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    body = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
 <key>Label</key><string>{LAUNCHD_LABEL}</string>
 <key>ProgramArguments</key><array>
  <string>{sys.executable}</string><string>{os.path.abspath(__file__)}</string>
  <string>skills</string><string>sync</string><string>--quiet</string></array>
 <key>WatchPaths</key><array><string>{canonical}</string></array>
 <key>StartInterval</key><integer>3600</integer>
 <key>RunAtLoad</key><true/>
 <key>StandardOutPath</key><string>{log}</string>
 <key>StandardErrorPath</key><string>{log}</string>
</dict></plist>
"""
    plist.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
    plist.write_text(body)
    r = subprocess.run(["launchctl", "load", str(plist)], capture_output=True, text=True)
    print(f"installed {plist} (watches {canonical}, hourly fallback); log {log}" + (f"\n{r.stderr}" if r.returncode else ""))


def main():
    p = argparse.ArgumentParser(prog="a2a", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--from", dest="from_", help="caller agent id (default: auto-detect)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list", help="roster for this caller (the head)")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("show", help="how to call one agent")
    s.add_argument("agent")
    sub.add_parser("whoami")
    s = sub.add_parser("ledger", help="recent dispatches")
    s.add_argument("--request-id")
    s.add_argument("--limit", type=int, default=20)
    s = sub.add_parser("index", help="regenerate agents/INDEX.md")
    s.add_argument("--write", action="store_true")
    sub.add_parser("doctor", help="check adapters exist on this machine")
    s = sub.add_parser("ack", help="receiver: confirm you received request_id (written to the shared receipt log)")
    s.add_argument("--request-id", required=True)
    s.add_argument("--note")
    s = sub.add_parser("acks", help="read receipts written by `a2a ack` (prefix match on --request-id)")
    s.add_argument("--request-id")
    s = sub.add_parser("skills", help="keep every agent's skills dir linked to one shared dir")
    ss = s.add_subparsers(dest="skills_cmd", required=True)
    ss.add_parser("status")
    x = ss.add_parser("sync")
    x.add_argument("--adopt", action="store_true", help="move agent-only skills into the shared dir")
    x.add_argument("--dry-run", action="store_true")
    x.add_argument("--quiet", action="store_true")
    x = ss.add_parser("autosync", help="install a launchd job that syncs when the shared dir changes (macOS)")
    x.add_argument("--uninstall", action="store_true")
    for op in OPS:
        s = sub.add_parser(op, help=f"{op} via the agent's declared route")
        s.add_argument("agent")
        s.add_argument("--to", help="existing native session/thread/conversation id (or URL)")
        s.add_argument("--request-id")
        s.add_argument("--cwd")
        s.add_argument("--project")
        s.add_argument("--model")
        s.add_argument("--title")
        s.add_argument("--delivery", help="steer (default) | queue | interrupt, where supported")
        s.add_argument("--host")
        s.add_argument("--sandbox")
        s.add_argument("--url")
        s.add_argument("--wait")
        s.add_argument("--message", help="prompt text instead of stdin")
        s.add_argument("--var", action="append", help="extra template var k=v")
        s.add_argument("--no-header", dest="header", action="store_false",
                       help="do not prepend the [a2a from=.. request_id=..] line")
        s.add_argument("--allow-self", action="store_true")
        s.add_argument("--override-hold", action="store_true", help="send to an agent on hold (only on explicit user request)")
        s.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    agents, local = load_registry()
    if args.cmd in OPS:
        args.op = args.cmd
        return cmd_op(agents, local, args)
    return {"list": cmd_list, "show": cmd_show, "whoami": cmd_whoami, "ledger": cmd_ledger,
            "index": cmd_index, "doctor": cmd_doctor, "skills": cmd_skills,
            "ack": cmd_ack, "acks": cmd_acks}[args.cmd](agents, local, args)


if __name__ == "__main__":
    main()
