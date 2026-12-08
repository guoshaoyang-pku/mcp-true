#!/usr/bin/env python3
"""Queue work for a Verdent Task on this Mac, without going through a remote gateway.

The Verdent side is the local mcp-true-verdent MCP worker (worker.py): a Verdent Task in the target
project calls verdent_claim(cwd) in a loop and returns results with verdent_finish. This helper
only writes to and reads from that worker's queue.

  submit --cwd DIR --request-id ID [--timeout S] < prompt    queue and return at once
  result --request-id ID [--wait S]                          read (or wait for) the receipt
  doctor                                                     which projects have a Task claiming
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

WORKER = Path(os.path.expanduser(os.environ.get("VERDENT_WORKER", "~/neon-array/verdent/worker.py")))
PYTHON = os.environ.get("VERDENT_WORKER_PYTHON") or sys.executable


def worker(*args, stdin=None, wait=True):
    cmd = [PYTHON, str(WORKER), *args]
    if not wait:  # `worker.py run` blocks until the job ends: let it wait detached
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True)
        proc.stdin.write(stdin.encode())
        proc.stdin.close()
        return None
    p = subprocess.run(cmd, input=stdin, text=True, capture_output=True)
    return json.loads(p.stdout or "{}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("submit")
    s.add_argument("--cwd", required=True)
    s.add_argument("--request-id", required=True)
    s.add_argument("--timeout", type=int, default=3600)
    r = sub.add_parser("result")
    r.add_argument("--request-id", required=True)
    r.add_argument("--wait", type=int, default=0)
    sub.add_parser("doctor")
    a = ap.parse_args()
    if not WORKER.is_file():
        sys.exit(json.dumps({"status": "blocked", "detail": f"Verdent worker not found at {WORKER}"}))
    if a.cmd == "doctor":
        print(json.dumps(worker("doctor"), ensure_ascii=False))
    elif a.cmd == "submit":
        prompt = sys.stdin.read()
        job = json.dumps({"request_id": a.request_id, "cwd": os.path.abspath(os.path.expanduser(a.cwd)),
                          "prompt": prompt, "timeout": a.timeout, "sandbox": "native"})
        worker("run", stdin=job, wait=False)
        time.sleep(1.0)
        row = worker("result", a.request_id)
        doc = worker("doctor")
        row["claiming_projects"] = doc.get("polling_projects")
        if row.get("state") == "queued" and os.path.abspath(os.path.expanduser(a.cwd)) not in (doc.get("polling_projects") or []):
            row["note"] = "queued, but no Verdent Task is claiming this project right now"
        print(json.dumps(row, ensure_ascii=False))
    else:
        end = time.time() + a.wait
        while True:
            row = worker("result", a.request_id)
            if row.get("state") not in ("queued", "running") or time.time() >= end:
                break
            time.sleep(3)
        print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
