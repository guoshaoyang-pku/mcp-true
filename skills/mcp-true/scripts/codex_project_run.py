#!/usr/bin/env python3
"""Create one durable local Codex project chat and run its first turn."""

import argparse
from contextlib import ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

from codex_project import AppServer, resolve_project
from codex_owned_turn import endpoint, followup_listener, next_owner_event
from codex_models import DEFAULT_MODEL, MODELS, MODEL_HELP, choose_model


STATE = Path.home() / ".local/state/mcp-true/codex-project-runs"
ACTIVE = {"starting", "thread_created", "running"}


def save(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as fp:
        try:
            json.dump(data, fp, ensure_ascii=False)
            fp.flush()
            os.fsync(fp.fileno())
            os.replace(fp.name, path)
        finally:
            Path(fp.name).unlink(missing_ok=True)


def read(path):
    return json.loads(path.read_text())


def status(folder):
    row = read(folder / "receipt.json")
    if row["status"] in ACTIVE:
        with (folder / "owner.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return row
            row = read(folder / "receipt.json")
            if row["status"] in ACTIVE:
                return dict(row, status="unconfirmed", error="Owner exited. Inspect the original request and chat before any new dispatch.")
    return row


def run(server, req, row, update):
    model = choose_model(req.get("model"))
    project = resolve_project(server, req["project"])
    roots = [Path(root["path"]).resolve() for root in project["roots"]]
    if req["cwd"]:
        candidate = Path(req["cwd"])
        if not candidate.is_absolute():
            raise ValueError("cwd must be absolute")
        cwd = candidate.resolve(strict=True)
        if not any(cwd == p or p in cwd.parents for p in roots):
            raise ValueError("cwd is outside the selected project's registered roots")
    elif len(roots) == 1:
        cwd = roots[0]
    else:
        raise ValueError("choose an explicit cwd within one of this project's roots")
    if not cwd.is_dir():
        raise ValueError("project working directory is unavailable")
    row.update(requested_model=model, project_id=project["id"], project_name=project["name"], cwd=str(cwd))
    # After a mutating RPC is attempted its response may be lost. Never replay it.
    row["mutation_attempted"] = True
    update()
    created = server.request("thread/start", {"projectId": project["id"], "cwd": str(cwd),
                            "model": model, "sandbox": req["sandbox"], "approvalPolicy": "never", "ephemeral": False})
    thread = created["thread"]
    thread_id = str(uuid.UUID(thread["id"]))
    row.update(status="thread_created", thread_id=thread_id, model=created.get("model"), source=thread.get("source"),
               url=f"codex://threads/{thread_id}")
    update()
    if (thread.get("projectId") != project["id"] or thread.get("ephemeral")
            or Path(thread["cwd"]).resolve() != cwd):
        raise RuntimeError("Codex returned an unexpected project, working directory or ephemeral thread")
    if row["model"] != model:
        raise RuntimeError(f"Requested {model} but Codex selected {row['model']!r}; no turn was sent")
    # Bind before advertising the running turn so the caller can steer immediately.
    with ExitStack() as resources:
        address = endpoint(thread_id)
        try:
            address.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            lock = resources.enter_context(address.with_suffix(".lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            listener = resources.enter_context(followup_listener(address))
        except OSError as exc:
            row["followup_error"] = str(exc)
            listener = None
        run_first_turn(server, req, row, update, listener)


def run_first_turn(server, req, row, update, listener):
    thread_id = row["thread_id"]
    project_id = row["project_id"]
    model = row["requested_model"]
    started = server.request("turn/start", {"threadId": thread_id, "model": model,
                             "input": [{"type": "text", "text": req["prompt"]}]})["turn"]
    row.update(status="running", turn_id=started["id"])
    update()
    if req["title"]:
        try:
            server.request("thread/name/set", {"threadId": thread_id, "name": req["title"]})
        except RuntimeError as exc:
            row["title_error"] = str(exc)
    def check_list():
        try:
            items = server.request("thread/list", {"projectId": project_id, "includedThreadIds": [thread_id],
                                                    "limit": 1})["data"]
            row["project_list_verified"] = any(t.get("id") == thread_id and t.get("projectId") == project_id
                                                and t.get("source") == row["source"] for t in items)
        except (RuntimeError, TimeoutError) as exc:
            row["list_error"] = str(exc)
        update()
    check_list()
    while True:
        try:
            msg = next_owner_event(server, listener, thread_id, row["turn_id"], 60)
        except TimeoutError:
            msg = None
        if msg is None:
            if not row["project_list_verified"]:
                check_list()
            continue
        if "id" in msg and "method" in msg:
            server.reject(msg["id"], "Unattended project runs do not grant interactive tool approval.")
            continue
        p = msg.get("params") or {}
        if p.get("threadId") != thread_id:
            continue
        if msg.get("method") == "model/rerouted" and p.get("turnId") == row["turn_id"]:
            row.update(model=p["toModel"], reroute_reason=p.get("reason"))
            update()
        if msg.get("method") == "turn/completed" and p["turn"]["id"] == row["turn_id"]:
            final = p["turn"]
            row["status"] = final["status"]
            if final.get("error"):
                row["turn_error"] = final["error"]
            check_list()
            return


def supervise(folder, lock_fd):
    with os.fdopen(lock_fd, "a"):
        row = read(folder / "receipt.json")
        def update():
            save(folder / "receipt.json", row)
        try:
            req = read(folder / "request.json")
            with AppServer() as server:
                run(server, req, row, update)
        except Exception as exc:
            row.update(status="unconfirmed" if row.get("mutation_attempted") else "blocked", error=str(exc))
            update()


def start(folder, req, wait_seconds):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    req = dict(req)
    model = choose_model(req.get("model"))
    # Keep old no-model request identities for idempotent retries. Persist
    # the concrete choice separately for all newly accepted requests.
    identity = {k: v for k, v in req.items() if k != "model"}
    if model != DEFAULT_MODEL:
        identity["model"] = model
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    req["model"] = model
    with (folder / "submit.lock").open("a") as submit_lock:
        fcntl.flock(submit_lock, fcntl.LOCK_EX)
        receipt = folder / "receipt.json"
        if receipt.exists():
            if read(receipt)["digest"] != digest:
                raise ValueError("request ID is already used with different inputs")
        else:
            with (folder / "owner.lock").open("a") as owner:
                fcntl.flock(owner, fcntl.LOCK_EX)
                row = dict(status="starting", request_id=folder.name, digest=digest, requested_model=model, project_list_verified=False)
                save(folder / "request.json", req)
                save(receipt, row)
                try:
                    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "_run", str(folder),
                                      str(owner.fileno())], pass_fds=(owner.fileno(),), start_new_session=True,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except OSError as exc:
                    save(receipt, dict(row, status="blocked", error=str(exc)))
    deadline = time.monotonic() + wait_seconds
    while True:
        row = status(folder)
        if row["status"] not in ACTIVE or row["project_list_verified"] or time.monotonic() >= deadline:
            return row
        time.sleep(min(0.1, max(0, deadline - time.monotonic())))


def main():
    os.umask(0o077)
    if len(sys.argv) == 4 and sys.argv[1] == "_run":
        supervise(Path(sys.argv[2]), int(sys.argv[3]))
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    send = commands.add_parser("start", help="submit a new project chat; prompt comes from stdin")
    send.add_argument("--project", required=True)
    send.add_argument("--title")
    send.add_argument("--model", choices=MODELS, default=DEFAULT_MODEL, help=MODEL_HELP)
    send.add_argument("--cwd")
    send.add_argument("--sandbox", choices=["read-only", "workspace-write"], default="read-only")
    send.add_argument("--wait-seconds", type=int, default=8)
    query = commands.add_parser("status")
    for cmd in (send, query):
        cmd.add_argument("--request-id", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}", args.request_id):
        parser.error("invalid request ID")
    folder = STATE / args.request_id
    try:
        if args.action == "start":
            default_home = Path.home() / ".codex"
            if Path(os.environ.get("CODEX_HOME", str(default_home))).expanduser().resolve() != default_home.resolve():
                raise ValueError("this adapter targets the local desktop Codex home; CODEX_HOME selects another instance")
            if not 0 <= args.wait_seconds <= 60:
                raise ValueError("wait-seconds must be 0–60")
            req = {k: getattr(args, k) for k in ("project", "title", "cwd", "sandbox", "model")}
            req["prompt"] = sys.stdin.read()
            if not req["prompt"].strip():
                raise ValueError("a nonempty prompt on stdin is required")
            row = start(folder, req, args.wait_seconds)
        else:
            row = status(folder)
    except FileNotFoundError:
        row = {"status": "unknown_request", "request_id": args.request_id}
    except (ValueError, OSError) as exc:
        row = {"status": "error", "request_id": args.request_id, "error": str(exc)}
    print(json.dumps(row, ensure_ascii=False))
    return int(row["status"] in {"error", "unknown_request", "blocked", "unconfirmed", "failed", "interrupted"})


if __name__ == "__main__":
    sys.exit(main())
