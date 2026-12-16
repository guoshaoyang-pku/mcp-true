"""Mac Chrome primitives for the opt-in AI Studio transport; never activates Chrome."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

STATE = Path(os.environ.get("MCP_TRUE_STATE", Path.home() / ".local/share/mcp-true")) / "aistudio" / "browser"
WINDOW = STATE / "window.json"
TABS = STATE / "tabs.json"


def jxa(script, timeout=60):
    p = subprocess.run(["osascript", "-l", "JavaScript", "-e", script], capture_output=True, text=True,
                       timeout=timeout)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout).strip()[-600:])
    out = p.stdout.strip()
    return json.loads(out) if out[:1] in "{[" else out


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(path, data):
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(name, 0o600)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def default_browser_is_chrome():
    out = subprocess.run(["defaults", "read", "com.apple.LaunchServices/com.apple.launchservices.secure",
                          "LSHandlers"], capture_output=True, text=True).stdout
    i = out.find("LSHandlerURLScheme = https")
    return "com.google.chrome" in out[max(0, i - 300):i + 300].lower()


def worker_window():
    """Reuse one of the user's existing, visible Chrome windows (never create one)."""
    known = load(WINDOW, {}).get("id")
    script = f"""
const chrome = Application('Google Chrome');
const known = {json.dumps(known)};
const ws = chrome.windows().filter(w => w.visible() && w.mode() === 'normal');
let win = known ? ws.find(w => String(w.id()) === known) : null;
if (!win) win = ws[ws.length - 1];
if (!win) throw Error('no Chrome window open; open Chrome once');
JSON.stringify({{id: String(win.id())}})
"""
    r = jxa(script)
    save(WINDOW, {"id": r["id"]})
    return r["id"]


def our_tabs():
    return load(TABS, {}).get("tabs", [])


def remember_tab(tab):
    tabs = our_tabs()
    if tab not in tabs:
        save(TABS, {"tabs": (tabs + [tab])[-20:]})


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
    """Add a background tab without changing which tab the user is looking at."""
    script = f"""
const chrome = Application('Google Chrome');
const win = chrome.windows().find(w => String(w.id()) === {json.dumps(win)});
const keep = win.activeTabIndex();
win.tabs.push(chrome.Tab({{url: {json.dumps(url)}}}));
const t = win.tabs()[win.tabs().length - 1];
win.activeTabIndex = keep;
JSON.stringify({{tab: String(t.id())}})
"""
    tab = jxa(script)["tab"]
    remember_tab(tab)
    return tab
