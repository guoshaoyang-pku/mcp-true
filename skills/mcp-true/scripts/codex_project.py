#!/usr/bin/env python3
"""Resolve local Codex projects and attach existing chats with the app-server API."""

import argparse
from collections import deque
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import time
import uuid


DESKTOP_CLI = Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")


class RPCError(RuntimeError):
    def __init__(self, method, error):
        super().__init__(f"{method}: {error.get('message', 'app-server error')}")
        self.code = error.get("code")


class AppServer:
    """Single-owner JSONL connection. Preserve notifications arriving during RPC calls."""

    def __init__(self, codex_binary=None):
        self.binary = codex_binary or (str(DESKTOP_CLI) if DESKTOP_CLI.is_file() else shutil.which("codex"))
        self.proc = None
        self.buffer = bytearray()
        self.pending = deque()
        self.sequence = 0

    def __enter__(self):
        if not self.binary:
            raise ValueError("Codex executable missing; install Codex or specify --codex")
        self.proc = subprocess.Popen([self.binary, "app-server", "--stdio"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            self.request("initialize", {"clientInfo": {"name": "mcp_true_projects", "version": "1"},
                                        "capabilities": {"experimentalApi": True}})
            self.notify("initialized")
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *_):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        finally:
            self.proc.stdout.close()

    def _send(self, value):
        data = (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def notify(self, method, params=None):
        msg = {"method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

    def respond(self, request_id, result):
        self._send({"id": request_id, "result": result})

    def reject(self, request_id, message):
        self._send({"id": request_id, "error": {"code": -32601, "message": message}})

    def _read(self, deadline):
        while True:
            end = self.buffer.find(b"\n")
            if end >= 0:
                raw = bytes(self.buffer[:end])
                del self.buffer[:end + 1]
                return json.loads(raw)
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.proc.stdout], [], [], remaining)[0]:
                raise TimeoutError("timed out waiting for Codex app-server")
            block = os.read(self.proc.stdout.fileno(), 65536)
            if not block:
                raise RuntimeError("Codex app-server closed the connection")
            self.buffer.extend(block)

    def next_message(self, timeout=20):
        if self.pending:
            return self.pending.popleft()
        return self._read(time.monotonic() + timeout)

    def request(self, method, params, timeout=20):
        self.sequence += 1
        request_id = self.sequence
        self._send({"id": request_id, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while True:
            message = self._read(deadline)
            if message.get("id") == request_id and "method" not in message:
                if "error" in message:
                    raise RPCError(method, message["error"])
                return message["result"]
            self.pending.append(message)


def resolve_project(server, selector):
    if not selector:
        raise ValueError("supply an exact project name, absolute root path or app-server project ID")
    path = Path(selector).expanduser()
    target_path = path.resolve() if path.is_absolute() else None
    cursor = None
    seen = set()
    matches = []
    while True:
        params = {"limit": 100}
        if cursor:
            params["cursor"] = cursor
        page = server.request("project/list", params)
        for project in page["data"]:
            if project["id"] == selector:
                return project
            if target_path is not None:
                match = any(Path(root["path"]).resolve() == target_path for root in project["roots"])
            else:
                match = selector == project["name"]
            if match:
                matches.append(project)
        cursor = page.get("nextCursor")
        if not cursor:
            break
        if cursor in seen:
            raise RuntimeError("repeated Codex project/list cursor")
        seen.add(cursor)
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ValueError("ambiguous project; provide its app-server project ID or unique absolute root path")
    raise ValueError(f"unknown local Codex project: {selector}; use its registered absolute root path")


def project_receipt(project):
    return {"project_id": project["id"], "project_name": project["name"],
            "roots": [root["path"] for root in project["roots"]]}


def attach_thread(server, project, thread_id, allow_move=False):
    thread_id = str(uuid.UUID(thread_id))
    params = {"threadId": thread_id, "includeTurns": False}
    deadline = time.monotonic() + 8
    while True:
        try:
            thread = server.request("thread/read", params)["thread"]
            break
        except RPCError as exc:
            if "not found" not in str(exc).lower() or time.monotonic() >= deadline:
                raise
            time.sleep(0.25)
    if thread["id"] != thread_id or thread.get("ephemeral"):
        raise ValueError("Codex did not return the requested persistent thread")
    current = thread["projectId"]
    if current != project["id"]:
        if current and not allow_move:
            raise ValueError("thread already belongs to another project; use --move only for an intentional transfer")
        server.request("thread/metadata/update", {"threadId": thread_id, "projectId": project["id"]})
        thread = server.request("thread/read", params)["thread"]
    if thread["id"] != thread_id or thread["projectId"] != project["id"]:
        raise RuntimeError("Codex did not confirm the requested project binding")
    page = server.request("thread/list", {"projectId": project["id"], "includedThreadIds": [thread_id], "limit": 1})
    listed = any(row["id"] == thread_id and row["projectId"] == project["id"] for row in page["data"])
    return {"status": "attached", **project_receipt(project), "thread_id": thread_id,
            "url": f"codex://threads/{thread_id}", "cwd": thread["cwd"],
            "default_project_listed": listed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", help="path to the desktop-matched Codex executable")
    subs = parser.add_subparsers(dest="command", required=True)
    resolve = subs.add_parser("resolve", help="look up an existing local project without changing it")
    attach = subs.add_parser("attach", help="bind an existing persistent thread; starts no turn")
    for command in (resolve, attach):
        command.add_argument("--project", required=True, help="exact name, absolute root, or app-server project ID")
    attach.add_argument("--thread-id", required=True)
    attach.add_argument("--move", action="store_true", help="allow moving a chat already bound to a different project")
    args = parser.parse_args()
    try:
        with AppServer(args.codex) as server:
            project = resolve_project(server, args.project)
            if args.command == "attach":
                receipt = attach_thread(server, project, args.thread_id, args.move)
            else:
                receipt = {"status": "resolved", **project_receipt(project)}
        print(json.dumps(receipt, ensure_ascii=False))
        return 0
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(json.dumps({"status": "error", "detail": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
