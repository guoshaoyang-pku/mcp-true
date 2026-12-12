#!/usr/bin/env python3
"""Send/steer a verified local Codex Desktop chat via macOS Accessibility."""

import argparse
import ctypes as C
import json
import os
import re
import sqlite3
from pathlib import Path
import subprocess
import sys
import time
import uuid

F = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
A = C.CDLL(
    "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
)
P = C.c_void_p
L = C.c_long
AXStatus = C.c_int32
B = C.c_bool
OUT = C.POINTER(P)
UTF8 = 0x08000100


def api(library, name, result, *args):
    f = getattr(library, name)
    f.argtypes = args
    f.restype = result
    return f


cf_str = api(F, "CFStringCreateWithBytes", P, P, C.c_char_p, L, C.c_uint32, B)
str_len = api(F, "CFStringGetLength", L, P)
get_str = api(F, "CFStringGetCString", B, P, P, L, C.c_uint32)
type_id = api(F, "CFGetTypeID", L, P)
str_id = api(F, "CFStringGetTypeID", L)()
url_id = api(F, "CFURLGetTypeID", L)()
bool_id = api(F, "CFBooleanGetTypeID", L)()
arr_id = api(F, "CFArrayGetTypeID", L)()
get_url = api(F, "CFURLGetString", P, P)
get_bool = api(F, "CFBooleanGetValue", B, P)
arr_len = api(F, "CFArrayGetCount", L, P)
arr_at = api(F, "CFArrayGetValueAtIndex", P, P, L)
release = api(F, "CFRelease", None, P)
app_for_pid = api(A, "AXUIElementCreateApplication", P, AXStatus)
ax_copy = api(A, "AXUIElementCopyAttributeValue", AXStatus, P, P, OUT)
ax_press = api(A, "AXUIElementPerformAction", AXStatus, P, P)
ax_set = api(A, "AXUIElementSetAttributeValue", AXStatus, P, P, P)
ax_writable = api(A, "AXUIElementIsAttributeSettable", AXStatus, P, P, C.POINTER(B))
trusted = api(A, "AXIsProcessTrusted", B)


def string(s):
    data = s.encode()
    return cf_str(None, data, len(data), UTF8, False)


class Tree:
    """Own copied elements and attributes for the duration of one AX snapshot."""

    def __init__(self):
        self.refs = []
        self.keys = {}

    def close(self):
        for p in reversed(self.refs):
            release(p)

    def key(self, s):
        if s not in self.keys:
            p = string(s)
            self.keys[s] = p
            self.refs.append(p)
        return self.keys[s]

    def attr(self, e, k):
        p = P()
        if ax_copy(e, self.key(k), C.byref(p)) or not p.value:
            return None
        self.refs.append(p.value)
        t = type_id(p)
        if t == arr_id:
            return [arr_at(p, i) for i in range(arr_len(p))]
        if t == bool_id:
            return bool(get_bool(p))
        if t == url_id:
            p = get_url(p)
            t = str_id
        if t == str_id:
            buf = C.create_string_buffer(str_len(p) * 4 + 1)
            return buf.value.decode() if get_str(p, buf, len(buf), UTF8) else None
        return p.value

    def walk(self, element):
        todo = [(element, ())]
        while todo:
            e, path = todo.pop()
            yield e, path
            for c in reversed(self.attr(e, "AXChildren") or []):
                todo.append((c, (*path, e)))


CODEX_BUNDLE_ID = "com.openai.codex"  # Stable for both Codex.app and ChatGPT.app.


def running_pids():
    command = (
        'ObjC.import("AppKit"); var a=$.NSRunningApplication.'
        f'runningApplicationsWithBundleIdentifier("{CODEX_BUNDLE_ID}"); '
        'var p=[]; for (var i=0;i<Number(a.count);i++) '
        'p.push(Number(a.objectAtIndex(i).processIdentifier)); JSON.stringify(p)'
    )
    try:
        output = subprocess.check_output(
            ["/usr/bin/osascript", "-l", "JavaScript", "-e", command],
            text=True, stderr=subprocess.PIPE, timeout=3,
        )
        pids = json.loads(output)
        if not isinstance(pids, list) or any(type(p) is not int or p <= 0 for p in pids):
            raise ValueError("invalid process list")
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Blocked("Could not check for Codex Desktop.", "desktop_probe_failed") from None
    return pids


def running_app():
    pids = running_pids()
    if not pids:
        raise Blocked("Open Codex Desktop (ChatGPT on newer Macs).", "desktop_not_running")
    if len(pids) != 1:
        raise Blocked("More than one Codex Desktop process is running.", "desktop_process_ambiguous")
    if not trusted():
        raise Blocked(
            "Grant Accessibility to the app running a2a, then retry from that app.",
            "accessibility_denied",
        )
    app = app_for_pid(pids[0])
    if not app:
        raise Blocked("Could not connect to Codex Desktop.", "desktop_probe_failed")
    return app


HOME = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
CHAT = {"对话", "Conversation"}
EDITOR = {"和 Codex 一起工作", "Work with Codex"}
BUTTONS = {
    "send": {"发送", "Send", "Send message"},
    "steer": {"引导", "立即引导", "Steer", "Steer now", "Steer conversation"},
}


class Blocked(Exception):
    def __init__(self, detail, code=None):
        super().__init__(detail)
        self.code = code


def blocked_receipt(error):
    row = {"status": "blocked", "detail": str(error)}
    if isinstance(error, Blocked) and error.code:
        row["code"] = error.code
    return row


def db(name):
    return sqlite3.connect((HOME / name).resolve().as_uri() + "?mode=ro", uri=True)


def identity(thread):
    """The native window title must resolve uniquely, plus a body fragment must match."""
    with db("state_5.sqlite") as c:
        row = c.execute(
            "select coalesce(nullif(name,''),title) from threads where id=?", (thread,)
        ).fetchone()
        if not row or not row[0]:
            raise Blocked("no saved title for the target")
        title = row[0]
        count = c.execute(
            "select count(*) from threads where coalesce(nullif(name,''),title)=?",
            (title,),
        ).fetchone()[0]
        if count != 1:
            raise Blocked("title is shared by multiple local chats")
    texts = []
    with db("thread_history_1.sqlite") as c:
        for (raw,) in c.execute(
            "select item_json from thread_items where thread_id=? and item_type in ('agentMessage','userMessage','functionCallOutput') order by rollout_ordinal desc limit 150",
            (thread,),
        ):
            item = json.loads(raw)
            if item["type"] == "agentMessage":
                texts.append(item.get("text", ""))
            elif item["type"] == "userMessage":
                texts.extend(
                    x["text"]
                    for x in item.get("content", [])
                    if x.get("type") == "text"
                )
            elif item.get("name") == "create_thread":
                match = re.search(r"<input>(.*?)</input>", item.get("output", ""), re.S)
                if match:
                    texts.append(match[1])
    if not texts:
        raise Blocked("no visible native conversation text to verify identity")
    return title, texts


def saved_draft(thread):
    """The native draft also records non-text context that AX may not label."""
    storage = HOME / ".codex-global-state.sqlite"
    if not storage.is_file():
        return "", False
    with db(storage.name) as c:
        row = c.execute(
            "select json_extract(value, ?) from settings where scope='atom' and key='composer-prompt-drafts-v2'",
            ('$."local:' + thread + '"',),
        ).fetchone()
    if not row or not row[0]:
        return "", False
    draft = json.loads(row[0])
    prompt = draft.get("prompt") or {}
    has_context = any(value for key, value in draft.items() if key != "prompt") or any(
        value
        for key, value in prompt.items()
        if key not in {"document", "plainTextMode"}
    )
    lines = []
    for node in (prompt.get("document") or {}).get("content", []):
        parts = node.get("content", [])
        has_context |= node.get("type") != "paragraph" or any(
            part.get("type") != "text" for part in parts
        )
        lines.append("".join(part.get("text", "") for part in parts))
    return "\n".join(lines), bool(has_context)


def turn(thread):
    with db("thread_history_1.sqlite") as c:
        return c.execute(
            "select turn_id,status from thread_turns where thread_id=? order by rollout_ordinal desc limit 1",
            (thread,),
        ).fetchone()


def composer(t, app, title, texts):
    windows = t.attr(app, "AXWindows")
    if windows is None:
        raise Blocked("Could not read Codex Desktop windows.", "desktop_windows_unavailable")
    visible = [w for w in windows if t.attr(w, "AXMinimized") is not True]
    if not visible:
        raise Blocked("Open a Codex Desktop window for the target chat.", "desktop_no_open_window")
    windows = [w for w in visible if t.attr(w, "AXTitle") == title]
    if not windows:
        raise Blocked("Show the target chat in Codex Desktop, then retry.", "desktop_target_not_shown")
    if len(windows) != 1:
        raise Blocked("Show the target chat in just one Codex window.", "desktop_target_ambiguous")
    w = windows[0]
    chats = [
        n
        for n, _ in t.walk(w)
        if t.attr(n, "AXRole") == "AXGroup" and t.attr(n, "AXTitle") in CHAT
    ]
    for chat in chats:
        nodes = list(t.walk(chat))
        body = [
            t.attr(n, "AXValue")
            for n, p in nodes
            if t.attr(n, "AXRole") == "AXStaticText"
            and not any(t.attr(a, "AXRole") == "AXTextArea" for a in p[-4:])
        ]
        if not any(
            isinstance(s, str)
            and len(s.strip()) >= 16
            and any(s.strip() in text for text in texts)
            for s in body
        ):
            continue
        editors = [
            (n, p)
            for n, p in nodes
            if t.attr(n, "AXRole") == "AXTextArea" and t.attr(n, "AXTitle") in EDITOR
        ]
        if len(editors) != 1:
            raise Blocked("target composer is absent or ambiguous")
        editor, path = editors[0]
        # A request-for-input card above the editor can have its own Send button.
        # The actual send/steer control is a direct sibling of the chat text area.
        siblings = t.attr(path[-1], "AXChildren") or []
        controls = [
            (n, t.attr(n, "AXTitle"))
            for n in siblings
            if t.attr(n, "AXRole") in {"AXButton", "AXPopUpButton"}
        ]
        if not any(
            label in {"添加文件等内容", "Add files and more", "Add photos and files"}
            for _, label in controls
        ):
            raise Blocked("could not identify the composer toolbar")
        if any(
            re.search(
                r"删除附件|移除|取消附加|remove|detach", label or "", re.IGNORECASE
            )
            for _, label in controls
        ):
            raise Blocked("there is an existing attachment in the target composer")
        return editor, controls
    raise Blocked("target conversation body did not match the local history")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["inspect", "send"])
    parser.add_argument("--thread", required=True, type=lambda s: str(uuid.UUID(s)))
    parser.add_argument("--action", choices=BUTTONS)
    parser.add_argument("--expected-turn", type=lambda s: str(uuid.UUID(s)))
    parser.add_argument(
        "--send-current-draft",
        action="store_true",
        help="submit the existing plain-text draft from this exact chat",
    )
    args = parser.parse_args()
    mutates = args.mode == "send"
    if mutates and (
        not args.action or (args.action == "steer" and not args.expected_turn)
    ):
        parser.error("send requires --action; steer also requires --expected-turn")
    message = sys.stdin.read() if mutates and not args.send_current_draft else ""
    if (
        mutates
        and not args.send_current_draft
        and (not message.strip() or "\0" in message)
    ):
        parser.error("expected nonempty plain text on stdin")
    title, texts = identity(args.thread)
    original = turn(args.thread)
    if mutates and (
        not original
        or (args.action == "steer" and original != (args.expected_turn, "inProgress"))
        or (
            args.action == "send"
            and original[1] not in {"completed", "interrupted", "failed"}
        )
        or (args.expected_turn and original[0] != args.expected_turn)
    ):
        raise Blocked("expected turn does not match current local history")
    app = running_app()
    effect = [False]
    try:
        try:
            return run_ui(app, args, title, texts, original, message, mutates, effect)
        finally:
            release(app)
    except Exception as error:
        if not effect[0]:
            raise
        print(json.dumps({
            "status": "reconcile",
            "detail": str(error),
            "draft_may_be_present": True,
            "thread": args.thread,
        }))
        return 4


def run_ui(app, args, title, texts, original, message, mutates, effect):
    tree = Tree()
    try:
        editor, controls = composer(tree, app, title, texts)
        value = tree.attr(editor, "AXValue")
        if not isinstance(value, str):
            raise Blocked("target editor did not expose a text value")
        stored, has_context = saved_draft(args.thread)
        has_draft = value not in ("", "\n")
        if not mutates:
            print(
                json.dumps(
                    {
                        "status": "inspected",
                        "thread": args.thread,
                        "draft_present": has_draft or bool(stored) or has_context,
                        "actions": [
                            k
                            for k, labels in BUTTONS.items()
                            if any(s in labels for _, s in controls)
                        ],
                        "turn": original,
                    }
                )
            )
            return 0
        if has_context:
            raise Blocked("there is existing non-text context in this chat draft")
        if args.send_current_draft:
            if not has_draft:
                raise Blocked("no existing text draft to submit")
            message = stored if stored and value in (stored, stored + "\n") else value
        if has_draft and value not in (message, message + "\n"):
            raise Blocked("target composer contains a different draft")
        if stored and (stored != message or not has_draft):
            raise Blocked("stored draft and visible editor disagree")
        if turn(args.thread) != original:
            raise Blocked("target turn changed before submission")
        if (
            any(
                label in {"排队", "加入队列", "Queue", "Queue message"}
                for _, label in controls
            )
            and args.action == "steer"
            and not any(label in BUTTONS["steer"] for _, label in controls)
        ):
            raise Blocked("composer offers Queue without an explicit Steer action")
        if not has_draft:
            # Insert using the verified element itself. No pasteboard or global keyboard events.
            writable = B()
            if (
                ax_writable(editor, tree.key("AXSelectedText"), C.byref(writable))
                or not writable.value
            ):
                raise Blocked(
                    "target editor does not support accessible text insertion"
                )
            data = string(message)
            try:
                effect[0] = True
                err = ax_set(editor, tree.key("AXSelectedText"), data)
            finally:
                release(data)
            if err:
                print(
                    json.dumps(
                        {
                            "status": "reconcile",
                            "detail": "AX text insertion returned " + str(err),
                            "draft_may_be_present": True,
                            "thread": args.thread,
                        }
                    )
                )
                return 4
    finally:
        tree.close()
    try:
        # Reacquire controls after the app re-renders the submit button.
        stop = time.monotonic() + 2
        while True:
            tree = Tree()
            try:
                editor, controls = composer(tree, app, title, texts)
                value = tree.attr(editor, "AXValue")
                buttons = [
                    node
                    for node, label in controls
                    if label in BUTTONS[args.action]
                    and tree.attr(node, "AXEnabled") is True
                ]
                if value in (message, message + "\n") and len(buttons) == 1:
                    if turn(args.thread) != original:
                        raise Blocked(
                            "target turn changed before pressing " + args.action
                        )
                    effect[0] = True
                    err = ax_press(buttons[0], tree.key("AXPress"))
                    if err:
                        raise Blocked(
                            "AXPress result " + str(err) + "; reconcile before retry"
                        )
                    print(
                        json.dumps(
                            {
                                "status": "submitted",
                                "thread": args.thread,
                                "action": args.action,
                                "delivery_verified": False,
                            }
                        )
                    )
                    return 0
                if time.monotonic() >= stop:
                    raise Blocked(
                        "typed text or requested enabled action could not be verified"
                    )
            finally:
                tree.close()
            time.sleep(0.1)
    except Exception as e:
        print(
            json.dumps(
                {
                    "status": "reconcile",
                    "detail": str(e),
                    "draft_may_be_present": True,
                    "thread": args.thread,
                }
            )
        )
        return 4


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        Blocked,
        OSError,
        ValueError,
        subprocess.SubprocessError,
        sqlite3.Error,
    ) as e:
        print(json.dumps(blocked_receipt(e)))
        sys.exit(3)
