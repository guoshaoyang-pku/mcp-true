import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess
import bridge

class TestBridge(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        p=patch.dict(os.environ,{"NEON_STATE":self.temp.name,"NEON_CODEX_CWD":self.temp.name})
        p.start()
        self.addCleanup(p.stop)

    def test_identical_request_is_not_replayed_conflict_is_rejected(self):
        a=bridge.start("r1","work")
        self.assertEqual(a,bridge.start("r1","work"))
        self.assertEqual(len(bridge.read("r1")["events"]),1)
        with self.assertRaises(ValueError): bridge.start("r1","different")

    def test_pagination_and_no_false_completion(self):
        native="00000000-0000-0000-0000-000000000001"
        events=[dict(type="thread.started",thread_id=native), dict(type="turn.started"),dict(type="turn.completed")]
        p=CompletedProcess([],0,"\n".join(map(json.dumps,events)),"")
        with patch("bridge.subprocess.run",return_value=p) as native_call:
            self.assertEqual(bridge.start("r2","work","codex")["thread_id"],native)
            self.assertEqual(bridge.start("r2","work","codex")["state"],"completed")
            self.assertEqual(native_call.call_count,1)
        a=bridge.read("r2",limit=2)
        self.assertTrue(a["has_more"])
        self.assertEqual(bridge.read("r2",a["next_after"])["events"][0]["seq"],3)
        with patch("bridge.subprocess.run",return_value=CompletedProcess([],0,"","")):
            self.assertEqual(bridge.start("r3","work","codex")["state"],"unconfirmed")

    def test_new_and_resumed_cli_invocations_use_selected_model(self):
        native = "00000000-0000-0000-0000-000000000001"
        with patch("bridge.subprocess.run", return_value=CompletedProcess([], 0, "", "")) as call:
            for key, thread, model in [("default", None, None), ("heavy", native, "gpt-6.2-sol")]:
                row = bridge.start(key, "work", "codex", thread, model=model)
                selected = model or "gpt-6.2-astra"
                argv = call.call_args.args[0]
                self.assertEqual(argv[argv.index("--model") + 1], selected)
                self.assertEqual(row["requested_model"], selected)
                self.assertEqual(bridge.status(key)["requested_model"], selected)
            with self.assertRaises(ValueError):
                bridge.start("old", "work", "codex", model="gpt-5.6-sol")
            with self.assertRaises(ValueError):
                bridge.start("default", "work", "codex", model="gpt-6.2-sol")
            self.assertEqual(call.call_count, 2)

    def test_unknown(self):
        self.assertEqual(bridge.status("unknown")["state"],"unknown_request")
        self.assertEqual(bridge.read("unknown")["events"],[])

if __name__=="__main__": unittest.main()
