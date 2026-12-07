#!/usr/bin/env python3
"""Deliver a plain-text message to a live local Claude Code / Desktop session.

Uses official `claude agents --json` for exact session discovery and official
Claude Code cross-session tools (`ListAgents` + `SendMessage` over local Unix
domain sockets) without touching the user's UI focus or composer draft.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

DEFAULT_CLAUDE_BIN = os.environ.get(
    "CLAUDE_BIN",
    shutil.which("claude") or str(Path.home() / ".local/bin/claude"),
)


def _read_message(args: argparse.Namespace) -> str:
    if args.message is not None:
        return args.message
    if args.message_file is not None:
        return Path(args.message_file).read_text(encoding="utf-8")
    if not sys.stdin.isatty():
        return sys.stdin.read()
    raise SystemExit("usage: provide --message, --message-file, or stdin")


def _discover_sessions(claude_bin: str, cwd: str) -> list[dict[str, Any]]:
    proc = subprocess.run(
        [claude_bin, "agents", "--json"],
        cwd=cwd,
        text=True,
        capture_output=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"claude agents --json failed (rc={proc.returncode}): "
            f"{(proc.stderr or proc.stdout or '').strip()}"
        )
    data = json.loads(proc.stdout)
    if not isinstance(data, list):
        raise RuntimeError("unexpected non-list output from claude agents --json")
    return data


def _resolve_target(
    sessions: list[dict[str, Any]],
    *,
    session_id: str | None,
    name: str | None,
) -> dict[str, Any]:
    if session_id:
        matches = [s for s in sessions if s.get("sessionId") == session_id]
        if not matches:
            raise LookupError(f"session_id {session_id!r} is not live in claude agents")
        return matches[0]
    assert name is not None
    exact = [s for s in sessions if s.get("name") == name]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise LookupError(
            f"multiple live sessions share name {name!r}; pass --session-id: "
            + ", ".join(str(s.get("sessionId")) for s in exact)
        )
    raise LookupError(f"no live session named {name!r} in claude agents")


def _emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(f"{payload.get('status')}: {payload.get('detail') or payload.get('target_name', '')}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    target_group = ap.add_mutually_exclusive_group(required=True)
    target_group.add_argument("--session-id", help="Exact Claude Code session UUID")
    target_group.add_argument("--name", help="Exact live session title")
    ap.add_argument("--message", help="Plain-text message body")
    ap.add_argument("--message-file", help="Path to plain-text message file")
    ap.add_argument("--cwd", default=os.getcwd(), help="Project directory for claude CLI")
    ap.add_argument("--claude-bin", default=DEFAULT_CLAUDE_BIN)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    message = _read_message(args).strip()
    if not message:
        raise SystemExit("empty message refused")

    try:
        sessions = _discover_sessions(args.claude_bin, args.cwd)
        target = _resolve_target(sessions, session_id=args.session_id, name=args.name)
    except LookupError as exc:
        _emit({"status": "not_live", "detail": str(exc)}, args.json)
        return 3
    except Exception as exc:
        _emit({"status": "blocked", "detail": str(exc)}, args.json)
        return 4

    target_id = str(target.get("sessionId") or "")
    target_name = str(target.get("name") or "")
    target_cwd = str(target.get("cwd") or args.cwd)
    target_status = str(target.get("status") or target.get("state") or "unknown")
    short_id = target_id.split("-")[0]

    if args.dry_run:
        _emit(
            {
                "status": "resolved",
                "target_session_id": target_id,
                "target_name": target_name,
                "target_status": target_status,
                "pid": target.get("pid"),
                "cwd": target_cwd,
            },
            args.json,
        )
        return 0

    relay_prompt = (
        "You are a pure cross-session relay. Perform ONLY these steps and NO others:\n"
        "1. Call ListAgents once to inspect active local peer sessions.\n"
        f"2. Find the peer session matching session name {target_name!r} "
        f"(session UUID {target_id!r}, short handle fragment {short_id!r} or title bracket tag).\n"
        "3. Call SendMessage ONCE to that exact peer session's identifier/address, "
        "passing this exact verbatim plain-text message (do not summarize, alter, or add commands):\n"
        "<<<MESSAGE_BEGIN>>>\n"
        f"{message}\n"
        "<<<MESSAGE_END>>>\n"
        "4. After SendMessage returns, reply concisely with the SendMessage target and result."
    )

    cmd = [
        args.claude_bin,
        "-p",
        relay_prompt,
        "--allowedTools",
        "ListAgents,SendMessage",
        "--permission-mode",
        "bypassPermissions",
        "--no-session-persistence",
        "--effort",
        "low",
        "--output-format",
        "stream-json",
        "--verbose",
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=target_cwd,
            text=True,
            capture_output=True,
            timeout=args.timeout,
        )
    except subprocess.TimeoutExpired:
        _emit(
            {
                "status": "blocked",
                "detail": f"claude -p relay timed out after {args.timeout}s",
                "target_session_id": target_id,
                "target_name": target_name,
            },
            args.json,
        )
        return 4

    tool_uses: list[dict[str, Any]] = []
    tool_results: list[dict[str, Any]] = []
    result_text = ""
    result_error = False

    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        etype = ev.get("type")
        if etype == "assistant":
            msg = ev.get("message") or {}
            for block in msg.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tool_uses.append(
                        {
                            "id": block.get("id"),
                            "name": block.get("name"),
                            "input": block.get("input"),
                        }
                    )
        elif etype == "user":
            msg = ev.get("message") or {}
            for block in msg.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    tool_results.append(
                        {
                            "tool_use_id": block.get("tool_use_id"),
                            "is_error": bool(block.get("is_error")),
                            "content": block.get("content"),
                        }
                    )
        elif etype == "result":
            result_text = str(ev.get("result") or "")
            result_error = bool(ev.get("is_error"))

    send_uses = [t for t in tool_uses if t.get("name") == "SendMessage"]
    send_ids = {t.get("id") for t in send_uses}
    send_results = [r for r in tool_results if r.get("tool_use_id") in send_ids]
    send_ok = bool(send_uses) and bool(send_results) and not any(
        r.get("is_error") for r in send_results
    )

    if proc.returncode != 0 or result_error or not send_ok:
        _emit(
            {
                "status": "blocked",
                "target_session_id": target_id,
                "target_name": target_name,
                "target_status_before": target_status,
                "returncode": proc.returncode,
                "send_uses": send_uses,
                "send_results": send_results,
                "reply": result_text,
                "stderr_tail": (proc.stderr or "")[-600:],
            },
            args.json,
        )
        return 4

    _emit(
        {
            "status": "sent",
            "target_session_id": target_id,
            "target_name": target_name,
            "target_status_before": target_status,
            "send_uses": send_uses,
            "send_results": send_results,
            "reply": result_text,
        },
        args.json,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
