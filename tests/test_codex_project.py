import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4


SCRIPT = Path(__file__).resolve().parents[1] / "skills/mcp-true/scripts/codex_project.py"
spec = importlib.util.spec_from_file_location("codex_project", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class FakeProjects:
    def __init__(self, root):
        self.project = {"id": str(uuid4()), "name": "project", "roots": [{"path": str(root)}]}
        self.other = {"id": str(uuid4()), "name": "project", "roots": [{"path": str(root / "other")}]}
        self.thread = {"id": str(uuid4()), "projectId": None, "cwd": str(root / "checkout"), "ephemeral": False}
        self.calls = []
        self.apply_updates = True

    def request(self, method, params):
        self.calls.append((method, params))
        if method == "project/list":
            if not params.get("cursor"):
                return {"data": [self.other], "nextCursor": "second"}
            return {"data": [self.project], "nextCursor": None}
        if method == "thread/list":
            return {"data": []}  # Default listing filters out exec workers.
        if method == "thread/read":
            return {"thread": self.thread.copy()}
        if method == "thread/metadata/update":
            if self.apply_updates:
                self.thread["projectId"] = params["projectId"]
            return {"thread": self.thread.copy()}
        raise AssertionError(method)


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.server = FakeProjects(self.root)

    def test_lookup_by_root_or_exact_id(self):
        self.assertEqual(module.resolve_project(self.server, str(self.root)), self.server.project)
        self.assertEqual(module.resolve_project(self.server, self.server.other["id"]), self.server.other)

    def test_refuse_ambiguous_names_and_unknown_root(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            module.resolve_project(self.server, "project")
        with self.assertRaisesRegex(ValueError, "unknown"):
            module.resolve_project(self.server, str(self.root / "checkout"))

    def test_original_thread_and_cwd_survive_idempotent_binding(self):
        initial = dict(self.server.thread)
        args = self.server, self.server.project, initial["id"]
        first = module.attach_thread(*args)
        self.assertEqual(first, module.attach_thread(*args))
        self.assertEqual(first["cwd"], initial["cwd"])
        self.assertFalse(first["default_project_listed"])
        self.assertEqual(first["url"], "codex://threads/" + initial["id"])
        self.assertEqual([c[0] for c in self.server.calls],
                         ["thread/read", "thread/metadata/update", "thread/read", "thread/list", "thread/read", "thread/list"])

    def test_explicit_move_only_and_binding_must_be_observed(self):
        self.server.thread["projectId"] = self.server.other["id"]
        args = self.server, self.server.project, self.server.thread["id"]
        with self.assertRaisesRegex(ValueError, "another project"):
            module.attach_thread(*args)
        self.server.apply_updates = False
        with self.assertRaisesRegex(RuntimeError, "did not confirm"):
            module.attach_thread(*args, allow_move=True)

    def test_transport_preserves_interleaved_notification_and_server_request(self):
        exe = self.root / "codex"
        exe.write_text("""#!/usr/bin/env python3
import json, sys
for line in sys.stdin:
    msg = json.loads(line)
    if msg.get('method') == 'initialize':
        print(json.dumps({'id': msg['id'], 'result': {}}), flush=True)
    if msg.get('method') == 'example':
        for response in [{'method': 'note'}, {'id': msg['id'], 'method': 'approval', 'params': {}},
                         {'id': msg['id'], 'result': {'ok': True}}]:
            print(json.dumps(response), flush=True)
    if msg.get('result') == 'received':
        print(json.dumps({'method': 'receipt'}), flush=True)
""")
        exe.chmod(0o700)
        with module.AppServer(str(exe)) as server:
            self.assertEqual(server.request("example", {}), {"ok": True})
            self.assertEqual(server.next_message()["method"], "note")
            approval = server.next_message()
            self.assertEqual(approval["method"], "approval")
            server.respond(approval["id"], "received")
            self.assertEqual(server.next_message()["method"], "receipt")


if __name__ == "__main__":
    unittest.main()
