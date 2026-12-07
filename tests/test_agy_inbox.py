import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4


SCRIPT = Path(__file__).resolve().parents[1] / "skills/mcp-true/scripts/agy_inbox.py"


class AgyInboxTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.state = root / "state"
        self.app = root / "app"
        self.target = str(uuid4())
        self.other = str(uuid4())
        for session in (self.target, self.other):
            transcript = self.log_path(session)
            transcript.parent.mkdir(parents=True)
            transcript.touch()
        self.base = [sys.executable, str(SCRIPT), "--state-dir", str(self.state),
                     "--app-data-dir", str(self.app)]

    def log_path(self, session):
        return self.app / "brain" / session / ".system_generated/logs/transcript.jsonl"

    def cli(self, *args, stdin="", success=True):
        proc = subprocess.run([*self.base, *args], input=stdin, capture_output=True, text=True, timeout=5)
        if success:
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout)
        self.assertNotEqual(proc.returncode, 0)
        return json.loads(proc.stderr)

    def send(self, *, body="你好\nline 2", target=None, success=True):
        return self.cli("send", "--conversation-id", target or self.target, "--request-id", "case-1",
                        stdin=body, success=success)

    def event(self, session, **updates):
        data = dict(hookEventName="PreInvocation", conversationId=session, transcriptPath=str(self.log_path(session)))
        return self.cli("hook", stdin=json.dumps({**data, **updates}))

    def test_target_host_and_lifecycle(self):
        self.assertEqual(self.event(self.target), {})
        self.assertFalse(self.state.exists())
        self.assertEqual(self.send()["status"], "queued")
        self.assertEqual(self.event(self.other), {})
        self.assertEqual(self.event(self.target, hookEventName="SessionStart"), {})
        self.assertEqual(self.event(self.target, transcriptPath=str(self.log_path(self.target)) + ".cli"), {})
        result = self.event(self.target)
        self.assertEqual(result["injectSteps"], [{"userMessage": "[mcp-true external agent | request_id=case-1]\n你好\nline 2"}])
        self.assertEqual(self.event(self.target), {})
        self.assertEqual(self.send()["status"], "hook_claimed")
        status = self.cli("status", "--conversation-id", self.target, "--request-id", "case-1")
        self.assertEqual(status["status"], "hook_claimed")
        self.assertEqual(os.stat(self.state).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(self.state / "inbox.sqlite3").st_mode & 0o777, 0o600)

    def test_reject_partial_unknown_and_conflicting_requests(self):
        self.assertEqual(self.send(target=self.target[:8], success=False)["status"], "error")
        self.assertEqual(self.send(target=str(uuid4()), success=False)["status"], "error")
        self.assertEqual(self.send(body=" ", success=False)["status"], "error")
        self.assertEqual(self.send()["status"], "queued")
        self.assertEqual(self.send(body="different", success=False)["status"], "error")
        self.assertEqual(self.send(target=self.other, success=False)["status"], "error")
        self.assertEqual(self.event(self.other), {})

    def test_concurrent_retries_and_claims(self):
        with ThreadPoolExecutor(8) as pool:
            receipts = list(pool.map(lambda _: self.send(), range(8)))
            self.assertEqual(len({r["expires_at"] for r in receipts}), 1)
            results = list(pool.map(lambda _: self.event(self.target), range(8)))
        self.assertEqual(sum("injectSteps" in r for r in results), 1)

    def test_verify_only_exact_original_user_input_in_target_conversation(self):
        self.send()
        body = self.event(self.target)["injectSteps"][0]["userMessage"]
        query = ["status", "--conversation-id", self.target, "--request-id", "case-1"]
        self.assertNotIn("transcript_check", self.cli(*query))
        wrapped = f"<USER_REQUEST>\n{body}\n</USER_REQUEST>"
        original = dict(type="USER_INPUT", source="USER_EXPLICIT", step_index=17, content=wrapped)
        decoys = [
            {**original, "type": "PLANNER_RESPONSE"},
            {**original, "type": "TOOL_RESULT"},
            {**original, "source": "MODEL"},
            {**original, "content": "Someone wrote: " + wrapped},
            {**original, "content": wrapped + "\nHere is my comment on that message."},
            {**original, "content": "<USER_REQUEST>\nquote:\n" + body + "\n</USER_REQUEST>"},
            {**original, "content": body + " — mentioned only"},
        ]
        self.log_path(self.other).write_text(json.dumps(original) + "\n")
        self.log_path(self.target).write_text("incomplete\n" + "".join(json.dumps(row) + "\n" for row in decoys))
        result = self.cli(*query, "--verify-transcript")
        self.assertEqual((result["status"], result["transcript_check"]), ("hook_claimed", "not_observed"))
        for content in (body, wrapped + "\n<ADDITIONAL_METADATA>\n...</ADDITIONAL_METADATA>"):
            self.log_path(self.target).write_text(json.dumps({**original, "content": content}) + "\n")
            result = self.cli(*query, "--verify-transcript")
            self.assertEqual((result["status"], result["step_index"]), ("observed_in_transcript", 17))
        self.log_path(self.target).unlink()
        self.assertEqual(self.cli(*query, "--verify-transcript")["transcript_check"], "unavailable")

    def test_expiry_no_automatic_rearm(self):
        self.send()
        with closing(sqlite3.connect(self.state / "inbox.sqlite3")) as db, db:
            db.execute("UPDATE requests SET expires=0")
        self.assertEqual(self.event(self.target), {})
        self.assertEqual(self.send()["status"], "expired")

    def test_insecure_or_symlinked_state_rejected(self):
        self.state.mkdir(mode=0o700)
        self.state.chmod(0o755)
        self.assertEqual(self.send(success=False)["status"], "error")
        self.state.chmod(0o700)
        (self.state / "inbox.sqlite3").symlink_to(self.log_path(self.target))
        self.assertEqual(self.send(success=False)["status"], "error")
        self.assertEqual(self.log_path(self.target).read_bytes(), b"")


if __name__ == "__main__":
    unittest.main()
