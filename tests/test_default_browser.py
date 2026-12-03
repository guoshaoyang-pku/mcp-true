"""Regression checks for native-browser identity, URL boundaries and ambiguous dispatch."""
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / "skills/mcp-true/scripts/default_browser.py"
SPEC = importlib.util.spec_from_file_location("default_browser", PATH)
browser = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(browser)


class DefaultBrowserTests(unittest.TestCase):
    def test_web_url_keeps_query_and_fragment_while_normalizing_browser_spelling(self):
        self.assertEqual(
            browser.normalize_url("https://EXAMPLE.com:443/中文?q=a%20b&branch=2#turn-7"),
            "https://example.com/%E4%B8%AD%E6%96%87?q=a%20b&branch=2#turn-7",
        )
        self.assertNotEqual(
            browser.normalize_url("https://example.com/?branch=1#turn-7"),
            browser.normalize_url("https://example.com/?branch=2#turn-7"),
        )

    def test_non_web_handlers_never_reach_the_os(self):
        with patch.object(browser, "run_jxa") as run:
            for url in ["file:///etc/passwd", "x-apple.systempreferences:privacy", "javascript:alert(1)", "https://"]:
                self.assertEqual(browser.execute("open", url)["error"], "invalid_url")
            run.assert_not_called()

    def test_timeout_is_unconfirmed_and_not_retried(self):
        with patch.object(browser.sys, "platform", "darwin"), patch.object(
            browser.subprocess, "run", side_effect=subprocess.TimeoutExpired("osascript", 15)
        ) as run:
            self.assertEqual(browser.run_process(["native-opener"])["error"], "unconfirmed")
            run.assert_called_once()

    def test_default_browser_error_has_no_other_browser_fallback(self):
        result = {"error": "unsupported_default_browser", "browser": "example.native"}
        with patch.object(browser, "run_jxa", return_value=result) as run:
            self.assertEqual(browser.execute("read", "https://example.com/"), result)
            run.assert_called_once()

    def test_read_passes_complete_target_to_native_script(self):
        url = "https://example.com/?branch=2#turn-7"
        with patch.object(browser, "run_jxa", return_value={"url": url, "text": "answer"}) as run:
            self.assertEqual(browser.execute("read", url)["text"], "answer")
            self.assertEqual(run.call_args.args[1]["url"], url)

    def test_loading_or_duplicate_tabs_are_not_reported_as_read(self):
        for reason in ["page_not_ready", "ambiguous_tab", "tab_changed"]:
            with patch.object(browser, "run_jxa", return_value={"error": reason}) as run:
                self.assertEqual(browser.execute("read", "https://example.com/")["error"], reason)
                run.assert_called_once()

    def test_malformed_native_result_is_not_success(self):
        for stdout in ["not JSON", "[]", "true"]:
            out = subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")
            with patch.object(browser.sys, "platform", "darwin"), patch.object(
                browser.subprocess, "run", return_value=out
            ):
                self.assertEqual(browser.run_process(["native-opener"])["error"], "bad_output")

    def test_read_limits_preserve_identity_metadata(self):
        url = "https://example.com/?branch=2#turn-7"
        with patch.object(browser, "run_jxa", return_value={"url": url, "browser": "com.google.Chrome", "text": "one\n\n two\nthree"}):
            result = browser.execute("read", url, last=2, chars=5)
            self.assertEqual(result["text"], " two\n")
            self.assertEqual(result["url"], url)
            self.assertEqual(result["browser"], "com.google.Chrome")


    def test_native_refusal_keeps_its_reason_on_nonzero_exit(self):
        refusal = {"error": "browser_frontmost", "browser": "com.google.Chrome"}
        out = subprocess.CompletedProcess([], 2, stdout=json.dumps(refusal), stderr="")
        with patch.object(browser.subprocess, "run", return_value=out) as run:
            self.assertEqual(browser.run_process(["native-opener"]), refusal)
            run.assert_called_once()

    def test_missing_toolchain_cannot_launch_a_fallback_browser(self):
        with patch.object(browser.sys, "platform", "darwin"), patch.object(
            browser.Path, "is_file", return_value=False
        ), patch.object(browser.subprocess, "run") as run:
            self.assertEqual(browser.run_native_open("https://example.com/")["error"], "native_toolchain_missing")
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
