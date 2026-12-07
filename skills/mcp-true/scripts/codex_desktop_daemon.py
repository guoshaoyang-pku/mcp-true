"""Steer a turn already owned by the user's local Codex daemon, without activating the UI."""

import ctypes
import json
import os
from pathlib import Path
import socket
import stat
import struct
import sys
import time
import uuid


CONTROL = Path.home() / ".codex/app-server-control/app-server-control.sock"


def websocket_client():
    try:
        from websocket import create_connection
    except ImportError:
        # This Mac also has websocket-client in its base Miniconda environment.
        # The package is pure Python. Do not leave the environment on sys.path.
        packages = sorted((Path.home() / "miniconda3/lib").glob("python*/site-packages/websocket/__init__.py"))
        if not packages:
            raise
        sys.path.append(str(packages[-1].parents[1]))
        try:
            from websocket import create_connection
        finally:
            sys.path.pop()
    return create_connection


def connect():
    create_connection = websocket_client()
    path = CONTROL.resolve(strict=True)
    entry = path.stat()
    parent = path.parent.stat()
    if (not stat.S_ISSOCK(entry.st_mode) or entry.st_uid != os.getuid()
            or parent.st_uid != os.getuid() or parent.st_mode & 0o022):
        raise PermissionError("Codex daemon control socket is not in a user-owned protected directory")
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(4)
        sock.connect(str(path))
        if sys.platform == "darwin":
            uid, gid = ctypes.c_uint(), ctypes.c_uint()
            if ctypes.CDLL(None).getpeereid(sock.fileno(), ctypes.byref(uid), ctypes.byref(gid)) != 0:
                raise PermissionError("could not verify Codex daemon peer")
            peer_uid = uid.value
        elif hasattr(socket, "SO_PEERCRED"):
            creds = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            peer_uid = struct.unpack("3i", creds)[1]
        else:
            raise PermissionError("Codex daemon peer UID check unavailable")
        if peer_uid != os.getuid():
            raise PermissionError("Codex daemon peer belongs to another user")
        return create_connection("ws://localhost/", socket=sock, timeout=4, suppress_origin=True)
    except BaseException:
        sock.close()
        raise


class RPCError(Exception):
    pass


def rpc(ws, ident, method, params):
    deadline = time.monotonic() + 5
    ws.send(json.dumps({"id": ident, "method": method, "params": params}, ensure_ascii=False))
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Codex daemon RPC timeout")
        ws.settimeout(remaining)
        raw = ws.recv()
        if not raw:
            raise ConnectionError("Codex daemon disconnected")
        packet = json.loads(raw)
        if "method" in packet or packet.get("id") != ident:
            continue
        if "error" in packet:
            raise RPCError(str(packet["error"].get("message", "Codex daemon rejected RPC"))[:360])
        return packet["result"]


def try_send(thread, previous_turn, action, message):
    """Return submitted on protocol acceptance; the caller verifies the persisted message."""
    if action not in {"steer", "send"} or not isinstance(message, str) or not message.strip():
        return {"status": "blocked", "detail": "Invalid follow-up action or message."}
    if not all(isinstance(x, str) and x for x in (thread, previous_turn)):
        return {"status": "blocked", "detail": "Missing target thread or previous turn ID."}
    try:
        if str(uuid.UUID(thread)) != thread:
            raise ValueError
    except ValueError:
        return {"status": "blocked", "detail": "Invalid target thread ID."}
    if action == "send":
        # turn/start can append to a concurrently started turn; it has no expected-idle CAS.
        return {"status": "unavailable", "detail": "The shared daemon has no conditional idle turn/start."}

    ws = None
    attempted = False
    try:
        ws = connect()
        hello = rpc(ws, 1, "initialize", {"clientInfo": {"name": "mcp_true_daemon", "version": "1"}})
        if Path(hello["codexHome"]).resolve() != (Path.home() / ".codex").resolve():
            return {"status": "blocked", "detail": "Daemon is running a different Codex home."}
        ws.send(json.dumps({"method": "initialized"}))
        params = {"limit": 100}
        seen = set()
        while True:
            page = rpc(ws, 2, "thread/loaded/list", params)
            if thread in page["data"]:
                break
            cursor = page.get("nextCursor")
            if not cursor:
                return {"status": "unavailable", "detail": "The local daemon has not loaded this chat."}
            if cursor in seen:
                return {"status": "unavailable", "detail": "Daemon returned a repeated loaded-thread cursor."}
            seen.add(cursor)
            params["cursor"] = cursor
        meta = rpc(ws, 3, "thread/read", {"threadId": thread})["thread"]
        if meta["id"] != thread:
            return {"status": "blocked", "detail": "Daemon returned a different thread."}
        state = meta["status"]["type"]
        if state == "notLoaded":
            return {"status": "unavailable", "detail": "The local daemon does not own this active chat."}
        if state != "active":
            return {"status": "blocked", "detail": "The daemon thread is no longer active; recheck its turn."}
        latest = rpc(ws, 4, "thread/turns/list", {"threadId": thread, "sortDirection": "desc",
                                                  "limit": 1, "itemsView": "notLoaded"})["data"]
        if not latest or latest[0]["id"] != previous_turn or latest[0]["status"] != "inProgress":
            return {"status": "blocked", "detail": "The daemon's latest turn no longer matches the expected active turn."}
        attempted = True
        receipt = rpc(ws, 5, "turn/steer", {"threadId": thread, "expectedTurnId": previous_turn,
                                           "input": [{"type": "text", "text": message}]})
        if receipt["turnId"] != previous_turn:
            return {"status": "unconfirmed", "detail": "Daemon receipt did not match the expected turn."}
        return {"status": "submitted", "thread": thread, "turn_id": previous_turn, "transport": "daemon"}
    except RPCError as exc:
        return {"status": "blocked" if attempted else "unavailable", "detail": str(exc)}
    except Exception as exc:
        return {"status": "unconfirmed" if attempted else "unavailable",
                "detail": f"Codex daemon {type(exc).__name__}: {exc}"[:400]}
    finally:
        if ws is not None:
            try:
                ws.close(timeout=0)
            except Exception:
                pass
