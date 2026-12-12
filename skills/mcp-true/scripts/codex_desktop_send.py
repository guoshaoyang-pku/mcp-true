"""Send to the owning local desktop UI and verify its native history receipt."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import sys
import time
import uuid

from contextlib import closing

HOME = Path.home()
CODEX = Path(os.environ.get("CODEX_HOME") or HOME / ".codex")
STATE = CODEX / "state_5.sqlite"
HISTORY = CODEX / "thread_history_1.sqlite"
LEDGER = HOME / ".local/state/mcp-true/codex-desktop-sends"


def ui_failure(process):
    """Only exit 3 means the UI stopped before mutating the composer."""
    result = {"status": "unconfirmed"}
    try:
        diagnostic = json.loads(process.stdout)
        result["detail"] = diagnostic["detail"]
        if process.returncode == 3 and diagnostic.get("status") == "blocked":
            result["status"] = "blocked"
        if isinstance(diagnostic.get("code"), str):
            result["code"] = diagnostic["code"]
    except (AttributeError, TypeError, ValueError, KeyError):
        result["detail"] = (process.stdout or process.stderr).strip()[-500:]
    return result


def connect(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)


def desktop_record(thread):
    if not STATE.is_file():
        return None
    with closing(connect(STATE)) as db:
        return db.execute("SELECT cwd, model, archived FROM threads WHERE id=? "
                          "AND source='vscode' AND originator IN ('Codex Desktop', 'mcp_true_projects')", (thread,)).fetchone()


def current_turn(thread):
    with closing(connect(HISTORY)) as db:
        return db.execute("SELECT turn_id, status FROM thread_turns WHERE thread_id=? "
                          "ORDER BY rollout_ordinal DESC LIMIT 1", (thread,)).fetchone()


def checkpoint(thread):
    with closing(connect(HISTORY)) as db:
        return db.execute("SELECT COALESCE(MAX(rollout_ordinal),-1) FROM thread_items WHERE thread_id=?",
                          (thread,)).fetchone()[0]


def delivery(thread, message, mark):
    with closing(connect(HISTORY)) as db:
        rows = db.execute("SELECT turn_id,item_id,item_json FROM thread_items WHERE thread_id=? "
                          "AND rollout_ordinal>? AND item_type='userMessage' ORDER BY rollout_ordinal",
                          (thread, mark))
        for turn, item, payload in rows:
            parts = json.loads(payload).get("content", [])
            if len(parts) == 1 and parts[0].get("type") == "text" and parts[0].get("text") == message:
                return turn, item
    return None


def wait_receipt(row, message, seconds):
    deadline = time.monotonic() + seconds
    while True:
        match = delivery(row["thread"], message, row["mark"])
        if match:
            turn, item = match
            same_turn = turn == row["previous_turn"]
            status = "delivered" if same_turn == (row["action"] == "steer") else "delivered_other_turn"
            return dict(row, status=status, turn_id=turn, message_id=item, same_turn=same_turn)
        if time.monotonic() >= deadline:
            return dict(row, status="unconfirmed",
                        detail=row.get("detail") or "No new message confirmed. Check this request ID before retrying.")
        time.sleep(0.2)


def send(thread, message, request_id, timeout, model=None):
    thread = str(uuid.UUID(thread))
    record = desktop_record(thread)
    if not record or record[2]:
        raise ValueError("Choose an existing unarchived local Codex desktop chat.")
    if not message.strip():
        raise ValueError("The message is empty.")
    request_id = request_id or uuid.uuid4().hex
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,119}", request_id):
        raise ValueError("Invalid request ID.")
    LEDGER.mkdir(parents=True, exist_ok=True, mode=0o700)
    # One sender per chat at a time: concurrent idle sends would all start from the same turn and
    # all but one would be lost. Holding this lock until the receipt is observed makes the next
    # sender see the new running turn and Steer it instead.
    with (LEDGER / f"thread-{thread}.lock").open("a") as thread_lock, closing(
        sqlite3.connect(LEDGER / "receipts.sqlite3", timeout=4)
    ) as db:
        fcntl.flock(thread_lock, fcntl.LOCK_EX)
        db.execute("CREATE TABLE IF NOT EXISTS receipts (id TEXT PRIMARY KEY, digest TEXT, data TEXT)")
        digest = hashlib.sha256((thread + "\0" + message).encode()).hexdigest()
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT digest,data FROM receipts WHERE id=?", (request_id,)).fetchone()
        if prior:
            if prior[0] != digest:
                raise ValueError("Request ID already belongs to another message or chat.")
            row = json.loads(prior[1])
            if row["status"] in {"delivered", "delivered_other_turn"}:
                return row
            if row["status"] != "blocked":
                db.rollback()
                row = wait_receipt(row, message, min(5, timeout))
                if row["status"] in {"delivered", "delivered_other_turn"}:
                    with db:
                        db.execute("UPDATE receipts SET data=? WHERE id=?", (json.dumps(row), request_id))
                return row
            # A blocked receipt is pre-send. Only this state is eligible for another attempt.
            db.execute("DELETE FROM receipts WHERE id=?", (request_id,))

        active = current_turn(thread)
        if not active or active[1] not in {"completed", "failed", "interrupted", "inProgress"}:
            raise ValueError("Could not resolve the target's current turn state.")
        previous_turn, state = active
        action = "steer" if state == "inProgress" else "send"
        row = dict(status="attempting", request_id=request_id, host=socket.gethostname(),
                   thread=thread, previous_turn=previous_turn, action=action, mark=checkpoint(thread),
                   cwd=record[0], model=record[1])
        if model and model != record[1]:
            raise ValueError(f"The desktop chat uses {record[1]}; desktop follow-ups preserve its model.")
        with db:
            db.execute("INSERT INTO receipts VALUES (?,?,?)", (request_id, digest, json.dumps(row)))
        from codex_owned_turn import resume_idle, steer_owned
        from codex_desktop_daemon import try_send

        try:
            if action == "send":
                result = resume_idle(thread, previous_turn, message)
            else:
                result = steer_owned(thread, previous_turn, message)
                if result["status"] == "unavailable":
                    result = try_send(thread, previous_turn, action, message)
            transport = "native"
            if result["status"] == "unavailable" and CODEX.resolve() != (HOME / ".codex").resolve():
                result = {"status": "blocked", "detail": "No desktop UI binding for this Codex home."}
            if result["status"] == "unavailable":
                # Operate only a window already showing this chat. Never select a tab or app.
                transport = "desktop-accessibility"
                cmd = [sys.executable, str(Path(__file__).with_name("codex_desktop_ui.py")),
                       "send", "--thread", thread, "--action", action, "--expected-turn", previous_turn]
                with (LEDGER / "ui.lock").open("a") as control:
                    fcntl.flock(control, fcntl.LOCK_EX)
                    p = subprocess.run(cmd, input=message, text=True, capture_output=True, timeout=20)
                if p.returncode:
                    result = ui_failure(p)
                else:
                    result = {"status": "submitted"}
            row["transport"] = transport
            if result["status"] != "submitted":
                row.update(result)
            if row["status"] != "blocked":
                observed = wait_receipt(row, message, min(timeout, 25))
                if row.get("detail") and observed["status"] == "unconfirmed":
                    observed["detail"] = row["detail"]
                row = observed
        except subprocess.TimeoutExpired:
            row = wait_receipt(row, message, min(timeout, 5))
        with db:
            db.execute("UPDATE receipts SET data=? WHERE id=?", (json.dumps(row), request_id))
        return row
