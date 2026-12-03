#!/usr/bin/env python3
"""Use the existing native default browser on macOS, without requesting activation.

    default_browser.py open URL
    default_browser.py read URL [--last N] [--chars N]

Open uses native NSWorkspace with activates=False through the bundled native helper. It refuses a new open when the
default browser is already frontmost: a native URL-open can select a tab even
without activating the app. A successful result means the request was submitted,
not that the page loaded. Do not retry an unconfirmed request automatically.

Read uses only that default browser (Chrome or Safari), matches the complete URL,
and never opens, selects or navigates a tab. It returns loaded visible text, not
a complete transcript. JavaScript from Apple Events must already be allowed.
No separate browser, profile, headless instance or cloud browser is started.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from urllib.parse import quote, urlsplit, urlunsplit
from pathlib import Path

TIMEOUT_SECONDS = 15

DEFAULT_BROWSER_JXA = r"""
ObjC.import('AppKit');
function resolveBrowser(url) {
  const workspace = $.NSWorkspace.sharedWorkspace;
  const applicationURL = workspace.URLForApplicationToOpenURL($.NSURL.URLWithString(url));
  if (!applicationURL) throw new Error('no_default_browser');
  // Do not access applicationURL.path here: it has caused activation on this host.
  const bundleID = ObjC.unwrap($.NSBundle.bundleWithURL(applicationURL).bundleIdentifier);
  if (!bundleID) throw new Error('no_default_browser');
  return {workspace: workspace, applicationURL: applicationURL, bundleID: bundleID};
}
"""

READ_JXA = DEFAULT_BROWSER_JXA + r"""
function run(argv) {
  const input = JSON.parse(argv[0]);
  let browser;
  try { browser = resolveBrowser(input.url); }
  catch (e) { return JSON.stringify({error: 'no_default_browser', detail: String(e)}); }
  const supported = ['com.google.Chrome', 'com.apple.Safari'];
  if (supported.indexOf(browser.bundleID) < 0) {
    return JSON.stringify({error: 'unsupported_default_browser', browser: browser.bundleID});
  }
  // Check NSRunningApplication before constructing an AppleScript application proxy.
  if (Number($.NSRunningApplication.runningApplicationsWithBundleIdentifier(browser.bundleID).count) === 0) {
    return JSON.stringify({error: 'browser_not_running', browser: browser.bundleID});
  }
  const app = Application(browser.bundleID);
  const matches = [];
  const windows = app.windows();
  for (let i = 0; i < windows.length; i++) {
    const tabs = windows[i].tabs();
    for (let j = 0; j < tabs.length; j++) {
      // Query strings and fragments are part of the target; never strip them.
      if (String(tabs[j].url() || '') === input.url) matches.push(tabs[j]);
    }
  }
  if (matches.length !== 1) {
    return JSON.stringify({error: matches.length ? 'ambiguous_tab' : 'tab_not_found',
      browser: browser.bundleID, matches: matches.length});
  }
  const tab = matches[0];
  // Recheck immediately before reading in case the user navigated the tab.
  if (String(tab.url() || '') !== input.url) {
    return JSON.stringify({error: 'tab_changed', browser: browser.bundleID});
  }
  try {
    const isChrome = browser.bundleID === 'com.google.Chrome';
    const value = isChrome ? tab.execute({javascript: input.js}) :
      app.doJavaScript(input.js, {in: tab});
    const page = JSON.parse(value);
    if (page.url !== input.url) {
      return JSON.stringify({error: 'tab_changed', browser: browser.bundleID});
    }
    if (page.readyState === 'loading' || !page.hasBody) {
      return JSON.stringify({error: 'page_not_ready', browser: browser.bundleID});
    }
    return JSON.stringify({browser: browser.bundleID, url: page.url,
      title: page.title, text: page.text});
  } catch (e) {
    return JSON.stringify({error: 'page_read_failed', browser: browser.bundleID, detail: String(e),
      hint: 'Check permission to run JavaScript from Apple Events and that the page is loaded; do not switch browsers or change permissions automatically.'});
  }
}
"""

READ_JS = """(() => {
  const main = document.querySelector('main');
  return JSON.stringify({url: location.href, title: document.title,
    readyState: document.readyState, hasBody: Boolean(document.body),
    text: (main || document.body)?.innerText || ''});
})()"""


def normalize_url(url):
    """Accept web URLs only; preserve the complete query and fragment."""
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError
        _ = parsed.port
        if any(char.isspace() for char in url):
            raise ValueError
        host = parsed.hostname.encode("idna").decode("ascii").lower()
    except (ValueError, UnicodeError):
        raise ValueError("Use a complete http:// or https:// URL.") from None
    if ":" in host:
        host = "[" + host + "]"
    if parsed.port is not None and (parsed.scheme, parsed.port) not in (("http", 80), ("https", 443)):
        host += ":" + str(parsed.port)
    if "@" in parsed.netloc:
        host = parsed.netloc.rsplit("@", 1)[0] + "@" + host
    path = quote(parsed.path or "/", safe="/:@!$&'()*+,;=-._~%")
    query = quote(parsed.query, safe="/?:@!$&'()*+,;=-._~%")
    fragment = quote(parsed.fragment, safe="/?:@!$&'()*+,;=-._~%")
    return urlunsplit((parsed.scheme, host, path, query, fragment))


def run_process(command, timeout=TIMEOUT_SECONDS):
    try:
        out = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"error": "unconfirmed", "hint": "Timed out. Inspect the same browser before retrying; an open may already have happened."}
    except OSError as exc:
        return {"error": "helper_unavailable", "detail": str(exc)}
    # Native helpers return structured errors even with a nonzero exit status.
    try:
        result = json.loads(out.stdout.strip())
        if not isinstance(result, dict):
            raise ValueError
    except (ValueError, TypeError):
        if out.returncode != 0:
            return {"error": "helper_failed", "detail": (out.stderr or "").strip()[:400]}
        return {"error": "bad_output", "hint": "Inspect the same browser before retrying."}
    if out.returncode != 0 and not result.get("error"):
        return {"error": "helper_failed", "detail": (out.stderr or "").strip()[:400]}
    return result


def run_jxa(script, payload):
    if sys.platform != "darwin":
        return {"error": "unsupported_platform", "hint": "This helper requires macOS."}
    return run_process(["osascript", "-l", "JavaScript", "-e", script, json.dumps(payload)])


def run_native_open(url):
    if sys.platform != "darwin":
        return {"error": "unsupported_platform", "hint": "This helper requires macOS."}
    # Check installed toolchains directly: do not trigger an installer prompt.
    candidates = (
        Path("/Library/Developer/CommandLineTools/usr/bin/clang"),
        Path("/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin/clang"),
    )
    compiler = next((path for path in candidates if path.is_file()), None)
    if compiler is None:
        return {"error": "native_toolchain_missing", "hint": "The native opener requires an existing Xcode or Command Line Tools installation."}
    try:
        selected = subprocess.run(
            ["/usr/bin/xcrun", "--sdk", "macosx", "--show-sdk-path"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"error": "native_toolchain_missing", "detail": str(exc)[:400]}
    sdk = selected.stdout.strip()
    if selected.returncode != 0 or not Path(sdk).is_dir():
        return {"error": "native_toolchain_missing", "hint": "The selected macOS SDK is unavailable."}
    helper = Path(__file__).with_name("default_browser_open.m")
    if not helper.is_file():
        return {"error": "helper_missing", "hint": "Install the complete mcp-true skill directory, including default_browser_open.m."}
    # No persistent binary or alternate browser/profile is installed.
    with tempfile.TemporaryDirectory(prefix="mcp-true-browser-") as directory:
        binary = Path(directory) / "native-open"
        try:
            built = subprocess.run(
                [str(compiler), "-isysroot", sdk, "-fobjc-arc", "-fblocks", "-framework", "AppKit",
                 str(helper), "-o", str(binary)],
                capture_output=True, text=True, timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"error": "native_build_failed", "detail": str(exc)[:400]}
        if built.returncode != 0:
            return {"error": "native_build_failed", "detail": built.stderr.strip()[:400]}
        return run_process([str(binary), url])


def execute(command, url, last=0, chars=0):
    try:
        url = normalize_url(url)
    except ValueError as exc:
        return {"error": "invalid_url", "hint": str(exc)}
    if command == "open":
        return run_native_open(url)
    result = run_jxa(READ_JXA, {"url": url, "js": READ_JS})
    if result.get("error"):
        return result
    text = result.get("text") or ""
    if last:
        text = "\n".join(line for line in text.splitlines() if line.strip())
        text = "\n".join(text.splitlines()[-last:])
    if chars:
        text = text[:chars]
    result["text"] = text
    return result


def nonnegative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("Use zero or a positive number.")
    return number


def main():
    parser = argparse.ArgumentParser(description="Native default-browser helper for mcp-true (macOS).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    opening = sub.add_parser("open")
    opening.add_argument("url")
    reading = sub.add_parser("read")
    reading.add_argument("url")
    reading.add_argument("--last", type=nonnegative, default=0, help="keep the last N non-empty lines")
    reading.add_argument("--chars", type=nonnegative, default=0, help="keep the first N characters")
    args = parser.parse_args()
    result = execute(args.cmd, args.url, getattr(args, "last", 0), getattr(args, "chars", 0))
    print(json.dumps(result, ensure_ascii=False))
    return 2 if result.get("error") else 0


if __name__ == "__main__":
    sys.exit(main())
