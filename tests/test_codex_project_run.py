import concurrent.futures
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/mcp-true/scripts"))
import codex_project_run as runner


class Server:
    tid = "600ebbf4-e214-44f0-96f8-59c4fa853abb"

    def __init__(self, root):
        self.root = root
        self.calls = []
        self.source = "vscode"
        self.model_override = None
        self.project_id = "project-id"
        self.in_project_list = True
        self.messages = [
            {"method": "turn/completed", "params": {"threadId": self.tid, "turn": {"id": "other", "status": "completed"}}},
            {"method": "turn/completed", "params": {"threadId": self.tid, "turn": {"id": "turn-1", "status": "completed"}}},
        ]

    def request(self, method, params):
        self.calls.append((method, params))
        thread = {"id": self.tid, "cwd": str(self.root), "projectId": self.project_id, "source": self.source,
                  "ephemeral": False}
        if method == "project/list":
            return {"data": [{"id": "project-id", "name": "task-infra", "roots": [{"path": str(self.root)}]}]}
        if method == "thread/start":
            return {"thread": thread, "model": self.model_override or params["model"]}
        if method == "thread/list":
            return {"data": [thread] if self.in_project_list else []}
        if method == "turn/start":
            return {"turn": {"id": "turn-1"}}
        if method == "thread/name/set":
            return {}
        raise AssertionError(method)

    def next_message(self, timeout):
        return self.messages.pop(0)


class ProjectRunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.server = Server(self.root)
        # The fake app-server has no stdout pipe; exercise the no-follow-up path and keep sockets in the temp dir.
        for name, value in (("endpoint", lambda thread: self.root / "owners" / f"{thread}.sock"),
                            ("followup_listener", lambda address: (_ for _ in ()).throw(OSError("test: no listener")))):
            patcher = patch.object(runner, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.req = dict(project="task-infra", cwd=None, title="matrix", sandbox="workspace-write", prompt="do the task")
        self.row = {"status": "starting", "project_list_verified": False}

    def test_create_turn_and_verify_project(self):
        runner.run(self.server, self.req, self.row, lambda: None)
        self.assertEqual("completed", self.row["status"])
        self.assertTrue(self.row["project_list_verified"])
        self.assertEqual("codex://threads/" + self.server.tid, self.row["url"])
        calls = dict(self.server.calls)
        self.assertEqual(runner.DEFAULT_MODEL, calls["thread/start"]["model"])
        self.assertEqual(runner.DEFAULT_MODEL, calls["turn/start"]["model"])
        self.assertEqual(runner.DEFAULT_MODEL, self.row["model"])
        self.assertEqual("project-id", calls["thread/start"]["projectId"])
        self.assertEqual(str(self.root), calls["thread/start"]["cwd"])
        self.assertEqual("workspace-write", calls["thread/start"]["sandbox"])
        self.assertEqual(self.server.tid, calls["turn/start"]["threadId"])
        self.assertEqual(calls["thread/list"]["includedThreadIds"], [self.server.tid])

    def test_sol_selected_for_heavy_work_and_reroute_reported(self):
        req = dict(self.req, model="gpt-6.2-sol")
        self.server.messages.insert(0, {"method": "model/rerouted", "params": {
            "threadId": self.server.tid, "turnId": "turn-1", "fromModel": req["model"],
            "toModel": "gpt-6.2-astra", "reason": "test"
        }})
        runner.run(self.server, req, self.row, lambda: None)
        calls = dict(self.server.calls)
        self.assertEqual("gpt-6.2-sol", calls["thread/start"]["model"])
        self.assertEqual("gpt-6.2-sol", calls["turn/start"]["model"])
        self.assertEqual("gpt-6.2-sol", self.row["requested_model"])
        self.assertEqual("gpt-6.2-astra", self.row["model"])

    def test_unexpected_model_does_not_receive_task(self):
        self.server.model_override = "gpt-5.6-sol"
        with self.assertRaisesRegex(RuntimeError, "no turn was sent"):
            runner.run(self.server, self.req, self.row, lambda: None)
        self.assertEqual("gpt-5.6-sol", self.row["model"])
        self.assertNotIn("turn/start", dict(self.server.calls))

    def test_legacy_receipt_is_reused_without_relaunch_or_model_attribution(self):
        import hashlib
        import json
        folder = self.root / "old-id"
        folder.mkdir()
        old_digest = hashlib.sha256(json.dumps(self.req, sort_keys=True).encode()).hexdigest()
        old_receipt = {"status":"completed", "digest": old_digest}
        runner.save(folder / "receipt.json", old_receipt)
        with patch.object(runner.subprocess, "Popen") as spawn:
            self.assertEqual(runner.start(folder, dict(self.req, model=runner.DEFAULT_MODEL), 0), old_receipt)
            with self.assertRaisesRegex(ValueError, "different inputs"):
                runner.start(folder, dict(self.req, model="gpt-6.2-sol"), 0)
            spawn.assert_not_called()

    def test_missing_from_list_stays_unverified(self):
        self.server.in_project_list = False
        runner.run(self.server, self.req, self.row, lambda: None)
        self.assertFalse(self.row["project_list_verified"])

    def test_wrong_project_never_receives_turn(self):
        self.server.project_id = "wrong-project"
        with self.assertRaisesRegex(RuntimeError, "unexpected"):
            runner.run(self.server, self.req, self.row, lambda: None)
        self.assertEqual(self.row["thread_id"], self.server.tid)
        self.assertNotIn("turn/start", dict(self.server.calls))

    def test_unknown_project_and_wrong_cwd_are_read_only(self):
        for req in (dict(self.req, project="absent"), dict(self.req, cwd=str(self.root.parent))):
            with self.assertRaises(ValueError):
                runner.run(self.server, req, self.row, lambda: None)
        self.assertNotIn("thread/start", dict(self.server.calls))

    def test_concurrent_retry_uses_one_owner_and_does_not_replay_lost_owner(self):
        folder = self.root / "test-id"
        with patch.object(runner.subprocess, "Popen") as spawn:
            with concurrent.futures.ThreadPoolExecutor(4) as pool:
                rows = list(pool.map(lambda _: runner.start(folder, self.req, 0), range(4)))
            self.assertEqual(spawn.call_count, 1)
            self.assertEqual({r["status"] for r in rows}, {"unconfirmed"})
            with self.assertRaisesRegex(ValueError, "different inputs"):
                runner.start(folder, dict(self.req, prompt="other"), 0)
            self.assertEqual(spawn.call_count, 1)


if __name__ == "__main__":
    unittest.main()
