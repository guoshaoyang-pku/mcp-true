#!/usr/bin/env python3
"""Send a message into an existing Codex thread — immediate by default.

Existing local desktop chats use the owning UI. CLI sessions use exec resume.
For desktop delivery, reuse --request-id to reconcile an uncertain receipt.

Usage:
  codex_send.py --thread UUID --request-id ID --message-file prompt.txt --json
  codex_send.py --thread UUID --request-id ID --json < prompt.txt
  codex_send.py --thread UUID --message "..." --defer   # explicit deferral only
"""
import argparse
import json
import os
import sqlite3
import subprocess
import sys

from codex_desktop_send import desktop_record, send as desktop_send
from codex_models import MODELS, MODEL_HELP, choose_model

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


def immediate(thread, cwd, message, timeout, as_json, model=None):
    model = choose_model(model)
    argv = [CODEX, "exec", "--skip-git-repo-check", "--json", "-C", cwd, "resume", "--model", model, thread, "-"]
    try:
        p = subprocess.run(argv, input=message, text=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        emit({"status": "blocked", "detail": f"timeout after {timeout}s; reconcile before resending",
              "thread": thread, "requested_model": model}, as_json)
        return 4
    out = (p.stdout or "") + "\n" + (p.stderr or "")
    if "already has an active writer" in out or "thread-store conflict" in out:
        emit({"status": "app_held",
              "detail": "another client (Codex Desktop) owns the thread writer; "
                        "send through its turn/steer entry or the user's UI; do not queue silently",
              "thread": thread, "requested_model": model}, as_json)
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
              "thread": thread, "requested_model": model, "output_tail": out[-800:]}, as_json)
        return 4
    emit({"status": "completed", "thread": thread, "requested_model": model, "reply": last_text}, as_json)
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
    ap.add_argument("--request-id", help="Stable ID for one desktop follow-up")
    ap.add_argument("--desktop", action="store_true", help="Require an existing local desktop chat")
    ap.add_argument("--cwd", default=os.getcwd())
    source = ap.add_mutually_exclusive_group()
    source.add_argument("--message")
    source.add_argument("--current-draft", action="store_true", help="Send this desktop chat's existing plain-text draft")
    ap.add_argument("--model", choices=MODELS, help=MODEL_HELP)
    source.add_argument("--message-file")
    ap.add_argument("--defer", action="store_true", help="explicitly deferred delivery via codex queue")
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.current_draft:
        if args.defer:
            ap.error("--current-draft uses immediate desktop delivery")
        from codex_desktop_ui import saved_draft
        import uuid
        try:
            args.thread = str(uuid.UUID(args.thread))
            message, has_context = saved_draft(args.thread)
            if not message or has_context:
                raise ValueError("The target has no standalone saved text draft.")
        except (ValueError, OSError, sqlite3.Error) as exc:
            emit({"status": "blocked", "thread": args.thread, "detail": str(exc)}, args.json)
            return 4
        args.desktop = True
        if not args.request_id:
            ap.error("--current-draft needs a stable --request-id")
    else:
        message = read_message(args)
    if args.defer:
        if args.model is not None:
            ap.error("Deferred messages use the receiving thread's model; --model requires immediate delivery")
        return defer(args.thread, message, args.json)
    try:
        if args.desktop or desktop_record(args.thread):
            row = desktop_send(args.thread, message, args.request_id, args.timeout, args.model)
            if args.json:
                emit(row, True)
            else:
                print(f"{row['status']} ({row['request_id']}): {row.get('detail') or row.get('message_id', '')}")
            return 0 if row["status"] == "delivered" else 4
    except (ValueError, OSError, sqlite3.Error) as exc:
        emit({"status": "blocked", "thread": args.thread, "detail": str(exc)}, args.json)
        return 4
    return immediate(args.thread, args.cwd, message, args.timeout, args.json, args.model)


if __name__ == "__main__":
    raise SystemExit(main())
