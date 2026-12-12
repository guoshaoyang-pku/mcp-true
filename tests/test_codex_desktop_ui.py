import argparse
import importlib
import io
from contextlib import redirect_stdout
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/mcp-true/scripts"))
# Stub the framework load only; test the actual UI decisions without touching a desktop.
with patch("ctypes.CDLL", side_effect=lambda _: MagicMock()):
    ui = importlib.import_module("codex_desktop_ui")
import codex_desktop_send as send


class DesktopDiscoveryTests(unittest.TestCase):
    def test_bundle_search_is_independent_of_app_name(self):
        with patch.object(ui.subprocess, "check_output", return_value="[123]") as run:
            self.assertEqual(ui.running_pids(), [123])
            argv = run.call_args.args[0]
            self.assertIn('com.openai.codex', argv[-1])
            self.assertNotIn('.app', argv[-1])

    def test_find_process_before_checking_permissions(self):
        for pids, reason in [([], "desktop_not_running"),
                             ([1, 2], "desktop_process_ambiguous"),
                             ([1], "accessibility_denied")]:
            with self.subTest(pids=pids), patch.object(ui, "running_pids", return_value=pids), \
                    patch.object(ui, "trusted", return_value=False) as trust, \
                    patch.object(ui, "app_for_pid") as create:
                with self.assertRaises(ui.Blocked) as blocked:
                    ui.running_app()
                self.assertEqual(ui.blocked_receipt(blocked.exception)["code"], reason)
                self.assertEqual(trust.call_count, int(len(pids) == 1))
                create.assert_not_called()

    def test_invalid_process_probe_is_not_treated_as_no_app(self):
        with patch.object(ui.subprocess, "check_output", return_value="{}"):
            with self.assertRaises(ui.Blocked) as blocked:
                ui.running_pids()
        self.assertEqual(blocked.exception.code, "desktop_probe_failed")

    def test_window_and_target_errors_are_distinct(self):
        for windows, reason in [
            (None, "desktop_windows_unavailable"),
            ([], "desktop_no_open_window"),
            ([2], "desktop_no_open_window"),  # Matching but minimized.
            ([3], "desktop_target_not_shown"),
            ([4, 5], "desktop_target_ambiguous"),
        ]:
            t = MagicMock()
            values = {("app", "AXWindows"): windows, (2, "AXMinimized"): True,
                      (3, "AXTitle"): "Other", (4, "AXTitle"): "Target",
                      (5, "AXTitle"): "Target"}
            t.attr.side_effect = lambda node, key: values.get((node, key))
            with self.subTest(windows=windows), self.assertRaises(ui.Blocked) as blocked:
                ui.composer(t, "app", "Target", [])
            self.assertEqual(blocked.exception.code, reason)
            t.walk.assert_not_called()

    def test_a_failure_after_a_possible_effect_is_reconciled(self):
        args = ["codex_desktop_ui.py", "send", "--thread", THREAD, "--action", "send"]

        def failed_after_insert(app, args, title, texts, original, message, mutates, effect):
            effect[0] = True
            raise ValueError("Accessibility disconnected")

        receipt = io.StringIO()
        with patch.object(sys, "argv", args), patch.object(sys, "stdin", io.StringIO("marker")), \
                patch.object(ui, "running_app", return_value=123), \
                patch.object(ui, "identity", return_value=("Title", [])), \
                patch.object(ui, "turn", return_value=("turn", "completed")), \
                patch.object(ui, "run_ui", side_effect=failed_after_insert), redirect_stdout(receipt):
            self.assertEqual(ui.main(), 4)
        self.assertIn('"status": "reconcile"', receipt.getvalue())


THREAD = "00000000-0000-4000-8000-000000000001"


class DesktopReceiptTests(unittest.TestCase):
    def test_structured_block_reason_propagates(self):
        p = CompletedProcess([], 3, '{"status":"blocked","code":"accessibility_denied","detail":"Grant Accessibility."}', "")
        self.assertEqual(send.ui_failure(p),
                         {"status": "blocked", "code": "accessibility_denied", "detail": "Grant Accessibility."})
        self.assertEqual(send.ui_failure(CompletedProcess([], 3, "", "unexpected"))["status"], "unconfirmed")

    def test_uncertain_result_and_timeout_never_send_twice_for_same_request(self):
        for process in [
            CompletedProcess([], 4, '{"status":"reconcile","detail":"Verify the draft."}', ""),
            TimeoutExpired("fake-ui", 20),
        ]:
            with self.subTest(process=process), TemporaryDirectory() as tmp, \
                    patch.object(send, "LEDGER", Path(tmp)), \
                    patch.object(send, "desktop_record", return_value=("/tmp", "model", False)), \
                    patch.object(send, "current_turn", return_value=("turn-1", "inProgress")), \
                    patch.object(send, "checkpoint", return_value=23), \
                    patch.object(send, "delivery", return_value=None), \
                    patch("codex_owned_turn.steer_owned", return_value={"status": "unavailable"}), \
                    patch("codex_desktop_daemon.try_send", return_value={"status": "unavailable"}), \
                    patch.object(send.subprocess, "run", side_effect=[process]) as run:
                for _ in range(2):
                    receipt = send.send(THREAD, "marker", "same-request", timeout=0)
                    self.assertEqual(receipt["status"], "unconfirmed")
                run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
