from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest
spec=spec_from_file_location("tool",Path(__file__).parents[1]/"scripts/export_chatgpt_thread.py")
tool=module_from_spec(spec)
spec.loader.exec_module(tool)

class TestExport(unittest.TestCase):
    def test_branch_preserved(self):
        doc={"id":"exact","current_node":"b","mapping":{"a":{"parent":None,"message":{}},
                "b":{"parent":"a","message":{}},"c":{"parent":"a","message":{}}}}
        found=tool.pick([{"id":"other"},doc],"exact")
        self.assertEqual(tool.counts(found),{"all_nodes":3,"nodes_in_active_branch":2,"message_nodes":3})
        with self.assertRaises(ValueError): tool.pick([doc,doc],"exact")
    def test_reject_unverifiable_branch(self):
        with self.assertRaises(ValueError): tool.counts({"current_node":"missing","mapping":{}})
