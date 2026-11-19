import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from codeagent.agent import engage
from codeagent.models import DEMO_TASK, Script, action
from codeagent.runner import run_tests
from codeagent.workspace import Workspace, prepare


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)/"repo"
        shutil.copytree(Path(__file__).resolve().parents[1]/"demo", self.repo)
        self.session = Path(tmp.name)/"session.json"
        for args in (["init","-q"],["add","."],["-c","user.name=Demo","-c","user.email=a@example.invalid","commit","-qm","demo"]):
            subprocess.run(["git","-C",str(self.repo),*args],check=True)

    def agent(self, model=None, approve=lambda _:True, resume=False):
        return engage(self.repo,self.session,DEMO_TASK,model or Script(),approve,resume=resume,show=lambda _:None)

    def test_failed_test_then_repair_and_dirty_file(self):
        dirty=self.repo/"notes.txt"
        dirty.write_text("in progress")
        s=self.agent()
        self.assertTrue(s["passed"])
        self.assertEqual([t["exit"] for t in s["tests"]],[1,0])
        self.assertEqual(dirty.read_text(),"in progress")
        self.assertIn("AttributeError",str(s["history"]))

    def test_cancel(self):
        before=Workspace(self.repo).snapshot()
        s=self.agent(approve=lambda _:False)
        self.assertFalse(s["passed"])
        self.assertEqual(Workspace(self.repo).snapshot(),before)

    def test_malformed_output(self):
        s=self.agent(Script([None]*4))
        self.assertEqual(s["reason"],"Repeated ineffective action")
        self.assertEqual(s["calls"],3)

    def test_change_during_review(self):
        def race(q):
            (self.repo/"pricing.py").write_text("# user's new edit")
            return True
        with self.assertRaisesRegex(ValueError,"changed"):
            self.agent(approve=race)
        self.assertEqual((self.repo/"pricing.py").read_text(),"# user's new edit")

    def test_partial_write_resume(self):
        from unittest.mock import patch
        from codeagent.workspace import atomic
        def interrupt(path,data):
            atomic(path,data)
            if path.name=="pricing.py":
                raise KeyboardInterrupt
        with patch("codeagent.workspace.atomic",interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.agent()
        self.assertIn("float(price)",(self.repo/"pricing.py").read_text())
        s=self.agent(resume=True)
        self.assertTrue(s["passed"])
        self.assertEqual((self.repo/"test_pricing.py").read_text().count("def test_zero_discount"),1)

    def test_links_cannot_be_read(self):
        outside=self.repo.parent/"secret.py"
        outside.write_text("outside")
        try:
            (self.repo/"link.py").symlink_to(outside)
        except OSError:
            self.skipTest("Cannot create symlinks on this system")
        ws=Workspace(self.repo)
        for name in ("link.py","../secret.py"):
            with self.assertRaises(ValueError):
                ws.data(name)

    def test_runner_isolated(self):
        sentinel=self.repo.parent/"private.txt"
        sentinel.write_text("private")
        probe=f"import os,socket; assert not os.path.exists({str(sentinel)!r}); assert not os.access('/work/pricing.py',os.W_OK)"
        self.assertEqual(run_tests(Workspace(self.repo),probe=probe)["exit"],0)

    def test_read_only_mode_refuses_edits(self):
        model=Script([action("propose",edits=[dict(path="pricing.py",old="return 0",new="return price")],test=""),
                      action("answer",text="pricing.py")])
        s=engage(self.repo,self.session,"Where is pricing?",model,lambda _:True,navigation=True,show=lambda _:None)
        self.assertEqual(s["answer"],"pricing.py")
        self.assertFalse(s["applied"])

    def test_plain_java(self):
        (self.repo/"TestMain.java").write_text("class TestMain { public static void main(String[] args) { assert 1+1==2; } }")
        result=run_tests(Workspace(self.repo),"TestMain.java")
        self.assertEqual(result["exit"],0,result["output"])

    def test_endpoint_missing_tool_call(self):
        from unittest.mock import patch
        from codeagent.models import Endpoint
        endpoint=Endpoint("local")
        reply={"choices":[{"message":{"content":"done"}}],"usage":{"prompt_tokens":8}}
        with patch.object(endpoint,"request",return_value=reply):
            a,usage=endpoint.step("read",[])
        self.assertIsNone(a)
        self.assertEqual(usage["prompt_tokens"],8)
