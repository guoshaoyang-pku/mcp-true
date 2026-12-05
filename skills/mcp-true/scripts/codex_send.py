#!/usr/bin/env python3
"""Send a message into an existing Codex thread — immediate by default.

Policy (mcp-true): steering a live thread is the default send. `codex queue`
is deferred delivery and is used only with --defer, when the user explicitly
asked to defer. If the thread is owned by another client (the Codex Desktop
app holds the thread writer), this tool reports a structured `app_held`
failure and exits non-zero. It never silently falls back to the queue.

Usage:
  codex_send.py --thread <THREAD_ID> --cwd <DIR> --message "..."        # immediate
  codex_send.py --thread <THREAD_ID> --cwd <DIR> - < message.txt         # immediate, stdin
  codex_send.py --thread <THREAD_ID> --message "..." --defer             # explicit defer

Exit codes: 0 sent/completed, 3 app_held (another client owns the thread),
            4 blocked (other failure), 2 usage error.
"""
import argparse
import json
import os
import subprocess
import sys

CODEX = os.environ.get("CODEX_BIN", "codex")


def read_message(args):
    if args.message is not None:
        return args.message
    if args.message_file is not None:
        return open(args.message_file, encoding="utf-8").read()
    if not sys.stdin.isatty():
        return sys.stdin.read()
    raise SystemExit("usage: provide --message, --message-file, or stdin")


def emit(obj, as_json):
    if as_json:
        print(json.dumps(obj, ensure_ascii=False))
    else:
        print(f"{obj.get('status')}: {obj.get('detail', '')}")


def immediate(thread, cwd, message, timeout, as_json):
    argv = [CODEX, "exec", "--skip-git-repo-check", "--json", "-C", cwd, "resume", thread, "-"]
    try:
        p = subprocess.run(argv, input=message, text=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        emit({"status": "blocked", "detail": f"timeout after {timeout}s; reconcile before resending",
              "thread": thread}, as_json)
        return 4
    out = (p.stdout or "") + "\n" + (p.stderr or "")
    if "already has an active writer" in out or "thread-store conflict" in out:
        emit({"status": "app_held",
              "detail": "another client (Codex Desktop) owns the thread writer; "
                        "send through its turn/steer entry or the user's UI; do not queue silently",
              "thread": thread}, as_json)
        return 3
    completed = False
    last_text = None
    for line in (p.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        t = ev.get("type") or ev.get("msg", {}).get("type")
        if t == "turn.completed":
            completed = True
        if t == "item.completed":
            item = ev.get("item") or {}
            if item.get("type") == "agent_message" and item.get("text"):
                last_text = item["text"]
    if p.returncode != 0 or not completed:
        emit({"status": "blocked", "detail": f"codex exec rc={p.returncode}; no turn.completed",
              "thread": thread, "output_tail": out[-800:]}, as_json)
        return 4
    emit({"status": "completed", "thread": thread, "reply": last_text}, as_json)
    return 0


def defer(thread, message, as_json):
    p = subprocess.run([CODEX, "queue", "--thread", thread, "--message", message],
                       text=True, capture_output=True)
    if p.returncode != 0:
        emit({"status": "blocked", "detail": (p.stderr or p.stdout or "").strip()[-400:]}, as_json)
        return 4
    emit({"status": "deferred", "detail": (p.stdout or "").strip(), "thread": thread}, as_json)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--thread", required=True)
    ap.add_argument("--cwd", default=os.getcwd())
    ap.add_argument("--message")
    ap.add_argument("--message-file")
    ap.add_argument("--defer", action="store_true", help="explicitly deferred delivery via codex queue")
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    message = read_message(args)
    if args.defer:
        return defer(args.thread, message, args.json)
    return immediate(args.thread, args.cwd, message, args.timeout, args.json)


if __name__ == "__main__":
    raise SystemExit(main())
