import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
A2A = ROOT / "skills/mcp-true/scripts/a2a.py"

FAKE = textwrap.dedent('''\
    +++
    id = "fake"
    name = "Fake"
    summary = "test agent"
    skills_dir = "{skills}"
    [ops.send]
    cmd = ["{python}", "-c", "import sys; print('GOT', sys.argv[1:], sys.stdin.read())", "{to}", ["--model", "{model}"]]
    stdin = true
    +++

    ## 接收方须知

    receiver rule

    ## 作为发起方

    caller rule of fake
    ''')


class A2ATests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.state = self.tmp / "state"
        (self.state / "agents").mkdir(parents=True)
        self.shared = self.tmp / "shared-skills"
        self.agent_skills = self.tmp / "fake-skills"
        (self.state / "agents" / "fake.md").write_text(FAKE.replace("{skills}", str(self.agent_skills)))
        (self.state / "a2a.local.toml").write_text(textwrap.dedent(f'''\
            [skills]
            canonical = "{self.shared}"
            [callers.fake]
            exclude = ["gemini"]
            '''))

    def run_a2a(self, *args, stdin=None, self_id="fake"):
        env = dict(os.environ, MCP_TRUE_STATE=str(self.state), MCP_TRUE_SELF=self_id)
        return subprocess.run([sys.executable, str(A2A), *args], input=stdin, text=True,
                              capture_output=True, env=env)

    def test_list_merges_shared_and_local_agents_and_applies_caller_filter(self):
        out = json.loads(self.run_a2a("list", "--json").stdout)
        ids = [a["id"] for a in out["agents"]]
        self.assertIn("fake", ids)
        self.assertIn("codex", ids)
        self.assertIn("lor", ids)
        self.assertNotIn("gemini", ids)
        self.assertEqual("fake", out["self"])

    def test_show_includes_caller_notes_but_hides_targets_own_caller_section(self):
        out = self.run_a2a("show", "codex").stdout
        self.assertIn("caller rule of fake", out)
        self.assertIn("接收方须知", out)
        own = self.run_a2a("show", "codex", self_id="lor").stdout
        self.assertNotIn("Codex Desktop 内开项目聊天", own)

    def test_send_renders_optional_groups_and_header(self):
        r = self.run_a2a("send", "fake", "--to", "T1", "--request-id", "r1", stdin="hello")
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertIn("GOT ['T1']", r.stdout)
        self.assertIn("[a2a from=fake to=fake request_id=r1]", r.stdout)
        r = self.run_a2a("send", "fake", "--to", "T1", "--model", "m", "--request-id", "r2", "--no-header", stdin="x")
        self.assertIn("GOT ['T1', '--model', 'm'] x", r.stdout)

    def test_retry_with_different_parameters_is_refused(self):
        self.assertEqual(0, self.run_a2a("send", "fake", "--to", "T1", "--request-id", "r3", stdin="a").returncode)
        self.assertEqual(0, self.run_a2a("send", "fake", "--to", "T1", "--request-id", "r3", stdin="a").returncode)
        r = self.run_a2a("send", "fake", "--to", "T1", "--request-id", "r3", stdin="b")
        self.assertNotEqual(0, r.returncode)
        self.assertIn("already used", r.stderr)

    def test_missing_required_argument_and_unsupported_op(self):
        r = self.run_a2a("send", "fake", stdin="x")
        self.assertIn("missing --to", r.stderr)
        r = self.run_a2a("status", "fake", "--request-id", "x")
        self.assertIn("no 'status' route", r.stderr)

    def test_caller_secrets_are_not_passed_to_other_agents(self):
        (self.state / "agents" / "envy.md").write_text(textwrap.dedent('''\
            +++
            id = "envy"
            [ops.send]
            cmd = ["{python}", "-c", "import os; print(sorted(k for k in os.environ if k.startswith('LOR_')))", "{to}"]
            stdin = true
            +++
            '''))
        env = dict(os.environ, MCP_TRUE_STATE=str(self.state), MCP_TRUE_SELF="lor",
                   LOR_SESSION_TOKEN="secret", LOR_SESSION_ID="abc")
        r = subprocess.run([sys.executable, str(A2A), "send", "envy", "--to", "x", "--request-id", "e1"],
                           input="hi", text=True, capture_output=True, env=env)
        self.assertIn("LOR_SESSION_ID", r.stdout)
        self.assertNotIn("LOR_SESSION_TOKEN", r.stdout)

    def test_hold_refuses_new_and_send_and_ack_records_receiver(self):
        toml = self.state / "a2a.local.toml"
        toml.write_text(toml.read_text() + '[agents.fake]\nhold = "browser policy"\n')
        r = self.run_a2a("send", "fake", "--to", "T1", "--request-id", "h1", stdin="x")
        self.assertNotEqual(0, r.returncode)
        self.assertIn("on hold", r.stderr)
        self.assertIn("on hold", self.run_a2a("list").stdout)
        r = self.run_a2a("send", "fake", "--to", "T1", "--request-id", "h1", "--override-hold", stdin="x")
        self.assertEqual(0, r.returncode, r.stderr)
        r = self.run_a2a("ack", "--request-id", "h1", "--note", "got it", self_id="codex")
        self.assertIn('"acked"', r.stdout)
        rows = self.run_a2a("acks", "--request-id", "h").stdout.strip().splitlines()
        self.assertEqual("codex", json.loads(rows[-1])["by"])

    def test_skills_sync_links_adopts_and_prunes(self):
        for name in ("shared-one",):
            (self.shared / name).mkdir(parents=True)
            (self.shared / name / "SKILL.md").write_text("---\nname: shared-one\n---\n")
        (self.agent_skills / "mine").mkdir(parents=True)
        (self.agent_skills / "mine" / "SKILL.md").write_text("---\nname: mine\n---\n")
        # only check the fake agent: disable real agents' skills dirs for this test
        toml = self.state / "a2a.local.toml"
        toml.write_text(toml.read_text() + "".join(
            f'[agents.{a}]\nskills_dir = ""\n' for a in ("lor", "codex", "claude-code", "antigravity", "verdent")))
        r = self.run_a2a("skills", "sync", "--adopt")
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertTrue((self.agent_skills / "shared-one").is_symlink())
        self.assertTrue((self.shared / "mine" / "SKILL.md").is_file())
        self.assertTrue((self.agent_skills / "mine").is_symlink())
        self.assertIn("all agents in sync", self.run_a2a("skills", "status").stdout)
        import shutil
        shutil.rmtree(self.shared / "shared-one")
        self.run_a2a("skills", "sync")
        self.assertFalse(os.path.lexists(self.agent_skills / "shared-one"))


if __name__ == "__main__":
    unittest.main()
