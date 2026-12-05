import importlib.util
import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1] / "skills/mcp-true/scripts/cc_send.py"
)


def _load_cc_send():
    spec = importlib.util.spec_from_file_location("cc_send", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


cc_send = _load_cc_send()


def _agents_proc(sessions):
    return subprocess.CompletedProcess(
        ["claude", "agents", "--json"], 0, stdout=json.dumps(sessions), stderr=""
    )


class CCSendTests(unittest.TestCase):
    def test_dry_run_resolves_exact_session_id(self):
        sessions = [
            {
                "sessionId": "11111111-1111-1111-1111-111111111111",
                "name": "Target Session",
                "cwd": "/tmp/demo",
                "pid": 1234,
                "status": "idle",
            }
        ]
        buf = io.StringIO()
        with (
            patch.object(sys, "argv", ["cc_send.py", "--session-id", "11111111-1111-1111-1111-111111111111", "--message", "hi", "--dry-run", "--json"]),
            patch("subprocess.run", return_value=_agents_proc(sessions)),
            redirect_stdout(buf),
        ):
            rc = cc_send.main()
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["status"], "resolved")
        self.assertEqual(out["pid"], 1234)
        self.assertEqual(out["target_name"], "Target Session")

    def test_missing_session_returns_exit_3_not_live(self):
        buf = io.StringIO()
        with (
            patch.object(sys, "argv", ["cc_send.py", "--session-id", "missing-uuid", "--message", "hi", "--json"]),
            patch("subprocess.run", return_value=_agents_proc([])),
            redirect_stdout(buf),
        ):
            rc = cc_send.main()
        self.assertEqual(rc, 3)
        self.assertEqual(json.loads(buf.getvalue())["status"], "not_live")

    def test_ambiguous_name_returns_exit_3(self):
        sessions = [
            {"sessionId": "aaa", "name": "Dup", "cwd": "/tmp/a", "status": "idle"},
            {"sessionId": "bbb", "name": "Dup", "cwd": "/tmp/b", "status": "busy"},
        ]
        buf = io.StringIO()
        with (
            patch.object(sys, "argv", ["cc_send.py", "--name", "Dup", "--message", "hi", "--dry-run", "--json"]),
            patch("subprocess.run", return_value=_agents_proc(sessions)),
            redirect_stdout(buf),
        ):
            rc = cc_send.main()
        self.assertEqual(rc, 3)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["status"], "not_live")
        self.assertIn("aaa", out["detail"])

    def test_successful_send_requires_sendmessage_tool_result(self):
        sessions = [
            {"sessionId": "11111111-1111-1111-1111-111111111111", "name": "Target", "cwd": "/tmp/demo", "status": "busy"}
        ]
        stream = "\n".join(
            [
                json.dumps({
                    "type": "assistant",
                    "message": {"content": [{"type": "tool_use", "id": "tu_1", "name": "SendMessage", "input": {"to": "Target"}}]},
                }),
                json.dumps({
                    "type": "user",
                    "message": {"content": [{"type": "tool_result", "tool_use_id": "tu_1", "is_error": False, "content": [{"type": "text", "text": "{\"success\":true,\"msg_id\":\"m1\"}"}]}]},
                }),
                json.dumps({"type": "result", "is_error": False, "result": "delivered"}),
            ]
        )
        relay_proc = subprocess.CompletedProcess(["claude"], 0, stdout=stream, stderr="")
        buf = io.StringIO()
        with (
            patch.object(sys, "argv", ["cc_send.py", "--session-id", "11111111-1111-1111-1111-111111111111", "--message", "hello", "--json"]),
            patch("subprocess.run", side_effect=[_agents_proc(sessions), relay_proc]),
            redirect_stdout(buf),
        ):
            rc = cc_send.main()
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["status"], "sent")
        self.assertEqual(out["send_results"][0]["is_error"], False)

    def test_sendmessage_error_or_missing_call_is_blocked(self):
        sessions = [
            {"sessionId": "11111111-1111-1111-1111-111111111111", "name": "Target", "cwd": "/tmp/demo", "status": "idle"}
        ]
        # Case 1: SendMessage returned is_error=True
        err_stream = "\n".join(
            [
                json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "tu_1", "name": "SendMessage", "input": {}}]}}),
                json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "tu_1", "is_error": True, "content": "refused"}]}}),
                json.dumps({"type": "result", "is_error": False, "result": "failed"}),
            ]
        )
        buf1 = io.StringIO()
        with (
            patch.object(sys, "argv", ["cc_send.py", "--session-id", "11111111-1111-1111-1111-111111111111", "--message", "hello", "--json"]),
            patch("subprocess.run", side_effect=[_agents_proc(sessions), subprocess.CompletedProcess(["claude"], 0, stdout=err_stream, stderr="")]),
            redirect_stdout(buf1),
        ):
            rc1 = cc_send.main()
        self.assertEqual(rc1, 4)
        self.assertEqual(json.loads(buf1.getvalue())["status"], "blocked")

        # Case 2: model claimed success without calling SendMessage
        fake_stream = json.dumps({"type": "result", "is_error": False, "result": "sent"})
        buf2 = io.StringIO()
        with (
            patch.object(sys, "argv", ["cc_send.py", "--session-id", "11111111-1111-1111-1111-111111111111", "--message", "hello", "--json"]),
            patch("subprocess.run", side_effect=[_agents_proc(sessions), subprocess.CompletedProcess(["claude"], 0, stdout=fake_stream, stderr="")]),
            redirect_stdout(buf2),
        ):
            rc2 = cc_send.main()
        self.assertEqual(rc2, 4)
        self.assertEqual(json.loads(buf2.getvalue())["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
