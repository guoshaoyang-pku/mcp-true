#!/usr/bin/env python3
"""ChatGPT Chat and Dot through the user's own default Chrome and signed-in profile (macOS).

Everything runs in one hidden Chrome window that mcp-true owns ("mcp-true worker"), so
the user's windows, tabs and focus are never touched. Pages are driven with
`execute javascript` over Apple Events (Chrome > View > Developer > Allow JavaScript from
Apple Events must be on).

  new    --kind chat|dot --request-id ID [--message TEXT]     start a conversation (Dot: its shared main thread)
  send   --url URL --request-id ID [--message TEXT]           continue an exact conversation URL
  status --request-id ID [--wait 60]                          delivery + reply for that request
  read   --url URL                                            visible transcript of a worker tab

Receipts live in ~/.local/share/mcp-true/web/receipts.json. A request_id is sent at most once:
a retry with the same ID only re-reads the receipt, never types again.
"""
import argparse
import hashlib
import fcntl
import re
import json
import os
from pathlib import Path
import subprocess
import sys
import time

STATE = Path(os.environ.get("MCP_TRUE_STATE", Path.home() / ".local/share/mcp-true")) / "web"
RECEIPTS = STATE / "receipts.json"
WINDOW = STATE / "window.json"
HOME_URL = {"chat": "https://chatgpt.com/", "dot": "https://chatgpt.com/dots"}


def jxa(script, timeout=60):
    p = subprocess.run(["osascript", "-l", "JavaScript", "-e", script], capture_output=True, text=True,
                       timeout=timeout)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout).strip()[-600:])
    out = p.stdout.strip()
    return json.loads(out) if out[:1] in "{[" else out


def load(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def save(path, data):
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    os.chmod(path, 0o600)


def default_browser_is_chrome():
    out = subprocess.run(["defaults", "read", "com.apple.LaunchServices/com.apple.launchservices.secure",
                          "LSHandlers"], capture_output=True, text=True).stdout
    i = out.find("LSHandlerURLScheme = https")
    return "com.google.chrome" in out[max(0, i - 300):i + 300].lower()


def worker_window():
    """Return the id of mcp-true's minimized worker window in the user's Chrome, creating it once."""
    known = load(WINDOW, {}).get("id")
    script = f"""
const chrome = Application('Google Chrome');
const known = {json.dumps(known)};
let win = known ? chrome.windows().find(w => String(w.id()) === known) : null;
let created = false;
if (!win) {{
  win = chrome.Window().make();
  created = true;
}}
// Hidden, not minimized: Chrome ignores minimize over Apple Events, but an ordered-out window keeps
// rendering its tabs and never appears on any screen or in the user's way.
if (win.visible()) win.visible = false;
JSON.stringify({{id: String(win.id()), created, visible: win.visible()}})
"""
    r = jxa(script)
    save(WINDOW, {"id": r["id"]})
    return r["id"]


def tab_js(win, tab_id, js, timeout=60):
    script = f"""
const chrome = Application('Google Chrome');
const win = chrome.windows().find(w => String(w.id()) === {json.dumps(win)});
if (!win) throw Error('worker window missing');
const tab = win.tabs().find(t => String(t.id()) === {json.dumps(tab_id)});
if (!tab) throw Error('worker tab missing');
const r = tab.execute({{javascript: {json.dumps(js)}}});
JSON.stringify({{url: tab.url(), result: r}})
"""
    r = jxa(script, timeout)
    res = r.get("result")
    try:
        res = json.loads(res) if isinstance(res, str) and res[:1] in "{[" else res
    except ValueError:
        pass
    return r["url"], res


def open_tab(win, url):
    script = f"""
const chrome = Application('Google Chrome');
const win = chrome.windows().find(w => String(w.id()) === {json.dumps(win)});
const tab = chrome.Tab({{url: {json.dumps(url)}}});
win.tabs.push(tab);
const t = win.tabs()[win.tabs().length - 1];
if (win.visible()) win.visible = false;
JSON.stringify({{tab: String(t.id())}})
"""
    return jxa(script)["tab"]


class Shown:
    """Make the worker tab render for the few seconds a send needs, then put everything back.

    Chrome stops rendering hidden pages, and the composer's send button only appears after a
    render. So during typing+sending the worker window is shown with our tab active; if it is
    still covered, Chrome is brought forward briefly and the previously frontmost app restored.
    """
    def __init__(self, win, tab):
        self.win, self.tab, self.front = win, tab, None

    def __enter__(self):
        r = jxa(f"""
const se = Application('System Events');
const front = se.processes.whose({{frontmost: true}})[0].name();
const chrome = Application('Google Chrome');
const win = chrome.windows().find(w => String(w.id()) === {json.dumps(self.win)});
const idx = win.tabs().findIndex(t => String(t.id()) === {json.dumps(self.tab)});
win.visible = true;
win.activeTabIndex = idx + 1;
JSON.stringify({{front}})
""")
        self.front = r["front"]
        time.sleep(0.6)
        _, vis = tab_js(self.win, self.tab, "document.visibilityState")
        if vis != "visible":
            jxa(f"""
const chrome = Application('Google Chrome');
const win = chrome.windows().find(w => String(w.id()) === {json.dumps(self.win)});
win.index = 1; chrome.activate(); 'ok'
""")
            time.sleep(0.8)
        return self

    def __exit__(self, *exc):
        try:
            jxa(f"""
const chrome = Application('Google Chrome');
const win = chrome.windows().find(w => String(w.id()) === {json.dumps(self.win)});
if (win) win.visible = false;
const front = {json.dumps(self.front)};
if (front && front !== 'Google Chrome') Application('System Events').processes.byName(front).frontmost = true;
'ok'
""")
        except RuntimeError:
            pass


def find_prefix_tab(win, prefix):
    script = f"""
const chrome = Application('Google Chrome');
const win = chrome.windows().find(w => String(w.id()) === {json.dumps(win)});
const t = win ? win.tabs().find(t => t.url().startsWith({json.dumps(prefix)})) : null;
JSON.stringify({{tab: t ? String(t.id()) : null}})
"""
    return jxa(script)["tab"]


def find_tab(win, url):
    script = f"""
const chrome = Application('Google Chrome');
const win = chrome.windows().find(w => String(w.id()) === {json.dumps(win)});
const t = win ? win.tabs().find(t => t.url() === {json.dumps(url)}) : null;
JSON.stringify({{tab: t ? String(t.id()) : null}})
"""
    return jxa(script)["tab"]


COMPOSER_JS = r"""(document.querySelector('#prompt-textarea') || document.querySelector('[data-composer-input] [contenteditable="true"]') || document.querySelector('[contenteditable="true"][role="textbox"]') || document.querySelector('[data-composer-input] textarea') || document.querySelector('main textarea'))"""

PAGE_STATE = r"""
(() => {
  const q = s => document.querySelector(s);
  const composer = %s;
  // Dot threads and older Chat pages tag each message row.
  const rows = [...document.querySelectorAll('[data-message-author-role], [data-message-id]')]
    .filter(e => !e.parentElement.closest('[data-message-author-role], [data-message-id]'));
  let msgs = rows.map(m => ({
    role: m.getAttribute('data-message-author-role') || (m.hasAttribute('data-dot-message') ? 'assistant' : 'user'),
    id: m.getAttribute('data-message-id'), text: (m.innerText || '').slice(0, 4000)}));
  // Current Chat pages: a screen-reader role label ("你说：" / "ChatGPT 说：") inside each turn.
  if (!msgs.length) {
    for (const label of document.querySelectorAll('[data-conversation-role]')) {
      let p = label.parentElement;
      for (let i = 0; i < 5 && p && (p.innerText || '').length <= (label.innerText || '').length + 2; i++) p = p.parentElement;
      if (!p) continue;
      const text = (p.innerText || '').replace(/^\s*[^\n：:]{0,20}[：:]\s*/, '').slice(0, 4000);
      const idHost = p.matches('[data-chatgpt-search-message-ids]') ? p : p.querySelector('[data-chatgpt-search-message-ids]');
      const id = idHost ? idHost.getAttribute('data-chatgpt-search-message-ids').split(' ')[0] : null;
      const role = label.getAttribute('data-conversation-role');
      const prev = msgs[msgs.length - 1];
      if (prev && prev.role === role && (prev.text.includes(text.trim()) || text.includes(prev.text.trim()))) {
        if (text.length > prev.text.length) prev.text = text;
        prev.id = prev.id || id;
        continue;
      }
      msgs.push({role, id, text});
    }
  }
  const final = !!document.querySelector('[data-final-response]');
  const busy = [...document.querySelectorAll('button')].some(b => b.offsetParent !== null
    && (/^(停止|Stop)/i.test(b.getAttribute('aria-label') || '') || b.getAttribute('data-testid') === 'stop-button'));
  const login = !composer && !!(q('[data-testid="login-button"]'));
  const draft = composer ? (composer.innerText || composer.value || '').trim() : null;
  const model = (q('[data-testid="model-switcher-dropdown-button"]') || [...document.querySelectorAll('button')].find(b => /模型|model/i.test(b.getAttribute('aria-label') || '')) || {}).innerText || null;
  return JSON.stringify({ready: document.readyState, composer: !!composer, draft, busy, final, login, msgs, model,
                         title: document.title});
})()
""" % COMPOSER_JS


def type_and_send(text):
    return r"""
(() => {
  const c = %s;
  if (!c) return JSON.stringify({ok:false, why:'no composer'});
  const existing = (c.innerText || c.value || '').trim();
  if (existing) return JSON.stringify({ok:false, why:'draft present', draft: existing.slice(0,200)});
  c.focus();
  if (c.tagName === 'TEXTAREA') {
    const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    set.call(c, %s); c.dispatchEvent(new Event('input', {bubbles:true}));
  } else {
    // A synthetic paste reaches the editor even when the window is hidden and has no focus.
    const dt = new DataTransfer(); dt.setData('text/plain', %s);
    c.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
    if (!(c.innerText || '').trim()) document.execCommand('insertText', false, dt.getData('text/plain'));
  }
  return JSON.stringify({ok: !!(c.innerText || c.value || '').trim()});
})()
""" % (COMPOSER_JS, json.dumps(text), json.dumps(text))


def clear_if(expected_prefix):
    """Empty the composer only when it holds exactly what we expect (our own text or an approved draft)."""
    return r"""
(() => {
  const c = %s;
  if (!c) return JSON.stringify({ok:false, why:'no composer'});
  const cur = (c.innerText || c.value || '').trim();
  if (!cur) return JSON.stringify({ok:true, cleared:false});
  if (!cur.startsWith(%s)) return JSON.stringify({ok:false, why:'composer holds other text', draft: cur.slice(0,200)});
  c.focus();
  if (c.tagName === 'TEXTAREA') {
    const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    set.call(c, ''); c.dispatchEvent(new Event('input', {bubbles:true}));
  } else {
    const k = (key, o) => c.dispatchEvent(new KeyboardEvent('keydown', Object.assign({key, bubbles: true, cancelable: true}, o || {})));
    k('a', {code: 'KeyA', metaKey: true}); k('Backspace', {code: 'Backspace'});
    if ((c.innerText || '').trim()) { document.execCommand('selectAll', false, null); document.execCommand('delete', false, null); }
  }
  const left = (c.innerText || c.value || '').trim();
  return JSON.stringify({ok: !left, cleared: true, left: left.slice(0,80)});
})()
""" % (COMPOSER_JS, json.dumps(expected_prefix))


MARKER_RE = re.compile(r"^⟦a2a:([A-Za-z0-9_.-]+)⟧")


CLICK_SEND_TEMPLATE = r"""
(() => {
  const b = document.querySelector('[data-testid="send-button"]') || [...document.querySelectorAll('button')].find(x => /^(发送|Send)/i.test(x.getAttribute('aria-label') || ''));
  if (b && !b.disabled && b.getAttribute('aria-disabled') !== 'true') { b.click(); return JSON.stringify({ok:true, via:'button'}); }
  // Hidden windows do not repaint, so the send button may never render: submit with Enter instead.
  const c = %s;
  if (!c || !(c.innerText || c.value || '').trim()) return JSON.stringify({ok:false, why:'nothing to send'});
  c.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true}));
  return JSON.stringify({ok:true, via:'enter'});
})()
"""
CLICK_SEND = CLICK_SEND_TEMPLATE % COMPOSER_JS



def wait_state(win, tab, pred, seconds):
    deadline = time.time() + seconds
    last = None
    while time.time() < deadline:
        try:
            url, st = tab_js(win, tab, PAGE_STATE)
            last = (url, st)
            if isinstance(st, dict) and pred(url, st):
                return url, st
        except RuntimeError as e:
            last = (None, {"error": str(e)})
        time.sleep(1.5)
    return last


def deliver(kind, url, request_id, message, clear_foreign=None, idle_wait=600):
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = hashlib.sha256((url or kind).encode()).hexdigest()[:16]
    lock = (STATE / f"deliver-{key}.lock").open("a")  # one sender per conversation; others queue here
    fcntl.flock(lock, fcntl.LOCK_EX)
    receipts = load(RECEIPTS, {})
    if request_id in receipts:
        r = receipts[request_id]
        if r.get("message") != message:
            sys.exit(json.dumps({"status": "rejected", "detail": "request_id already used for another message"}))
        if r.get("status") != "blocked":  # blocked = nothing was typed or sent; only that state may retry
            return status(request_id, 0)
    if not default_browser_is_chrome():
        sys.exit(json.dumps({"status": "blocked", "detail": "default browser is not Google Chrome"}))
    marker = f"⟦a2a:{request_id}⟧"
    text = message if marker in message else f"{marker} {message}"
    win = worker_window()
    target = url or HOME_URL[kind]
    tab = find_tab(win, url) if url else (find_prefix_tab(win, "https://chatgpt.com/dots/") if kind == "dot" else None)
    tab = tab or open_tab(win, target)
    row = {"request_id": request_id, "kind": kind, "requested_url": target, "message": message, "marker": marker,
           "window": win, "tab": tab, "status": "attempting", "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    receipts[request_id] = row
    save(RECEIPTS, receipts)

    def fail(status_, detail, st=None):
        row.update(status=status_, detail=detail, page=st)
        receipts[request_id] = row
        save(RECEIPTS, receipts)
        print(json.dumps(row, ensure_ascii=False))
        sys.exit(4)

    def settled(u, s):
        if s.get("login"):
            return True
        if not (s.get("composer") and s.get("ready") == "complete"):
            return False
        return kind != "dot" or (u or "").startswith("https://chatgpt.com/dots/")
    got = wait_state(win, tab, settled, 60)
    time.sleep(2)
    got = wait_state(win, tab, settled, 30)
    u, st = got if got else (None, None)
    if not st or not st.get("composer"):
        fail("blocked", "composer not found (signed out, verification, or page not loaded)", st)
    if st.get("busy"):
        # ChatGPT cannot take a message mid-reply: wait for the running turn (ours or another sender's).
        got = wait_state(win, tab, lambda u, s: s.get("composer") and not s.get("busy"), idle_wait)
        u, st = got if got else (None, None)
        if not st or st.get("busy"):
            fail("blocked", f"conversation still generating after {idle_wait}s; nothing was typed", st)
    before = len(st.get("msgs") or [])
    draft = (st.get("draft") or "").strip()
    if draft:
        m = MARKER_RE.match(draft)
        if m:
            # Residue of an earlier mcp-true attempt that typed but never sent. It is ours: remove it.
            _, r = tab_js(win, tab, clear_if(m.group(0)))
            row["cleared_own_residue"] = m.group(1)
        elif clear_foreign and draft.startswith(clear_foreign):
            backup = STATE / f"draft-backup-{time.strftime('%Y%m%dT%H%M%S')}.txt"
            STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
            backup.write_text(draft)
            os.chmod(backup, 0o600)
            _, r = tab_js(win, tab, clear_if(clear_foreign))
            row["cleared_foreign_draft_backup"] = str(backup)
        else:
            fail("blocked", "the composer holds a draft that mcp-true did not write; nothing was typed. "
                 "If it is leftover from another agent and may be discarded, rerun with "
                 "--clear-foreign-draft '<first characters of the draft>' (it is backed up first).",
                 {"draft": draft[:300]})
        if not (isinstance(r, dict) and r.get("ok")):
            fail("blocked", f"could not clear the draft: {r}", st)
    with Shown(win, tab):
        _, r = tab_js(win, tab, type_and_send(text))
        if not (isinstance(r, dict) and r.get("ok")):
            fail("blocked", f"could not type: {r}", st)
        sent = None
        for _ in range(10):  # the send button enables a moment after input
            time.sleep(0.4)
            _, sent = tab_js(win, tab, CLICK_SEND.replace("if (b && !b.disabled", "if (b && b.offsetParent !== null && !b.disabled"))
            if isinstance(sent, dict) and sent.get("ok") and sent.get("via") == "button":
                break
        else:
            pass
        time.sleep(1.0)  # let the submit render before hiding again
    if not (isinstance(sent, dict) and sent.get("ok")):
        # Never leave our text behind as a draft: that is what blocks every later sender.
        _, c = tab_js(win, tab, clear_if(marker))
        fail("blocked", f"typed but could not send ({sent}); our text was removed again: {c}", st)
    row["status"] = "submitted"
    save(RECEIPTS, receipts)
    got = wait_state(win, tab, lambda u, s: any(marker in m["text"] for m in s["msgs"]), 30)
    u, st = got
    mine = [m for m in (st or {}).get("msgs", []) if marker in m["text"]]
    if not mine:
        if (st or {}).get("draft", "").startswith(marker):
            _, c = tab_js(win, tab, clear_if(marker))
            fail("blocked", f"send click did not submit; our text was removed again: {c}", st)
        fail("unconfirmed", "send clicked but the message is not visible in the transcript yet; "
             "check with status before any retry", st)
    row.update(status="delivered", url=u, user_message_id=mine[-1]["id"], model=st.get("model"),
               messages_before=before)
    receipts[request_id] = row
    save(RECEIPTS, receipts)
    print(json.dumps({k: row[k] for k in ("status", "request_id", "kind", "url", "user_message_id", "model")},
                     ensure_ascii=False))


def status(request_id, wait):
    receipts = load(RECEIPTS, {})
    row = receipts.get(request_id)
    if not row:
        print(json.dumps({"status": "unknown_request", "request_id": request_id}))
        return
    if row.get("status") in ("submitted", "unconfirmed", "attempting"):
        # The sender stopped before confirming: reconcile from the transcript, never by sending again.
        try:
            u, st = tab_js(row["window"], row["tab"], PAGE_STATE)
            mine = [m for m in st.get("msgs", []) if row["marker"] in m["text"]]
            if mine:
                row.update(status="delivered", url=u, user_message_id=mine[-1]["id"], model=st.get("model"))
                receipts[request_id] = row
                save(RECEIPTS, receipts)
        except RuntimeError as e:
            row["detail"] = f"reconcile failed: {e}"
    if row.get("status") not in ("delivered", "completed"):
        print(json.dumps({k: v for k, v in row.items() if k != "page"}, ensure_ascii=False))
        return
    deadline = time.time() + wait
    while True:
        u, st = tab_js(row["window"], row["tab"], PAGE_STATE)
        msgs = st.get("msgs", [])
        idx = max((i for i, m in enumerate(msgs) if row["marker"] in m["text"]), default=-1)
        reply = next((m for m in msgs[idx + 1:] if m["role"] == "assistant"), None) if idx >= 0 else None
        done = reply is not None and reply["text"].strip() and (not st.get("busy") or st.get("final"))
        if done or time.time() >= deadline:
            break
        time.sleep(2)
    out = {"status": "completed" if done else "running", "request_id": request_id, "url": u,
           "user_message_id": row.get("user_message_id"), "assistant_message_id": reply and reply["id"],
           "text": reply and reply["text"], "model": st.get("model")}
    if done:
        row.update(status="completed", url=u, assistant_message_id=reply["id"])
        receipts[request_id] = row
        save(RECEIPTS, receipts)
    print(json.dumps(out, ensure_ascii=False))


def read(url):
    win = worker_window()
    tab = find_tab(win, url)
    if not tab:
        sys.exit(json.dumps({"status": "not_open", "detail": "no worker tab with this exact URL"}))
    u, st = tab_js(win, tab, PAGE_STATE)
    print(json.dumps({"url": u, "model": st.get("model"), "messages": st.get("msgs")}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("--kind", choices=["chat", "dot"], required=True)
    n.add_argument("--request-id", required=True)
    n.add_argument("--message")
    n.add_argument("--clear-foreign-draft", metavar="PREFIX",
                   help="discard a leftover draft starting with PREFIX (backed up first); only when it is known residue")
    s = sub.add_parser("send")
    s.add_argument("--url", required=True)
    s.add_argument("--kind", choices=["chat", "dot"], default="chat")
    s.add_argument("--request-id", required=True)
    s.add_argument("--message")
    s.add_argument("--clear-foreign-draft", metavar="PREFIX")
    t = sub.add_parser("status")
    t.add_argument("--request-id", required=True)
    t.add_argument("--wait", type=int, default=0)
    r = sub.add_parser("read")
    r.add_argument("--url", required=True)
    a = ap.parse_args()
    if a.cmd in ("new", "send"):
        msg = a.message if a.message is not None else sys.stdin.read()
        if not msg.strip():
            sys.exit("empty message")
        deliver(a.kind, getattr(a, "url", None), a.request_id, msg.strip(), a.clear_foreign_draft)
    elif a.cmd == "status":
        status(a.request_id, a.wait)
    else:
        read(a.url)


if __name__ == "__main__":
    main()
