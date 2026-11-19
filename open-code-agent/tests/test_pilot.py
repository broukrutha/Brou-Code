import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from codeagent.agent import engage
from codeagent.models import Endpoint, Script, action
from codeagent.runner import run_tests
from codeagent.workspace import Workspace

SIMPLE = "import unittest\nclass External(unittest.TestCase):\n    def test_check(self):\n        self.assertTrue(True)\n"


class PilotEdges(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.root = self.base/"checkout"
        self.root.mkdir()
        self.subject = self.root/"logic.py"
        self.subject.write_text("enabled = False\n")
        self.tests = self.root/"test_logic.py"
        self.tests.write_text(SIMPLE)
        self.suite = self.base/"accept.py"
        self.suite.write_text(SIMPLE)
        self.journal = self.base/"session.json"
        for args in (["init","-q"],["add","."],["-c","user.name=test","-c","user.email=test@example.invalid","commit","-qm","start"]):
            subprocess.run(["git","-C",str(self.root),*args],check=True)

    def run_agent(self, approve=lambda _:True, resume=False):
        model = Script([action("read",path="logic.py",start=1,end=10),
                        action("propose",edits=[dict(path="logic.py",old="False",new="True")],test="test_logic.py")])
        return engage(self.root,self.journal,"Enable the switch",model,approve,
                      resume=resume,acceptance=self.suite,show=lambda _:None)

    def test_new_file_during_approval_prevents_any_write(self):
        def edit(_):
            (self.root/"new.py").write_text("value=1")
            return True
        with self.assertRaisesRegex(ValueError,"Workspace changed"):
            self.run_agent(edit)
        self.assertIn("False",self.subject.read_text())

    def test_branch_switch_same_commit(self):
        def switch(_):
            subprocess.run(["git","-C",str(self.root),"switch","-qc","other"],check=True)
            return True
        with self.assertRaisesRegex(ValueError,"branch changed"):
            self.run_agent(switch)
        self.assertIn("False",self.subject.read_text())

    def test_external_gate_blocks_green_repo(self):
        self.suite.write_text(SIMPLE.replace("assertTrue(True)","fail('operator rule')"))
        with self.assertRaisesRegex(ValueError,"Script exhausted"):
            self.run_agent()
        s=json.loads(self.journal.read_text())
        self.assertEqual([(t["scope"],t["exit"]) for t in s["tests"]],[("repository",0),("operator",1)])
        self.assertNotIn("operator rule",str(s["history"]))

    def test_external_definition_pinned_on_resume(self):
        def interrupt(_):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.run_agent(interrupt)
        self.suite.write_text(SIMPLE+"# changed\n")
        with self.assertRaisesRegex(ValueError,"Acceptance suite changed"):
            self.run_agent(resume=True)

    def test_resume_refuses_stale_success(self):
        self.assertTrue(self.run_agent()["passed"])
        self.subject.write_text("enabled = False\n")
        with self.assertRaisesRegex(ValueError,"Workspace changed"):
            self.run_agent(resume=True)

    def test_change_while_tests_execute(self):
        def changed(*args,**kw):
            result=run_tests(*args,**kw)
            self.subject.write_text("enabled = 'edited during tests'\n")
            return result
        with patch("codeagent.agent.run_tests", changed):
            with self.assertRaisesRegex(ValueError,"Workspace changed"):
                self.run_agent()

    def test_empty_skipped_and_expected_failure_suites(self):
        for src in ["import unittest", SIMPLE.replace("self.assertTrue(True)","self.skipTest('offline')"),
                    SIMPLE.replace("    def test_check","    @unittest.expectedFailure\n    def test_check").replace("assertTrue(True)","fail()")]:
            with self.subTest(src=src):
                self.tests.write_text(src)
                self.assertNotEqual(run_tests(Workspace(self.root))["exit"],0)

    def test_crlf_preserved(self):
        self.subject.write_bytes(b"enabled = False\r\n")
        self.assertTrue(self.run_agent()["passed"])
        self.assertEqual(self.subject.read_bytes(),b"enabled = True\r\n")

    def test_suite_inside_repo_rejected(self):
        self.suite=self.tests
        with self.assertRaisesRegex(ValueError,"external"):
            self.run_agent()

    def test_malformed_provider_envelopes(self):
        endpoint=Endpoint("local")
        for result in (None, {}, {"choices":[]}, {"choices":[None]}, {"choices":[{"message":{"tool_calls":[{}]}}]}):
            with self.subTest(result=result), patch.object(endpoint,"request",return_value=result):
                self.assertIsNone(endpoint.step("hello",[])[0])

    def test_review_receipt_omits_source_and_prompt(self):
        from codeagent.receipt import receipt
        s=self.run_agent()
        summary=receipt(s)
        text=json.dumps(summary)
        for private in [str(self.root), "Enable the switch", "enabled = True", "Ran 1 test"]:
            self.assertNotIn(private,text)
        self.assertEqual(summary["approvals"],1)
        self.assertEqual(summary["checks"][-1]["scope"],"operator")
        self.assertTrue(summary["passed"])
        self.assertIsNone(summary["tokens"])

    def test_schema_mode_has_same_controller_checks(self):
        endpoint=Endpoint("local")
        reply={"choices":[{"message":{"content":json.dumps(action("read",path="logic.py",start=1,end=2))}}],
               "usage":{"prompt_tokens":40,"completion_tokens":15}}
        with patch.dict("os.environ",{"CODEAGENT_TOOL_FORMAT":"json"}), patch.object(endpoint,"request",return_value=reply) as req:
            candidate,usage=endpoint.step("find the switch",[])
        self.assertEqual(candidate["name"],"read")
        self.assertEqual(usage["completion_tokens"],15)
        schema=req.call_args.args[1]["response_format"]["json_schema"]["schema"]
        offered={v["properties"]["name"]["enum"][0] for v in schema["anyOf"]}
        self.assertEqual(offered,{"search","read","files"})

    def test_provider_interruption_can_resume(self):
        with patch.object(Script,"step",side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                self.run_agent()
        interrupted=json.loads(self.journal.read_text())
        self.assertEqual(interrupted["trace"][-1]["event"],"provider_error")
        self.assertFalse(interrupted["applied"])
        self.assertTrue(self.run_agent(resume=True)["passed"])

    def test_product_language_finds_database_identifier(self):
        self.subject.write_text("def save_booking(cal_booking_uid):\n    return cal_booking_uid\n")
        ws=Workspace(self.root)
        result=ws.search("provider booking UID")
        self.assertEqual(result["lines"][0][:2],["logic.py",1])
        self.assertIsInstance(ws.search("cal_booking_uid"),list)

    def trial(self, approve=lambda _:True):
        from codeagent.trial import trial
        model=Script([action("read",path="logic.py",start=1,end=4),
                      action("propose",edits=[dict(path="logic.py",old="False",new="True")],test="test_logic.py")])
        return trial(self.root,self.journal,"Enable",model,approve,self.suite,self.base/"patch.diff",show=lambda _:None)

    def test_verified_patch_applies_to_dirty_source(self):
        self.subject.write_text("# user work\nenabled = False\n")
        initial=self.subject.read_bytes()
        self.assertTrue(self.trial()["passed"])
        self.assertEqual(self.subject.read_bytes(),initial)
        patchfile = self.base/"patch.diff"
        subprocess.run(["git","-C",str(self.root),"apply","--check",str(patchfile)],check=True)
        subprocess.run(["git","-C",str(self.root),"apply",str(patchfile)],check=True)
        self.assertEqual(self.subject.read_text(),"# user work\nenabled = True\n")

    def test_failed_trial_never_exports(self):
        self.suite.write_text(SIMPLE.replace("assertTrue(True)","fail()"))
        initial=self.subject.read_bytes()
        with self.assertRaisesRegex(ValueError,"Script exhausted"):
            self.trial()
        self.assertFalse((self.base/"patch.diff").exists())
        self.assertEqual(initial,self.subject.read_bytes())

    def test_trial_catches_source_drift(self):
        def change(_):
            self.subject.write_text("# edited externally")
            return True
        with self.assertRaisesRegex(ValueError,"Source changed during trial"):
            self.trial(change)
        self.assertFalse((self.base/"patch.diff").exists())
        self.assertEqual(self.subject.read_text(),"# edited externally")

    def test_syntax_error_caught_before_writing(self):
        from codeagent.workspace import prepare
        ws=Workspace(self.root)
        with self.assertRaisesRegex(ValueError,"does not parse"):
            prepare(ws,[dict(path="logic.py",old="False",new="(")],ws.snapshot())
        self.assertIn("False",self.subject.read_text())

    def test_traceback_localization_uses_project_code(self):
        from codeagent.trial import failing_frame
        self.subject.write_text("def compute():\n    return 1/0\n")
        log = 'File "/work/.codeagent-check.py", line 55\nFile "/work/logic.py", line 2'
        frame = failing_frame(Workspace(self.root),log)
        self.assertEqual((frame["path"],frame["start"],frame["end"]),("logic.py",1,2))
        self.assertNotIn("codeagent-check",str(frame))

    def test_exported_receipt_binds_patch(self):
        import hashlib
        from codeagent.receipt import receipt
        s=self.trial()
        self.assertTrue(receipt(s)["patch_exported"])
        self.assertEqual(receipt(s)["patch_sha256"],hashlib.sha256((self.base/"patch.diff").read_bytes()).hexdigest())
