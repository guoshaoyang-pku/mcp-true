#!/usr/bin/env python3
"""Read local Claude Code sessions and keep durable, read-only reply subscriptions.

History uses the official Agent SDK. Subscriptions tail selected native logs;
they never start an agent, send a prompt, change hooks, or open a window.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
import uuid

UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
MAX_LINE = 16 * 1024 * 1024
SCAN_BYTES = 8 * 1024 * 1024


class CCError(ValueError):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code


def field(value, name, default=None):
    return value.get(name, default) if isinstance(value, dict) else getattr(value, name, default)


def checked_uuid(value):
    if not isinstance(value, str) or not UUID.fullmatch(value):
        raise CCError("invalid_session_id", "Use an exact native UUID or a listed Desktop local_UUID.")
    return value


def bounds(offset, limit):
    if offset < 0 or not 1 <= limit <= 100:
        raise CCError("invalid_bounds", "Offset must be nonnegative and limit must be 1–100.")


def timestamp(value):
    try:
        if isinstance(value, (int, float)):
            return value / 1000 if value > 100_000_000_000 else float(value)
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError, OverflowError):
        return None


def display_message(value):
    """Expose conversation content, not raw API snapshots or hidden blocks."""
    message = field(value, "message", {})
    if not isinstance(message, dict):
        message = {}
    role = field(value, "type", message.get("role"))
    content = message.get("content", [])
    content = [{"type": "text", "text": content}] if isinstance(content, str) else content
    safe, omitted = [], set()
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        kind = block.get("type", "unknown")
        if kind == "text" and isinstance(block.get("text"), str):
            safe.append({"type": "text", "text": block["text"]})
        elif kind == "tool_use":
            safe.append({"type": kind, "id": block.get("id"), "name": block.get("name"),
                         "input_omitted": True})
        elif kind == "tool_result":
            result = block.get("content", "")
            if isinstance(result, list):
                result = "\n".join(b.get("text", "") for b in result
                                   if isinstance(b, dict) and b.get("type") == "text")
            safe.append({"type": kind, "tool_use_id": block.get("tool_use_id"),
                         "text": result if isinstance(result, str) else "",
                         "is_error": bool(block.get("is_error", False))})
        else:
            omitted.add(kind)
    return {"uuid": field(value, "uuid"), "role": role,
            "text": "\n".join(b["text"] for b in safe if b.get("type") == "text"),
            "content": safe, "omitted_block_types": sorted(omitted),
            "timestamp": field(value, "timestamp"), "stop_reason": message.get("stop_reason"),
            "model_message_id": message.get("id")}


class CCSessions:
    def __init__(self, config_dir=None, desktop_dir=None, state_dir=None, sdk=None):
        default_config = Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser()
        self.config_dir = Path(config_dir or default_config).expanduser()
        self.projects = self.config_dir / "projects"
        default_desktop = Path.home() / "Library/Application Support/Claude/claude-code-sessions"
        if sys.platform != "darwin":
            default_desktop = Path(os.environ.get("APPDATA", str(Path.home() / ".config"))) / "Claude/claude-code-sessions"
        self.desktop_dir = Path(desktop_dir or os.environ.get("MCP_TRUE_CC_DESKTOP_DIR", default_desktop)).expanduser()
        self.state_dir = Path(state_dir or os.environ.get("MCP_TRUE_CC_STATE", "~/.local/share/mcp-true/cc")).expanduser()
        if sdk is None:
            if self.config_dir.resolve() != default_config.resolve():
                raise CCError("config_mismatch", "Set CLAUDE_CONFIG_DIR before launching this helper.")
            try:
                import claude_agent_sdk as sdk
            except ImportError as exc:
                raise CCError("dependency_missing", "Use the project .venv after running setup.sh.") from exc
        self.sdk = sdk

    def _native_path(self, native_id):
        checked_uuid(native_id)
        root = self.projects.resolve()
        matches = [p for p in self.projects.glob(f"*/{native_id}.jsonl")
                   if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root)]
        if len(matches) > 1:
            raise CCError("ambiguous_transcript", "The same native UUID exists in multiple project directories.")
        return matches[0] if matches else None

    def _desktop_records(self, session_id=None):
        name = f"{session_id}.json" if session_id else "*.json"
        root = self.desktop_dir.resolve()
        records = []
        for path in self.desktop_dir.glob(f"*/*/{name}"):
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                continue
            try:
                if path.stat().st_size > MAX_LINE:
                    continue
                raw = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            stable = raw.get("sessionId") if isinstance(raw, dict) else None
            native = raw.get("cliSessionId") if isinstance(raw, dict) else None
            if not isinstance(stable, str) or not stable.startswith("local_"):
                continue
            if not UUID.fullmatch(stable[6:]) or not isinstance(native, str) or not UUID.fullmatch(native):
                continue
            if session_id and stable != session_id:
                continue
            prior = [v for v in raw.get("priorCliSessionIds", []) if isinstance(v, str) and UUID.fullmatch(v)]
            # Desktop JSON also contains private prompts/configuration: whitelist only.
            records.append({"session_id": stable, "native_session_id": native,
                            "title": raw.get("title") or stable, "title_source": raw.get("titleSource", "desktop"),
                            "source": "desktop_code", "cwd": raw.get("cwd"), "origin_cwd": raw.get("originCwd"),
                            "archived": bool(raw.get("isArchived", False)),
                            "created_at": timestamp(raw.get("createdAt")),
                            "updated_at": timestamp(raw.get("lastActivityAt")),
                            "prior_native_session_ids": list(dict.fromkeys(prior)),
                            "_rewind": hashlib.sha256(json.dumps(raw.get("rewindEdges", []), sort_keys=True).encode()).hexdigest()})
        return records

    def _resolve(self, session_id):
        if isinstance(session_id, str) and session_id.startswith("local_"):
            checked_uuid(session_id[6:])
            found = self._desktop_records(session_id)
            if len(found) != 1:
                raise CCError("ambiguous_session" if found else "session_not_found", "Use a unique listed Desktop session ID.")
            return found[0]
        checked_uuid(session_id)
        return {"session_id": session_id, "native_session_id": session_id,
                "source": "claude_code", "prior_native_session_ids": [], "_rewind": ""}

    @staticmethod
    def _public(record):
        return {k: v for k, v in record.items() if not k.startswith("_")}

    def list_sessions(self, query="", offset=0, limit=50, include_archived=True):
        bounds(offset, limit)
        desktop = self._desktop_records()
        mapped = {n for r in desktop for n in [r["native_session_id"], *r["prior_native_session_ids"]]}
        rows = []
        for info in self.sdk.list_sessions():
            native = field(info, "session_id")
            if not isinstance(native, str) or not UUID.fullmatch(native) or native in mapped:
                continue
            rows.append({"session_id": native, "native_session_id": native, "source": "claude_code",
                         "title": field(info, "custom_title") or field(info, "summary") or field(info, "first_prompt") or native,
                         "title_source": "sdk", "cwd": field(info, "cwd"), "archived": False,
                         "created_at": timestamp(field(info, "created_at")),
                         "updated_at": timestamp(field(info, "last_modified")), "prior_native_session_ids": []})
        rows.extend(desktop)
        rows = [r for r in rows if (include_archived or not r["archived"]) and
                (not query or query.casefold() in "\n".join(str(r.get(k) or "") for k in ("title", "cwd", "session_id", "native_session_id")).casefold())]
        rows.sort(key=lambda r: (-(r.get("updated_at") or 0), r["session_id"]))
        page = []
        for r in rows[offset:offset + limit]:
            r = self._public(r)
            try:
                r["content_available"] = self._native_path(r["native_session_id"]) is not None
            except CCError:
                r["content_available"] = False
                r["content_error"] = "ambiguous_transcript"
            page.append(r)
        return {"sessions": page, "total": len(rows), "next_offset": offset + len(page),
                "has_more": offset + len(page) < len(rows),
                "scope": "local Claude Code history plus local Desktop Code metadata; excludes ordinary Claude Chat"}

    def read_session(self, session_id, offset=0, limit=50, native_session_id=None):
        bounds(offset, limit)
        record = self._resolve(session_id)
        natives = list(dict.fromkeys([*record["prior_native_session_ids"], record["native_session_id"]]))
        native = native_session_id or record["native_session_id"]
        if native not in natives:
            raise CCError("session_mismatch", "The requested native segment does not belong to this Desktop session.")
        if self._native_path(native) is None:
            raise CCError("transcript_unavailable", "No local transcript exists for this exact session; check its execution host.")
        messages = self.sdk.get_session_messages(native, offset=offset, limit=limit + 1)
        segments = [{"native_session_id": n, "current": n == record["native_session_id"],
                     "available": self._native_path(n) is not None} for n in natives]
        page = [display_message(m) for m in messages[:limit]]
        return {"session_id": session_id, "native_session_id": native, "messages": page,
                "segments": segments, "next_offset": offset + len(page), "has_more": len(messages) > limit,
                "scope": "stored active conversation chain in this native segment; previous/rewound segments stay separate",
                "content_scope": "text and tool results; hidden blocks, tool inputs and binary payloads omitted"}

    @contextmanager
    def _db(self):
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.state_dir.chmod(0o700)
        path = self.state_dir / "subscriptions.sqlite3"
        db = sqlite3.connect(path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            path.chmod(0o600)
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
              CREATE TABLE IF NOT EXISTS subscription(
                id TEXT PRIMARY KEY, session TEXT, active INTEGER, from_now INTEGER,
                created REAL, native TEXT, offset INTEGER, dev INTEGER, inode INTEGER,
                prefix TEXT, prefix_len INTEGER, anchor TEXT, rewind TEXT, error TEXT,
                replay INTEGER NOT NULL DEFAULT 0);
              CREATE TABLE IF NOT EXISTS event(
                subscription TEXT, seq INTEGER, data TEXT, PRIMARY KEY(subscription,seq));
              CREATE TABLE IF NOT EXISTS seen(
                subscription TEXT, native TEXT, uuid TEXT, digest TEXT,
                PRIMARY KEY(subscription,uuid));
              CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT);
            """)
            if "replay" not in {r[1] for r in db.execute("PRAGMA table_info(subscription)")}:
                db.execute("ALTER TABLE subscription ADD COLUMN replay INTEGER NOT NULL DEFAULT 0")
            roots = json.dumps([str(self.config_dir.resolve()), str(self.desktop_dir.resolve())])
            db.execute("INSERT OR IGNORE INTO metadata VALUES('source_roots',?)", (roots,))
            stored_roots = db.execute("SELECT value FROM metadata WHERE key='source_roots'").fetchone()[0]
            db.commit()
            if stored_roots != roots:
                raise CCError("state_source_mismatch", "This state directory belongs to different Claude roots; use a separate state directory.")
            yield db
        finally:
            db.close()

    @staticmethod
    def _fingerprint(path, offset, prefix_len=None):
        prefix_len = min(4096, offset) if prefix_len is None else prefix_len
        with path.open("rb") as stream:
            prefix = hashlib.sha256(stream.read(prefix_len)).hexdigest()
            stream.seek(max(0, offset - 128))
            anchor = hashlib.sha256(stream.read(min(offset, 128))).hexdigest()
            st = os.fstat(stream.fileno())
        return st, prefix, prefix_len, anchor

    @staticmethod
    def _complete_offset(path):
        """A partial final line belongs to the next observation, not the baseline."""
        size = path.stat().st_size
        if not size:
            return 0
        with path.open("rb") as stream:
            position = size
            while position:
                start = max(0, position - 65536)
                stream.seek(start)
                block = stream.read(position - start)
                end = block.rfind(b"\n")
                if end >= 0:
                    return start + end + 1
                position = start
        return 0

    def subscribe(self, session_id, from_now=True, subscription_id=None):
        key = subscription_id or str(uuid.uuid4())
        checked_uuid(key)
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT * FROM subscription WHERE id=?", (key,)).fetchone()
            if old:
                if old["session"] != session_id or bool(old["from_now"]) != bool(from_now):
                    raise CCError("subscription_conflict", "This subscription ID belongs to different parameters.")
                return {"subscription_id": key, "session_id": session_id, "active": bool(old["active"]),
                        "from_now": bool(from_now), "next_after": 0}
            record = self._resolve(session_id)
            native = record["native_session_id"]
            path = self._native_path(native)
            if path is None:
                raise CCError("transcript_unavailable", "A local transcript is required before subscribing.")
            offset = self._complete_offset(path) if from_now else 0
            st, prefix, prefix_len, anchor = self._fingerprint(path, offset)
            db.execute("""INSERT INTO subscription
                       (id,session,active,from_now,created,native,offset,dev,inode,prefix,prefix_len,anchor,rewind,error)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (key, session_id, 1, int(from_now), time.time(), native, offset, st.st_dev, st.st_ino,
                        prefix, prefix_len, anchor, record["_rewind"], None))
        return {"subscription_id": key, "session_id": session_id, "active": True,
                "from_now": bool(from_now), "next_after": 0}

    @staticmethod
    def _event(db, key, value):
        seq = db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM event WHERE subscription=?", (key,)).fetchone()[0]
        value = {"seq": seq, "event_id": f"{key}:{seq}", "observed_at": time.time(), **value}
        db.execute("INSERT INTO event VALUES(?,?,?)", (key, seq, json.dumps(value, ensure_ascii=False)))

    def _observe(self, key):
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            sub = db.execute("SELECT * FROM subscription WHERE id=?", (key,)).fetchone()
            if not sub:
                raise CCError("subscription_not_found", "Unknown subscription ID.")
            if not sub["active"]:
                return False
            try:
                record = self._resolve(sub["session"])
                native = record["native_session_id"]
                path = self._native_path(native)
                if path is None:
                    raise CCError("transcript_unavailable", "The current native transcript is absent.")
                st = path.stat()
            except (CCError, OSError) as exc:
                reason = getattr(exc, "code", "source_unavailable")
                if reason != sub["error"]:
                    self._event(db, key, {"type": "source_unavailable", "reason": reason})
                    db.execute("UPDATE subscription SET error=? WHERE id=?", (reason, key))
                return False
            if sub["error"]:
                self._event(db, key, {"type": "source_available", "native_session_id": native})
            offset, reset, replay = sub["offset"], None, bool(sub["replay"])
            if native != sub["native"]:
                self._event(db, key, {"type": "session_changed", "native_session_id": native,
                                     "previous_native_session_id": sub["native"]})
                offset, reset = 0, "native_session_changed"
            elif st.st_dev != sub["dev"] or st.st_ino != sub["inode"] or st.st_size < offset:
                offset, reset = 0, "transcript_replaced_or_truncated"
            else:
                _, prefix, _, anchor = self._fingerprint(path, offset, sub["prefix_len"])
                if prefix != sub["prefix"] or anchor != sub["anchor"]:
                    offset, reset = 0, "transcript_rewritten"
            if record["_rewind"] != sub["rewind"] and not reset:
                reset = "desktop_history_changed"
            if reset:
                replay = bool(sub["from_now"])
                self._event(db, key, {"type": "source_reset", "reason": reset, "native_session_id": native})
            scanned, lines = 0, 0
            with path.open("rb") as stream:
                opened = os.fstat(stream.fileno())
                if (opened.st_dev, opened.st_ino) != (st.st_dev, st.st_ino):
                    offset, reset = 0, "transcript_changed_before_read"
                    replay = bool(sub["from_now"])
                    self._event(db, key, {"type": "source_reset", "reason": reset, "native_session_id": native})
                stream.seek(offset)
                while scanned < SCAN_BYTES and lines < 2048:
                    start = stream.tell()
                    raw = stream.readline(MAX_LINE + 1)
                    if not raw:
                        break
                    if not raw.endswith(b"\n"):
                        if len(raw) <= MAX_LINE:
                            break  # retry this exact partial line next time
                        # Skip a single oversized record without keeping it in memory.
                        while raw and not raw.endswith(b"\n"):
                            raw = stream.readline(MAX_LINE + 1)
                        if not raw:
                            break
                        offset = stream.tell()
                        self._event(db, key, {"type": "invalid_record", "reason": "record_too_large",
                                             "native_session_id": native, "byte_offset": start})
                        break
                    scanned += len(raw)
                    lines += 1
                    offset = stream.tell()
                    try:
                        value = json.loads(raw)
                    except (ValueError, UnicodeError):
                        self._event(db, key, {"type": "invalid_record", "reason": "invalid_json",
                                             "native_session_id": native, "byte_offset": start})
                        continue
                    if not isinstance(value, dict):
                        continue
                    if value.get("sessionId") not in (None, native):
                        self._event(db, key, {"type": "invalid_record", "reason": "native_session_mismatch",
                                             "native_session_id": native, "byte_offset": start})
                        continue
                    # A new/rewound file can contain copied history predating subscription.
                    when = timestamp(value.get("timestamp"))
                    if replay and when is not None and when < sub["created"]:
                        continue
                    if value.get("type") != "assistant":
                        if value.get("type") == "system" and value.get("subtype") == "stop_hook_summary":
                            self._event(db, key, {"type": "stop_hook_observed", "native_session_id": native,
                                                 "task_completed": False})
                        continue
                    if value.get("isMeta") or value.get("isSidechain") or value.get("teamName"):
                        continue
                    message = display_message(value)
                    if not message["uuid"] or not message["text"]:
                        continue
                    semantic = {k: v for k, v in message.items() if k != "timestamp"}
                    digest = hashlib.sha256(json.dumps(semantic, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                    # Desktop rollover may copy the same UUID into a new native log.
                    old = db.execute("SELECT digest FROM seen WHERE subscription=? AND uuid=?",
                                     (key, message["uuid"])).fetchone()
                    if old and old[0] == digest:
                        continue
                    self._event(db, key, {"type": "reply_updated" if old else "reply", "native_session_id": native,
                                         "message": message, "model_end_turn": message["stop_reason"] == "end_turn",
                                         "task_completed": False})
                    db.execute("INSERT OR REPLACE INTO seen VALUES(?,?,?,?)", (key, native, message["uuid"], digest))
            st, prefix, prefix_len, anchor = self._fingerprint(path, offset)
            if ((st.st_dev, st.st_ino) != (opened.st_dev, opened.st_ino) or st.st_size < offset
                    or st.st_mtime_ns != opened.st_mtime_ns or st.st_ctime_ns != opened.st_ctime_ns):
                # Do not pair a changed file's fingerprint with this scan's cursor.
                # Appends also retry safely; journaled UUIDs prevent duplicate replies.
                return True
            db.execute("""UPDATE subscription SET native=?,offset=?,dev=?,inode=?,prefix=?,prefix_len=?,
                          anchor=?,rewind=?,error=NULL,replay=? WHERE id=?""",
                       (native, offset, st.st_dev, st.st_ino, prefix, prefix_len, anchor, record["_rewind"],
                        int(replay and offset < st.st_size), key))
            return offset < st.st_size

    def poll(self, subscription_id, after=0, limit=50, timeout_s=0):
        checked_uuid(subscription_id)
        bounds(after, limit)
        if not 0 <= timeout_s <= 45:
            raise CCError("invalid_timeout", "Timeout must be 0–45 seconds.")
        deadline = time.monotonic() + timeout_s
        while True:
            pending = self._observe(subscription_id)
            with self._db() as db:
                sub = db.execute("SELECT * FROM subscription WHERE id=?", (subscription_id,)).fetchone()
                last = db.execute("SELECT COALESCE(MAX(seq),0) FROM event WHERE subscription=?", (subscription_id,)).fetchone()[0]
                if after > last:
                    raise CCError("invalid_cursor", "Cursor is beyond the last recorded event.")
                rows = db.execute("SELECT data FROM event WHERE subscription=? AND seq>? ORDER BY seq LIMIT ?",
                                  (subscription_id, after, limit + 1)).fetchall()
                events = [json.loads(row[0]) for row in rows[:limit]]
                result = {"subscription_id": subscription_id, "session_id": sub["session"],
                          "active": bool(sub["active"]), "events": events,
                          "next_after": events[-1]["seq"] if events else after,
                          "has_more": len(rows) > limit, "source_has_more": pending,
                          "source_error": sub["error"]}
            if events or not sub["active"] or time.monotonic() >= deadline:
                return result
            time.sleep(min(0.25, max(0, deadline - time.monotonic())))

    def unsubscribe(self, subscription_id):
        checked_uuid(subscription_id)
        with self._db() as db, db:
            if not db.execute("UPDATE subscription SET active=0 WHERE id=?", (subscription_id,)).rowcount:
                raise CCError("subscription_not_found", "Unknown subscription ID.")
        return {"subscription_id": subscription_id, "active": False, "history_retained": True}

    def subscriptions(self):
        with self._db() as db:
            rows = db.execute("SELECT id,session,active,from_now,created,native,error FROM subscription ORDER BY created DESC").fetchall()
            return {"subscriptions": [{"subscription_id": r["id"], "session_id": r["session"],
                    "active": bool(r["active"]), "from_now": bool(r["from_now"]), "created_at": r["created"],
                    "native_session_id": r["native"], "source_error": r["error"]} for r in rows]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list")
    listing.add_argument("--query", default="")
    listing.add_argument("--offset", type=int, default=0)
    listing.add_argument("--limit", type=int, default=50)
    listing.add_argument("--exclude-archived", action="store_true")
    reading = commands.add_parser("read")
    reading.add_argument("session_id")
    reading.add_argument("--native-session-id")
    reading.add_argument("--offset", type=int, default=0)
    reading.add_argument("--limit", type=int, default=50)
    subscribe = commands.add_parser("subscribe")
    subscribe.add_argument("session_id")
    subscribe.add_argument("--include-existing", action="store_true")
    subscribe.add_argument("--subscription-id")
    for name in ("poll", "watch"):
        command = commands.add_parser(name)
        command.add_argument("subscription_id")
        command.add_argument("--after", type=int, default=0)
        command.add_argument("--limit", type=int, default=50)
        if name == "poll":
            command.add_argument("--timeout", type=float, default=0)
        else:
            command.add_argument("--duration", type=float, default=45)
    commands.add_parser("unsubscribe").add_argument("subscription_id")
    commands.add_parser("subscriptions")
    args = parser.parse_args()
    try:
        reader = CCSessions(state_dir=args.state_dir)
        if args.command == "list":
            result = reader.list_sessions(args.query, args.offset, args.limit, not args.exclude_archived)
        elif args.command == "read":
            result = reader.read_session(args.session_id, args.offset, args.limit, args.native_session_id)
        elif args.command == "subscribe":
            result = reader.subscribe(args.session_id, not args.include_existing, args.subscription_id)
        elif args.command == "poll":
            result = reader.poll(args.subscription_id, args.after, args.limit, args.timeout)
        elif args.command == "unsubscribe":
            result = reader.unsubscribe(args.subscription_id)
        elif args.command == "subscriptions":
            result = reader.subscriptions()
        else:
            if not 0 < args.duration <= 3600:
                raise CCError("invalid_duration", "Watch duration must be 0–3600 seconds.")
            end, after = time.monotonic() + args.duration, args.after
            while time.monotonic() < end:
                result = reader.poll(args.subscription_id, after, args.limit, max(0, min(30, end - time.monotonic())))
                print(json.dumps(result, ensure_ascii=False), flush=True)
                after = result["next_after"]
                if not result["active"]:
                    break
            return 0
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (CCError, OSError) as exc:
        print(json.dumps({"error": getattr(exc, "code", "local_read_failed"), "detail": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
