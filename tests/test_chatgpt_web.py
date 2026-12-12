"""Offline checks for ChatGPT draft safety and delivery receipts."""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "skills/mcp-true/scripts/chatgpt_web.py"
SPEC = importlib.util.spec_from_file_location("chatgpt_web", PATH)
w = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(w)
U = "https://chatgpt.com/c/01234567-89ab-cdef-0123-456789abcdef"
H = "https://chatgpt.com/"
M = "⟦a2a:req⟧"


class ChatGPTWebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        st = Path(self.tmp.name)
        q = patch.multiple(
            w,
            STATE=st,
            RECEIPTS=st / "receipts.json",
            WINDOW=st / "window.json",
            TABS=st / "tabs.json",
        )
        q.start()
        self.addCleanup(q.stop)
        self.e = {"composer": True, "ready": "complete", "draft": "", "msgs": []}
        self.ops = []
        for k, v in dict(
            default_browser_is_chrome=lambda: True,
            worker_window=lambda: "win",
            find_tab=lambda *_: "tab",
            open_tab=lambda *_: "tab",
            Shown=lambda *_: contextlib.nullcontext(),
        ).items():
            q = patch.object(w, k, v)
            q.start()
            self.addCleanup(q.stop)
        q = patch.object(w.time, "sleep", lambda _: None)
        q.start()
        self.addCleanup(q.stop)
        q = patch.object(w, "tab_js", self.js)
        q.start()
        self.addCleanup(q.stop)
        q = patch.object(w, "wait_state", self.wait)
        q.start()
        self.addCleanup(q.stop)
        self.out = ("clicked",)
        self.echo = {"role": "user", "id": "new-1", "text": M + " hello"}
        self.result_url = U

    def wait(self, win, tab, pred, seconds):
        if seconds == 30 and self.ops:
            value = dict(self.e, msgs=[self.echo] if self.echo else [])
            return self.result_url, value
        return U, self.e

    def js(self, win, tab, js):
        if js == w.PAGE_STATE:
            return self.result_url, dict(self.e, msgs=[self.echo] if self.echo else [])
        if "ClipboardEvent" in js:
            self.ops.append("typed")
            return U, {"ok": True}
        self.ops.append("button")
        return U, {"status": self.out[0]}

    def invoke(self, op="send", req="req", message="hello"):
        args = ["chatgpt_web.py", op, "--request-id", req]
        if op == "send":
            args += ["--url", U, "--message", message]
        output = io.StringIO()
        with patch.object(sys, "argv", args), contextlib.redirect_stdout(output):
            w.main()
        return json.loads(output.getvalue())

    def receipt(self, req="req"):
        return json.loads(w.RECEIPTS.read_text())[req]

    def test_existing_agent_draft_unchanged(self):
        self.e["draft"] = "⟦a2a:old⟧ edited private draft"
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.invoke()
        self.assertEqual(self.ops, [])
        self.assertEqual(self.receipt()["status"], "blocked_before_input")

    def test_existing_user_draft_unchanged(self):
        self.e["draft"] = "unmarked user text"
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.invoke()
        self.assertEqual(self.ops, [])

    def test_click_then_verified(self):
        self.assertEqual(self.invoke()["status"], "delivered")
        self.assertEqual(self.receipt()["user_message_id"], "new-1")
        self.assertEqual(self.ops, ["typed", "button"])
        self.assertEqual(self.invoke()["user_message_id"], "new-1")
        self.assertEqual(self.ops, ["typed", "button"])

    def test_different_payload_rejected(self):
        self.invoke()
        with self.assertRaises(SystemExit):
            self.invoke(message="something else")
        self.assertEqual(self.ops, ["typed", "button"])

    def test_click_without_confirmation_no_retry(self):
        self.echo = None
        for _ in range(2):
            with (
                contextlib.redirect_stdout(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                self.invoke()
        self.assertEqual(self.ops, ["typed", "button"])
        self.assertEqual(self.receipt()["status"], "unconfirmed")

    def test_manual_send_reconciles(self):
        self.echo = None
        self.out = ("draft_changed",)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.invoke()
        self.echo = {"role": "user", "id": "manual1", "text": M + " hello"}
        self.assertEqual(self.invoke("status")["user_message_id"], "manual1")
        self.assertEqual(self.ops, ["typed", "button"])

    def test_assistant_echo_rejected(self):
        self.echo["role"] = "assistant"
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.invoke()
        self.assertEqual(self.receipt()["status"], "unconfirmed")

    def test_missing_id_rejected(self):
        self.echo["id"] = None
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.invoke()
        self.assertEqual(self.receipt()["status"], "unconfirmed")

    def test_wrong_destination_rejected(self):
        self.result_url = "https://chatgpt.com/c/11234567-89ab-cdef-0123-456789abcdef"
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.invoke()
        self.assertEqual(self.receipt()["status"], "unconfirmed")

    def test_temporary_and_preexisting_rejected(self):
        self.assertFalse(
            w.verified_turn(
                {"kind": "chat", "marker": M, "message": "hello"},
                H,
                {"msgs": [self.echo]},
            )
        )
        self.assertFalse(
            w.verified_turn(
                {
                    "kind": "chat",
                    "marker": M,
                    "message": "hello",
                    "previous_user_ids": ["new-1"],
                },
                U,
                {"msgs": [self.echo]},
            )
        )

    def test_wrong_body_rejected(self):
        self.echo["text"] = M + " wrong body"
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.invoke()
        self.assertEqual(self.receipt()["status"], "unconfirmed")

    def test_local_url_rejected(self):
        self.assertFalse(
            w.verified_turn(
                {"kind": "chat", "marker": M, "message": "hello"},
                H + "c/local-chatgpt%3A01234567-89ab-cdef-0123-456789abcdef",
                {"msgs": [self.echo]},
            )
        )

    def test_click_js_no_enter_and_exact(self):
        j = w.click_exact(M + " hello")
        self.assertNotIn("KeyboardEvent", j)
        self.assertIn("trim() !==", j)

    def test_receipt_write_uses_0600(self):
        self.invoke()
        self.assertEqual(w.RECEIPTS.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main(verbosity=2)
