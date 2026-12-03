#!/usr/bin/env python3
"""Open a URL in the user's default browser and read the page, on macOS, without taking focus.

    default_browser.py open URL
    default_browser.py read URL [--last N] [--chars N] [--json]

`open` asks NSWorkspace to open the URL in the default browser with activation disabled, and `read`
returns the visible text of the matching tab through AppleScript. Neither activates the browser: both
were checked with another app frontmost, and it stayed frontmost.
Chrome needs View > Developer > Allow JavaScript from Apple Events; Safari needs Develop > Allow
JavaScript from Apple Events. Reading is read-only: it never types, clicks or sends. A virtualized
page may expose only the loaded messages; say so when reporting a read. True headless Chrome is not
used: it would need the default profile, which is locked while the browser runs; a separate profile
would lose the sign-in. The background tab is the windowless path.
"""
import argparse
import json
import subprocess
import sys

OPEN_JXA = r"""
ObjC.import('AppKit');
function run(argv) {
  const u = $.NSURL.URLWithString(argv[0]);
  const app = $.NSWorkspace.sharedWorkspace.URLForApplicationToOpenURL(u);
  if (!app) return JSON.stringify({error: 'no_default_app'});
  const cfg = $.NSWorkspaceOpenConfiguration.alloc.init;
  cfg.activates = false;
  $.NSWorkspace.sharedWorkspace.openURLsWithApplicationAtURLConfigurationCompletionHandler(
    $.NSArray.arrayWithObject(u), app, cfg, null);
  return JSON.stringify({ok: true});
}
"""

CHROME_JXA = r"""
function run(argv) {
  const input = JSON.parse(argv[0]);
  const chrome = Application('com.google.Chrome');
  if (!chrome.running()) return JSON.stringify({error: 'chrome_not_running'});
  const wins = chrome.windows();
  for (let i = 0; i < wins.length; i++) {
    const w = wins[i];
    let tabs;
    try { tabs = w.tabs(); } catch (e) { continue; }
    for (let j = 0; j < tabs.length; j++) {
      const t = tabs[j];
      let raw = '';
      try { raw = String(t.url() || ''); } catch (e) { continue; }
      if (raw.split('?')[0].split('#')[0] !== input.url) continue;
      let out = null, err = null;
      try { out = t.execute({javascript: input.js}); } catch (e) { err = String(e); }
      return JSON.stringify({title: String(t.title() || ''), text: out, error: err});
    }
  }
  return JSON.stringify({error: 'tab_not_found'});
}
"""

SAFARI_JXA = r"""
function run(argv) {
  const input = JSON.parse(argv[0]);
  const safari = Application('com.apple.Safari');
  if (!safari.running()) return JSON.stringify({error: 'safari_not_running'});
  const wins = safari.windows();
  for (let i = 0; i < wins.length; i++) {
    let tabs;
    try { tabs = wins[i].tabs(); } catch (e) { continue; }
    for (let j = 0; j < tabs.length; j++) {
      const t = tabs[j];
      let raw = '';
      try { raw = String(t.url() || ''); } catch (e) { continue; }
      if (raw.split('?')[0].split('#')[0] !== input.url) continue;
      try {
        const out = t.doJavaScript(input.js);
        return JSON.stringify({title: String(t.name() || ''), text: out, error: null});
      } catch (e) {
        return JSON.stringify({error: 'javascript_blocked', detail: String(e)});
      }
    }
  }
  return JSON.stringify({error: 'tab_not_found'});
}
"""

READ_JS = "(() => { const m = document.querySelector('main'); return (m ? m.innerText : document.body.innerText); })()"


def open_url(url):
    out = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", OPEN_JXA, url],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        print(json.dumps({"error": "open_failed", "detail": (out.stderr or "").strip()[:300]}, ensure_ascii=False))
        return 2
    try:
        result = json.loads(out.stdout.strip().splitlines()[0])
    except Exception:
        result = {"error": "bad_output"}
    if result.get("error"):
        print(json.dumps(result, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


def run_jxa(script, url, js):
    payload = json.dumps({"url": url, "js": js})
    out = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script, payload],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        return {"error": "osascript_failed", "detail": (out.stderr or "").strip()[:400]}
    try:
        return json.loads(out.stdout.strip().splitlines()[0])
    except Exception:
        return {"error": "bad_output", "detail": out.stdout[:200]}


def read(url, last, chars):
    result = run_jxa(CHROME_JXA, url, READ_JS)
    if result.get("error") in ("chrome_not_running", "tab_not_found", "javascript_blocked", "osascript_failed"):
        safari = run_jxa(SAFARI_JXA, url, READ_JS)
        if not safari.get("error"):
            result = safari
    if result.get("error"):
        hint = {
            "chrome_not_running": "open Chrome, or open the URL first",
            "tab_not_found": "open the URL in the default browser first (default_browser.py open)",
            "javascript_blocked": "enable Allow JavaScript from Apple Events in the browser's Develop menu",
        }.get(result["error"], result.get("detail", ""))
        print(json.dumps({"error": result["error"], "hint": hint, "detail": result.get("detail")}, ensure_ascii=False))
        return 2
    text = result.get("text") or ""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if last:
        text = "\n".join(lines[-last:])
    if chars:
        text = text[:chars]
    print(json.dumps({"title": result.get("title"), "text": text}, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Default-browser opener and reader for mcp-true (macOS).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_open = sub.add_parser("open")
    p_open.add_argument("url")
    p_read = sub.add_parser("read")
    p_read.add_argument("url")
    p_read.add_argument("--last", type=int, default=0, help="keep only the last N non-empty lines")
    p_read.add_argument("--chars", type=int, default=0, help="truncate the text to N characters")
    args = ap.parse_args()
    if args.cmd == "open":
        return open_url(args.url)
    return read(args.url, args.last, args.chars)


if __name__ == "__main__":
    sys.exit(main())
