import io
from contextlib import redirect_stdout
from pathlib import Path
from subprocess import CompletedProcess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/mcp-true/scripts"))
import codex_send


class ExistingTurnModelTests(unittest.TestCase):
    def test_resume_pins_the_requested_model(self):
        done = CompletedProcess([], 0, '{"type":"turn.completed"}', '')
        with patch.object(codex_send.subprocess, 'run', return_value=done) as spawn:
            for model in [None, 'gpt-6.2-sol']:
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(codex_send.immediate('id', '/tmp', 'test', 2, True, model), 0)
                argv = spawn.call_args.args[0]
                self.assertEqual(argv[argv.index('--model') + 1], model or 'gpt-6.2-astra')
            with self.assertRaises(ValueError):
                codex_send.immediate('id', '/tmp', 'test', 2, True, 'gpt-5.6-sol')
            self.assertEqual(spawn.call_count, 2)
