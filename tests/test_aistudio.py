import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("aistudio", ROOT / "skills/mcp-true/scripts/aistudio_handoff.py")
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)

class StudioHandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "state"

    def stage(self, **opts):
        return M.stage(self.root, **{"rid":"test", "prompt":"secret draft",
                                    "model":"gemini-4-neon", **opts})

    def test_never_delivered_or_sends(self):
        row = M.public(self.stage())
        self.assertEqual(row["status"], M.HOLD)
        self.assertIs(row["provider_received"], False)
        self.assertNotIn("secret draft", str(row))

    def test_private_and_explicit_read(self):
        record = self.stage()
        self.assertEqual((self.root / "test.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual(M.public(record, show_prompt=True)["local_prompt"], "secret draft")

    def test_second_call_is_idempotent(self):
        self.assertEqual(self.stage(), self.stage())
        with self.assertRaisesRegex(ValueError, "already staged"):
            self.stage(prompt="different")

    def test_exact_target_only(self):
        uri = "https://aistudio.google.com/prompts/abcdef-123456"
        self.assertEqual(self.stage(url=uri)["target"], uri)
        for url in (uri+"?a=1", uri+"#fragment", M.PLAYGROUND,
                    "https://aistudio.google.com@evil.test/prompts/abcdef-123456"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.stage(url=url)

    def test_invalid_inputs(self):
        for opts in (dict(rid="../bad"), dict(prompt=" "), dict(model="developer-api"),
                     dict(prompt="哈"*100000)):
            with self.subTest(keys=list(opts)), self.assertRaises(ValueError):
                self.stage(**opts)

    def test_concurrent_replays_only_stage_once(self):
        with ThreadPoolExecutor(6) as pool:
            rows = list(pool.map(lambda _: self.stage(), range(12)))
        self.assertTrue(all(x==rows[0] for x in rows))
        self.assertEqual(len(list(self.root.glob("*.json"))),1)
