"""Resume an idle local desktop chat through its official API if the writer is free."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import uuid

from codex_project import AppServer, RPCError

ROOT = Path.home() / ".local/state/mcp-true/turns"


def write_line(stream, obj):
    stream.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())
    stream.flush()


def endpoint(thread):
    return ROOT / (str(uuid.UUID(thread)) + ".sock")


def steer_owned(thread, previous, message):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(6)
        try:
            client.connect(str(endpoint(thread)))
        except (FileNotFoundError, ConnectionRefusedError):
            return {"status": "unavailable"}
        try:
            with client.makefile("rwb") as stream:
                write_line(stream, {"thread": thread, "expected": previous, "message": message})
                return json.loads(stream.readline())
        except (OSError, ValueError) as exc:
            return {"status": "unconfirmed", "detail": str(exc)}


def resume_idle(thread, previous, message):
    cmd = [sys.executable, str(Path(__file__).resolve()), "--worker"]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        write_line(proc.stdin, {"thread": thread, "expected": previous, "message": message})
        proc.stdin.close()
        if select.select([proc.stdout], [], [], 12)[0]:
            return json.loads(proc.stdout.readline())
        return {"status": "unconfirmed", "detail": "Awaiting owner receipt; reconcile original request."}
    except (OSError, ValueError) as exc:
        return {"status": "unconfirmed", "detail": str(exc)}
    finally:
        proc.stdout.close()


def handle_followup(server, listener, thread, turn):
    with listener.accept()[0] as client:
        client.settimeout(4)
        with client.makefile("rwb") as stream:
            try:
                req = json.loads(stream.readline())
                if req["thread"] != thread or req["expected"] != turn or not req["message"].strip():
                    result = {"status": "blocked", "detail": "Target or expected turn changed."}
                else:
                    r = server.request("turn/steer", {"threadId": thread, "expectedTurnId": turn,
                                       "input": [{"type": "text", "text": req["message"]}]})
                    result = {"status": "submitted", "turn_id": r["turnId"]}
            except RPCError as exc:
                result = {"status": "blocked", "detail": str(exc)}
            except (OSError, ValueError, KeyError, RuntimeError, TimeoutError) as exc:
                result = {"status": "unconfirmed", "detail": str(exc)}
            with contextlib.suppress(OSError):
                write_line(stream, result)



@contextlib.contextmanager
def followup_listener(address):
    """Bind the single owner's private follow-up socket while holding its .lock."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        address.unlink(missing_ok=True)
        listener.bind(str(address))
        try:
            os.chmod(address, 0o600)
            listener.listen(4)
            yield listener
        finally:
            address.unlink(missing_ok=True)


def next_owner_event(server, listener, thread, turn, timeout):
    """Service a follow-up, then return an available provider event or a polling tick."""
    if listener is None:
        return server.next_message(timeout=timeout)
    buffered = bool(server.pending or b"\n" in server.buffer)
    ready, _, _ = select.select([server.proc.stdout, listener], [], [], 0 if buffered else timeout)
    if listener in ready:
        handle_followup(server, listener, thread, turn)
        # The RPC may have consumed stdout while buffering turn notifications.
        ready, _, _ = select.select([server.proc.stdout], [], [], 0)
    if server.pending or b"\n" in server.buffer or server.proc.stdout in ready:
        return server.next_message(timeout=timeout)
    return None


def worker():
    req = json.loads(sys.stdin.buffer.readline())
    thread = str(uuid.UUID(req["thread"]))
    address = endpoint(thread)
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    attempted = False
    replied = False
    try:
        with address.with_suffix(".lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                write_line(sys.stdout.buffer, {"status":"blocked","detail":"Another bridge turn is starting."})
                return
            with AppServer() as server:
                try:
                    resumed = server.request("thread/resume", {"threadId": thread})["thread"]
                except RPCError as exc:
                    write_line(sys.stdout.buffer, {"status": "unavailable", "detail": str(exc)})
                    return
                latest = (resumed.get("turns") or [{}])[-1]
                if (resumed["id"] != thread or latest.get("id") != req["expected"]
                        or latest.get("status") not in {"completed", "interrupted", "failed"}
                        or resumed.get("status",{}).get("type") != "idle"):
                    write_line(sys.stdout.buffer, {"status": "blocked", "detail": "Resumed chat or turn state changed."})
                    return
                with followup_listener(address) as listener:
                    attempted = True
                    turn = server.request("turn/start", {"threadId":thread,
                        "input":[{"type":"text","text":req["message"]}]})["turn"]["id"]
                    write_line(sys.stdout.buffer, {"status":"submitted","turn_id":turn})
                    replied = True
                    sys.stdout.close()
                    while True:
                        event = next_owner_event(server, listener, thread, turn, 30)
                        if event is None:
                            continue
                        if "id" in event and "method" in event:
                            server.reject(event["id"], "Unattended bridge has no interactive approval response.")
                        params = event.get("params",{})
                        if (event.get("method")=="turn/completed" and params.get("threadId")==thread
                                and params.get("turn",{}).get("id")==turn):
                            return
    except Exception as exc:
        if not replied:
            with contextlib.suppress(OSError):
                write_line(sys.stdout.buffer, {"status":"unconfirmed" if attempted else "unavailable","detail":str(exc)})


if __name__ == "__main__" and sys.argv[1:] == ["--worker"]:
    worker()
