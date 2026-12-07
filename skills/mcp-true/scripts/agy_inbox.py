#!/usr/bin/env python3
"""Pass authorized follow-ups to an existing Antigravity App conversation.

Install this script's 'hook' command as an Antigravity PreInvocation hook.
'send' only queues locally. The hook cannot wake an idle conversation.
After a hook claims a request, verify its marker in the original conversation
before retrying: a crash between committing the claim and App ingestion is
ambiguous, and the same request is never automatically injected twice.
"""

from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import time
import uuid


DEFAULT_STATE = Path.home() / ".local/share/mcp-true/agy-inbox"
APP_DATA = Path.home() / ".gemini/antigravity"
SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY NOT NULL, conversation TEXT NOT NULL,
    body TEXT NOT NULL, ttl INTEGER NOT NULL, expires REAL NOT NULL, claimed REAL
)
"""


def full_uuid(value: str) -> str:
    normalized = str(uuid.UUID(value))
    if normalized != value.lower():
        raise ValueError("provide the full hyphenated conversation UUID")
    return normalized


def transcript(root: Path, conversation: str) -> Path:
    return root / "brain" / conversation / ".system_generated/logs/transcript.jsonl"


def database(state: Path, *, create: bool) -> sqlite3.Connection | None:
    path = state / "inbox.sqlite3"
    if create:
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        directory = state.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.getuid()
            or directory.st_mode & 0o077):
        raise ValueError("state directory must be private (0700) and owned by this user")
    if create:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or info.st_nlink != 1):
        raise ValueError("inbox database must be a private regular file owned by this user")
    db = sqlite3.connect(path, timeout=3)
    db.row_factory = sqlite3.Row
    if create:
        db.execute(SCHEMA)
    return db


def receipt(row: sqlite3.Row) -> dict:
    if row["claimed"] is not None:
        status = "hook_claimed"
        detail = "Claim committed; verify the marker in the original conversation. No automatic replay."
    elif time.time() >= row["expires"]:
        status = "expired"
        detail = "The hook did not claim this request before expiry."
    else:
        status = "queued"
        detail = "Requires an enabled App PreInvocation hook and a model call before expiry. Cannot wake an idle chat."
    return {"status": status, "request_id": row["request_id"], "conversation_id": row["conversation"],
            "expires_at": row["expires"], "claimed_at": row["claimed"], "detail": detail}


def marked_message(request_id: str, body: str) -> str:
    return f"[mcp-true external agent | request_id={request_id}]\n{body}"


def verify_transcript(path: Path, row: sqlite3.Row, result: dict) -> None:
    if result["status"] != "hook_claimed":
        result["transcript_check"] = "not_claimed"
        return
    expected = marked_message(row["request_id"], row["body"])
    wrapped = f"<USER_REQUEST>\n{expected}\n</USER_REQUEST>"
    try:
        with path.open("rb") as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                if (not isinstance(event, dict) or event.get("type") != "USER_INPUT"
                        or event.get("source") != "USER_EXPLICIT" or type(event.get("step_index")) is not int):
                    continue
                content = event.get("content")
                # An assistant quotation, tool output, or a partial user input
                # bearing the marker is insufficient evidence of receipt.
                if not isinstance(content, str):
                    continue
                if content != expected and content != wrapped:
                    if not content.startswith(wrapped + "\n"):
                        continue
                    tail = content[len(wrapped):].lstrip()
                    if tail and not tail.startswith(("<ADDITIONAL_METADATA>", "<USER_SETTINGS_CHANGE>")):
                        continue
                result.update(status="observed_in_transcript", transcript_check="matched",
                              step_index=event["step_index"], detail="Exact user input recorded. Agent reply unverified.")
                return
    except OSError:
        result["transcript_check"] = "unavailable"
        return
    result["transcript_check"] = "not_observed"


def sender(args: argparse.Namespace) -> dict:
    conversation = full_uuid(args.conversation_id)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", args.request_id):
        raise ValueError("request-id must be 1–128 ASCII letters, digits, dots, underscores or hyphens")
    creating = args.command == "send"
    if creating:
        if not transcript(args.app_data_dir, conversation).is_file():
            raise ValueError("no transcript for this exact Antigravity App conversation")
        body = args.message if args.message is not None else sys.stdin.read(65537)
        if not body.strip() or len(body.encode("utf-8")) > 65536:
            raise ValueError("message must be nonempty and at most 65536 UTF-8 bytes")
        if args.ttl_seconds <= 0:
            raise ValueError("ttl-seconds must be positive")
    db = database(args.state_dir, create=creating)
    if db is None:
        raise ValueError("unknown request")
    with closing(db), db:
        if creating:
            db.execute("INSERT INTO requests(request_id, conversation, body, ttl, expires) "
                       "VALUES (?, ?, ?, ?, ?) ON CONFLICT(request_id) DO NOTHING",
                       (args.request_id, conversation, body, args.ttl_seconds, time.time() + args.ttl_seconds))
        row = db.execute("SELECT * FROM requests WHERE request_id = ?", (args.request_id,)).fetchone()
        if row is None or row["conversation"] != conversation:
            raise ValueError("request ID unavailable for this conversation")
        if creating and (row["body"] != body or row["ttl"] != args.ttl_seconds):
            raise ValueError("request ID already used with different parameters")
        result = receipt(row)
    if not creating and args.verify_transcript:
        verify_transcript(transcript(args.app_data_dir, conversation), row, result)
    return result


def hook(args: argparse.Namespace, event: dict) -> dict:
    if event.get("hookEventName") != "PreInvocation":
        return {}
    conversation = full_uuid(event["conversationId"])
    expected = transcript(args.app_data_dir, conversation)
    if Path(event.get("transcriptPath", "")).expanduser() != expected:
        return {}
    db = database(args.state_dir, create=False)
    if db is None:
        return {}
    # Commit the claim before handing the step to the host. Losing stdout may
    # require reconciliation, but retrying a request after a crash is idempotent.
    with closing(db), db:
        row = db.execute(
            "UPDATE requests SET claimed = ? WHERE rowid = (SELECT rowid FROM requests "
            "WHERE conversation = ? AND claimed IS NULL AND expires > ? ORDER BY rowid LIMIT 1) "
            "RETURNING request_id, body", (time.time(), conversation, time.time()),
        ).fetchone()
    if row is None:
        return {}
    text = marked_message(row["request_id"], row["body"])
    return {"injectSteps": [{"userMessage": text}]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--app-data-dir", type=Path, default=APP_DATA, help="Antigravity App data directory")
    commands = parser.add_subparsers(dest="command", required=True)
    send = commands.add_parser("send", help="queue a follow-up; local acceptance only")
    send.add_argument("--message", help="message text (default: standard input)")
    send.add_argument("--ttl-seconds", type=int, default=300, help="validity window from first submission (default: 300)")
    status = commands.add_parser("status", help="inspect local request status")
    status.add_argument("--verify-transcript", action="store_true",
                        help="check this App conversation for the exact user input after a hook claim")
    for command in (send, status):
        command.add_argument("--conversation-id", required=True)
        command.add_argument("--request-id", required=True)
    commands.add_parser("hook", help="consume an Antigravity App PreInvocation event from stdin")
    args = parser.parse_args()
    args.app_data_dir = args.app_data_dir.expanduser().absolute()
    os.umask(0o077)
    try:
        result = hook(args, json.load(sys.stdin)) if args.command == "hook" else sender(args)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, sqlite3.Error) as exc:
        if args.command == "hook":
            print(f"mcp-true inbox hook: {exc}", file=sys.stderr)
            print("{}")
            return 0  # Leave the host conversation running.
        print(json.dumps({"status": "error", "detail": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
