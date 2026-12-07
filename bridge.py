"""Local stdio MCP: durable identity, checked receipts, paginated event history."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time

from mcp.server.fastmcp import FastMCP

def load_skill_script(name):
    path = Path(__file__).parent / "skills/mcp-true/scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"mcp_true_{name}", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


_cc = load_skill_script("cc_sessions")
codex_models = load_skill_script("codex_models")

app = FastMCP("neon-agent-bridge")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\Z")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")


def connect():
    os.umask(0o077)
    root = Path(os.environ.get("NEON_STATE", "~/.local/state/neon-agent-bridge")).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / "events.sqlite3", timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
      CREATE TABLE IF NOT EXISTS run(id TEXT PRIMARY KEY, digest TEXT, adapter TEXT, state TEXT, thread TEXT, created REAL);
      CREATE TABLE IF NOT EXISTS requested_model(id TEXT PRIMARY KEY, model TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS event(id TEXT, seq INTEGER, data TEXT, PRIMARY KEY(id,seq));
    """)
    return db


def identifier(value, pattern=ID):
    if not pattern.fullmatch(value):
        raise ValueError("invalid identifier")
    return value


def save(db, key, events, state, thread=None):
    with db:
        db.executemany("INSERT INTO event VALUES (?,?,?)",
            [(key,i,json.dumps(e,ensure_ascii=False)) for i,e in enumerate(events,1)])
        db.execute("UPDATE run SET state=?,thread=? WHERE id=?", (state,thread,key))


def show(db, key):
    r=db.execute("SELECT adapter,state,thread,created FROM run WHERE id=?", (key,)).fetchone()
    if not r:
        return dict(request_id=key, state="unknown_request")
    receipt = dict(request_id=key, adapter=r[0], state=r[1], thread_id=r[2], created=r[3])
    model = db.execute("SELECT model FROM requested_model WHERE id=?", (key,)).fetchone()
    if model:
        receipt["requested_model"] = model[0]
    return receipt


@app.tool()
def capabilities():
    """Discover configured local adapters and delivery constraints."""
    return {"adapters":["fixture"] + (["codex"] if os.environ.get("NEON_CODEX_CWD") else []),
            "codex_models":list(codex_models.MODELS), "codex_default_model":codex_models.DEFAULT_MODEL,
            "codex_sandbox":"read-only","dispatch":"blocking, never auto-retries a reserved ID",
            "history":"local captured events for this request only; use cc_* tools for existing Claude Code history",
            "read_adapters":["claude_code"] if importlib.util.find_spec("claude_agent_sdk") else [],
            "claude_code":{"sdk_available":bool(importlib.util.find_spec("claude_agent_sdk")),
                          "tools":["cc_list_sessions","cc_read_session","cc_subscribe","cc_poll",
                                   "cc_unsubscribe","cc_subscriptions"],
                          "send_existing":False,
                          "scope":"local Claude Code transcripts and Desktop Code metadata; no model or UI launch",
                          "subscription":"durable pull/watch cursors; no automatic system notification"}}


@app.tool()
def start(request_id: str, prompt: str, adapter: str = "fixture", thread_id: str | None = None, timeout_s: int = 90, model: str | None = None):
    """Run one authorized turn. Defaults to gpt-6.2-astra for Codex; select gpt-6.2-sol for heavy implementation. Identical retries read the existing receipt."""
    key=identifier(request_id)
    if not prompt.strip() or len(prompt)>60000 or not 1<=timeout_s<=600:
        raise ValueError("nonempty prompt (max 60k characters), timeout 1–600s")
    if adapter not in ("fixture","codex"):
        raise ValueError("unsupported adapter")
    if model is not None and adapter != "codex":
        raise ValueError("model applies only to Codex")
    selected_model = codex_models.choose_model(model) if adapter == "codex" else None
    if thread_id is not None:
        identifier(thread_id,UUID)
        if adapter!="codex":
            raise ValueError("only Codex can resume")
    configured=os.getenv("NEON_CODEX_CWD")
    if adapter=="codex" and not configured:
        raise ValueError("Codex disabled; operator must configure its read-only working directory")
    cwd=Path(configured).expanduser().resolve(strict=True) if adapter=="codex" else None
    if cwd is not None and not cwd.is_dir():
        raise ValueError("Codex workspace is not a directory")
    identity = [adapter, prompt, thread_id, timeout_s, str(cwd)]
    if selected_model is not None and selected_model != codex_models.DEFAULT_MODEL:
        identity.append(selected_model)
    digest=hashlib.sha256(json.dumps(identity,
                       ensure_ascii=False).encode()).hexdigest()
    db=connect()
    try:
        with db:
            cur=db.execute("INSERT OR IGNORE INTO run VALUES (?,?,?,?,?,?)",(key,digest,adapter,"reserved",None,time.time()))
            new=cur.rowcount==1
            if new and selected_model:
                db.execute("INSERT INTO requested_model VALUES (?,?)", (key, selected_model))
            if not new and db.execute("SELECT digest FROM run WHERE id=?",(key,)).fetchone()[0]!=digest:
                raise ValueError("request_id already reserved for different input")
        if not new:
            return show(db,key)
        if adapter=="fixture":
            save(db,key,[{"type":"fixture.completed","text":prompt}],"completed")
            return show(db,key)
        cmd=[os.getenv("NEON_CODEX_BIN","codex"),"-c","approval_policy=\"never\"","-c","sandbox_mode=\"read-only\"","exec"]
        cmd+=["resume","--json","--model",selected_model,thread_id,"-"] if thread_id else ["--json","--model",selected_model,"-"]
        try:
            p=subprocess.run(cmd,input=prompt,text=True,errors="replace",stdout=subprocess.PIPE,
                 stderr=subprocess.DEVNULL,cwd=cwd,timeout=timeout_s)
        except FileNotFoundError:
            save(db,key,[{"type":"launch.not_found"}],"blocked")
            return show(db,key)
        except subprocess.TimeoutExpired as exc:
            raw=exc.stdout or b""
            raw=raw.decode(errors="replace") if isinstance(raw,bytes) else raw
            p=None
        else:
            raw=p.stdout
        events=[]
        for line in raw.splitlines():
            try:
                x=json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(x,dict):
                events.append(x)
        native=next((x.get("thread_id") for x in events if x.get("type")=="thread.started"),None)
        if not isinstance(native,str) or not UUID.fullmatch(native):
            native=None
        matched=native is not None and (not thread_id or native==thread_id)
        completed=(p is not None and p.returncode==0 and matched and
                   any(x.get("type")=="turn.completed" for x in events))
        if not completed:
            events.append({"type":"bridge.unconfirmed","reason":"missing matching native completion or timed out"})
        save(db,key,events,"completed" if completed else "unconfirmed",native)
        return show(db,key)
    finally:
        db.close()


@app.tool()
def status(request_id: str):
    """Inspect the known receipt without initiating any work."""
    db=connect()
    try:
        return show(db,identifier(request_id))
    finally:
        db.close()


@app.tool()
def read(request_id: str, after: int = 0, limit: int = 50):
    """Read captured events; continue after next_after until has_more is false."""
    key=identifier(request_id)
    if after<0 or not 1<=limit<=100:
        raise ValueError("invalid page bounds")
    db=connect()
    try:
        rows=db.execute("SELECT seq,data FROM event WHERE id=? AND seq>? ORDER BY seq LIMIT ?",(key,after,limit+1)).fetchall()
        return {**show(db,key),"events":[{"seq":i,"data":json.loads(v)} for i,v in rows[:limit]],
                "next_after":rows[min(len(rows),limit)-1][0] if rows else after,"has_more":len(rows)>limit}
    finally:
        db.close()


def _cc_call(method, *args, **kwargs):
    try:
        return getattr(_cc.CCSessions(), method)(*args, **kwargs)
    except (_cc.CCError, OSError) as exc:
        return {"error": getattr(exc, "code", "local_read_failed"), "detail": str(exc)}


@app.tool()
def cc_list_sessions(query: str = "", offset: int = 0, limit: int = 50, include_archived: bool = True):
    """List local Claude Code conversations and Desktop titles without starting an agent."""
    return _cc_call("list_sessions", query, offset, limit, include_archived)


@app.tool()
def cc_read_session(session_id: str, offset: int = 0, limit: int = 50, native_session_id: str | None = None):
    """Read one exact CC conversation chain; previous Desktop segments stay separately addressable."""
    return _cc_call("read_session", session_id, offset, limit, native_session_id)


@app.tool()
def cc_subscribe(session_id: str, from_now: bool = True, subscription_id: str | None = None):
    """Persist an exact CC reply subscription. Use cc_poll or CLI watch to observe new records."""
    return _cc_call("subscribe", session_id, from_now, subscription_id)


@app.tool()
def cc_poll(subscription_id: str, after: int = 0, limit: int = 50, timeout_s: float = 0):
    """Read durable reply events after a cursor; retries reuse the cursor and never send messages."""
    return _cc_call("poll", subscription_id, after, limit, timeout_s)


@app.tool()
def cc_unsubscribe(subscription_id: str):
    """Stop observing a CC session, retaining its recorded reply receipts."""
    return _cc_call("unsubscribe", subscription_id)


@app.tool()
def cc_subscriptions():
    """List saved CC subscriptions and their current source state."""
    return _cc_call("subscriptions")


if __name__=="__main__":
    app.run()
