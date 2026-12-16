import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"skills/mcp-true/scripts"))
import aistudio_web as w
import aistudio_handoff as h

GOOD = {"thinking":"Extra High","no_key": True, "ultra": True, "editor": True, "dialogs": False}
NO_KEY = {"key_control": True, "no_key": False, "ultra": True, "editor": True, "dialogs": False}

class StudioWebTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.row=h.stage(self.root,"q1","local draft","gemini-4-neon")
        for name,result in [("default_browser_is_chrome",True),("worker_window","w"),("open_tab","t")]:
            p=patch.object(w.chrome,name,return_value=result)
            p.start()
            self.addCleanup(p.stop)

    def test_paid_gate_stops_before_input(self):
        with patch.object(w,"invoke",return_value=NO_KEY) as f:
            result=w.dispatch(self.root,self.row)
        self.assertEqual(result["status"],"blocked_before_input")
        self.assertEqual([c.args[1] for c in f.call_args_list],["observe"])

    def test_retry_never_resends_even_when_uncertain(self):
        with patch.object(w,"invoke",side_effect=[GOOD,{"staged":True},{"clicked":True}]) as f:
            self.assertEqual(w.dispatch(self.root,self.row)["status"],"submit_unconfirmed")
            self.assertEqual(w.dispatch(self.root,self.row)["status"],"submit_unconfirmed")
        self.assertEqual([c.args[1] for c in f.call_args_list],["observe","prepare","submit"])
        self.assertFalse(w.load(self.root,"q1")["provider_received"])

    def test_draft_mismatch_never_clicks(self):
        with patch.object(w,"invoke",side_effect=[GOOD,{"error":"existing_draft"}]) as f:
            result=w.dispatch(self.root,self.row)
        self.assertEqual(result["status"],"blocked_before_input")
        self.assertEqual(f.call_count,2)

    def test_click_failure_not_delivery(self):
        with patch.object(w,"invoke",side_effect=[GOOD,{"staged":True},{"error":"subscription_not_verified"}]):
            result=w.dispatch(self.root,self.row)
        self.assertEqual(result["status"],"blocked_after_input")
        self.assertFalse(result["provider_received"])

    def test_disconnect_after_click_keeps_pending(self):
        with patch.object(w,"invoke",side_effect=[GOOD,{"staged":True},RuntimeError("tab busy")]):
            with self.assertRaises(RuntimeError):
                w.dispatch(self.root,self.row)
        self.assertEqual(w.load(self.root,"q1")["status"],"submit_unconfirmed")

    def test_only_native_marker_completes(self):
        with patch.object(w,"invoke",side_effect=[GOOD,{"staged":True},{"clicked":True}]):
            r=w.dispatch(self.root,self.row)
        snap={"user_matches":0,"answer":"unrelated","stop":False,"response_finished":True,"url":"https://aistudio.google.com/prompts/mock-saved"}
        with patch.object(w,"invoke",return_value=snap):
            self.assertEqual(w.observe(self.root,r)["status"],"submit_unconfirmed")
        snap["user_matches"]=1
        snap["answer"]="real reply"
        with patch.object(w,"invoke",return_value=snap),patch.object(w.time,"time",side_effect=[10,14]):
            self.assertEqual(w.observe(self.root,r)["status"],"delivered")
            self.assertEqual(w.observe(self.root,r)["status"],"completed")
        self.assertEqual(w.report(r)["answer"],"real reply")
        self.assertNotIn("input",w.report(r))

    def test_followup_needs_an_own_completed_tab(self):
        with patch.object(w,"invoke") as f:
            self.assertEqual(w.dispatch(self.root,self.row,"ghost")["status"],"blocked_before_input")
            f.assert_not_called()


    def test_permission_denial_is_terminal_not_an_answer(self):
        with patch.object(w,"invoke",side_effect=[GOOD,{"staged":True},{"clicked":True}]):
            r=w.dispatch(self.root,self.row)
        snap={"user_matches":1,"answer":"permission denied","generation_error":"permission_denied","stop":False,"url":h.PLAYGROUND}
        with patch.object(w,"invoke",return_value=snap) as f:
            result=w.observe(self.root,r)
            self.assertEqual(result["status"],"provider_rejected")
            self.assertTrue(result["provider_received"])
            self.assertNotIn("answer",result)
            self.assertEqual(w.observe(self.root,r)["status"],"provider_rejected")
            self.assertEqual(f.call_count,1)

    def test_manual_neon_stages_without_click_and_then_observes_native_marker(self):
        with patch.object(w,"invoke",side_effect=[GOOD,{"staged":True}]) as f:
            r=w.dispatch(self.root,self.row,manual_submit=True)
            self.assertEqual(r["status"],"awaiting_user_run")
            self.assertFalse(r["provider_received"])
            self.assertEqual(r["url"],h.PLAYGROUND+"?model=gemini-4-neon")
            w.chrome.open_tab.assert_called_once_with("w",r["url"])
            self.assertEqual([c.args[1] for c in f.call_args_list],["observe","prepare"])
        snap={"user_matches":1,"answer":"operator submitted","stop":False,"response_finished":True,"url":"https://aistudio.google.com/prompts/mock-saved"}
        with patch.object(w,"invoke",return_value=snap),patch.object(w.time,"time",side_effect=[10,14]):
            self.assertEqual(w.observe(self.root,r)["status"],"delivered")
            self.assertEqual(w.observe(self.root,r)["status"],"completed")

    def test_neon_does_not_stage_if_extra_high_not_verified(self):
        medium={**GOOD,"thinking":"High"}
        with patch.object(w,"invoke",side_effect=[medium,{"requested":True},{"error":"thinking_option_unavailable"}]) as f:
            result=w.dispatch(self.root,self.row)
        self.assertEqual(result["status"],"blocked_before_input")
        self.assertEqual([c.args[1] for c in f.call_args_list],["observe","open_thinking","select_thinking"])

    def test_waits_for_late_control_and_overlay_then_verifies(self):
        loading={**GOOD,"thinking":""}
        high={**GOOD,"thinking":"High","thinking_control":True}
        with patch.object(w,"invoke",side_effect=[loading,high,{"requested":True},{"error":"thinking_option_pending"},{"requested":True},GOOD,{"staged":True}]) as f, patch.object(w.time,"sleep"):
            r=w.dispatch(self.root,self.row,manual_submit=True)
        self.assertEqual(r["status"],"awaiting_user_run")
        self.assertEqual(r["observed"]["thinking"],"Extra High")
        self.assertEqual([c.args[1] for c in f.call_args_list],["observe","observe","open_thinking","select_thinking","select_thinking","observe","prepare"])

    def test_no_completion_from_partial_or_unpersisted_chat(self):
        with patch.object(w,"invoke",side_effect=[GOOD,{"staged":True},{"clicked":True}]):
            r=w.dispatch(self.root,self.row)
        base={"user_matches":1,"answer":"dep","stop":False,"response_finished":True,"url":h.PLAYGROUND+"?model=gemini-4-neon"}
        with patch.object(w,"invoke",return_value=base):
            self.assertEqual(w.observe(self.root,r)["status"],"delivered")
            self.assertNotIn("reply_hash",r)
        base.update(url="https://aistudio.google.com/prompts/native-id",response_finished=False)
        with patch.object(w,"invoke",return_value=base):
            self.assertEqual(w.observe(self.root,r)["status"],"delivered")
            self.assertNotIn("reply_hash",r)
        base.update(answer="complete answer",response_finished=True)
        with patch.object(w,"invoke",return_value=base),patch.object(w.time,"time",side_effect=[10,10.8,13.2]):
            self.assertEqual(w.observe(self.root,r)["status"],"delivered")
            self.assertEqual(w.observe(self.root,r)["status"],"delivered")
            self.assertEqual(w.observe(self.root,r)["status"],"completed")
        self.assertEqual(w.report(r)["answer"],"complete answer")

    def test_development_tools_profile(self):
        on=[[name,"true"] for name in w.DEVELOPMENT_TOOLS]
        off=[[name,"false"] for name in w.DEVELOPMENT_TOOLS]
        with patch.object(w,"invoke",side_effect=[{**GOOD,"tools":off},{"requested":True},{**GOOD,"tools":on},{"staged":True}]) as f:
            r=w.dispatch(self.root,self.row,manual_submit=True,tool_profile="development")
        self.assertEqual(r["status"],"awaiting_user_run")
        self.assertTrue(w.tools_match(r["observed"],"development"))
        self.assertFalse(w.tools_match(r["observed"],"none"))
        self.assertFalse(w.tools_match({"tools":on+[["unknown","true"]]},"development"))
        self.assertEqual([c.args[1] for c in f.call_args_list],["observe","configure_tools","observe","prepare"])
