#!/usr/bin/env python3
"""AI Studio local handoff. Does not send prompts or touch keys or billing."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlsplit

PLAYGROUND = "https://aistudio.google.com/prompts/new_chat"
MODELS = {"gemini-4-hydrogen", "gemini-4-neon", "gemini-4-carbon"}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
CHAT = re.compile(r"/prompts/[A-Za-z0-9_-]{8,150}\Z")
HOLD = "awaiting_verified_free_route"
MAX_PROMPT = 256 * 1024

def state_dir():
    return Path(os.environ.get("MCP_TRUE_STATE", Path.home() / ".local/share/mcp-true")) / "aistudio"

def validate_target(url):
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc != "aistudio.google.com" or not CHAT.fullmatch(p.path):
        raise ValueError("expected a full native AI Studio prompt URL")
    if url == PLAYGROUND or p.query or p.fragment:
        raise ValueError("send requires an exact saved prompt URL without query or fragment")
    return url

def record_path(root, rid):
    if not ID.fullmatch(rid):
        raise ValueError("invalid request ID")
    return root / (rid + ".json")

def stage(root, rid, prompt, model, url=None):
    target = validate_target(url) if url is not None else PLAYGROUND
    if model not in MODELS:
        raise ValueError("unsupported requested Studio model")
    if not prompt.strip() or len(prompt.encode("utf-8")) > MAX_PROMPT:
        raise ValueError("empty or oversized prompt")
    path = record_path(root, rid)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    request = {"request_id": rid, "target": target, "requested_model": model,
               "status": HOLD, "provider_received": False, "prompt": prompt}
    payload = json.dumps(request, ensure_ascii=False, sort_keys=True)
    fd_lock = os.open(root / ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd_lock, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            if path.read_text(encoding="utf-8") != payload:
                raise ValueError("request ID already staged with different inputs")
        else:
            fd, tmp = tempfile.mkstemp(prefix=".aistudio-", dir=root)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as out:
                    out.write(payload)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
    return request

def public(row, show_prompt=False):
    visible = {k: v for k, v in row.items() if k != "prompt"}
    visible["prompt_sha256"] = hashlib.sha256(row["prompt"].encode("utf-8")).hexdigest()
    visible["detail"] = ("Local draft only. No live Studio execution until a no-billing route "
                         "for the selected model is verified. No fallback.")
    if show_prompt:
        visible["local_prompt"] = row["prompt"]
    return visible

def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("new", "send", "status", "read"))
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--url")
    parser.add_argument("--model", default="gemini-4-neon")
    parser.add_argument("--connector", default="none")
    parser.add_argument("--run", choices=("draft","manual","subscription"), default="draft")
    parser.add_argument("--tools", choices=("none","development"), default="none")
    parser.add_argument("--source")
    parser.add_argument("--wait", type=int, default=20)
    a = parser.parse_args(argv)
    if a.run in {"manual","subscription"} or (a.action in {"status","read"}
            and ID.fullmatch(a.request_id)
            and (state_dir() / (a.request_id + ".live.json")).is_file()):
        import aistudio_web
        passthrough=[a.action,"--request-id",a.request_id,"--model",a.model,
                     "--connector",a.connector,"--tools",a.tools,"--wait",str(a.wait)]
        if a.run == "manual":
            passthrough += ["--manual-submit"]
        if a.url:
            passthrough += ["--url",a.url]
        if a.source:
            passthrough += ["--source",a.source]
        return aistudio_web.main(passthrough)
    try:
        root = state_dir()
        if a.action in {"new", "send"}:
            if a.connector != "none":
                raise ValueError("AI Studio does not have a verified local Desktop Commander route")
            if (a.action == "send") != (a.url is not None):
                raise ValueError("send requires --url; new does not take a target URL")
            row = stage(root, a.request_id, sys.stdin.read(MAX_PROMPT + 1), a.model, a.url)
        else:
            row = json.loads(record_path(root, a.request_id).read_text(encoding="utf-8"))
        print(json.dumps(public(row, show_prompt=a.action == "read"), ensure_ascii=False))
        return 4 if a.action in {"new", "send"} else 0
    except (OSError, ValueError) as e:
        # OSError may identify a private file; print only the error class.
        detail = str(e) if isinstance(e, ValueError) else type(e).__name__
        print(json.dumps({"status": "blocked", "provider_received": False,
                          "detail": detail}, ensure_ascii=False))
        return 4

if __name__ == "__main__":
    raise SystemExit(main())
