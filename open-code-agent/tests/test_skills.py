import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from codeagent.models import Endpoint
from codeagent.skills import choose, catalog


class OpenModelsAndSkills(unittest.TestCase):
    def test_routing(self):
        self.assertEqual(choose("duplicate retry with sqlite"), "safe-retries")
        self.assertEqual(choose("/review-diff debug the UI"), "review-diff")
        self.assertIsNone(choose("hello"))

    def test_browser_catalog_matches_agent(self):
        items=json.loads((Path(__file__).resolve().parents[1]/"studio"/"skills.json").read_text())
        self.assertEqual({x["name"]:x["body"] for x in items},{k:v[1] for k,v in catalog().items()})

    def test_closed_model_rejected_before_network(self):
        with patch.dict(os.environ,{"CODEAGENT_MODEL":"closed-model","CODEAGENT_URL":"https://example.invalid/v1"}):
            with self.assertRaisesRegex(ValueError,"Unsupported model"):
                Endpoint("remote")

    def test_skill_enters_both_prompt_formats(self):
        for fmt in ("json","native"):
            with patch.dict(os.environ,{"CODEAGENT_TOOL_FORMAT":fmt}):
                model=Endpoint("local")
                with patch.object(model,"request",return_value={"choices":[{"message":{"content":"{}"}}]}) as call:
                    model.step("/trace-bug investigate",[])
                self.assertIn("Selected skill /trace-bug",call.call_args.args[1]["messages"][0]["content"])

    def test_read_only_repeat_offers_grounded_answer_in_both_formats(self):
        read = {"action": {"name": "read", "args": {"path": "a.py", "start": 1, "end": 2}},
                "observation": "def convert(x): return x"}
        for fmt in ("json", "native"):
            with patch.dict(os.environ, {"CODEAGENT_TOOL_FORMAT": fmt}):
                model = Endpoint("local")
                with patch.object(model, "request", return_value={"choices":[{"message":{"content":"{}"}}]}) as call:
                    model.step("Where is convert?", [{"read_only": True}, read, read])
                body = call.call_args.args[1]
                if fmt == "native":
                    names = [t["function"]["name"] for t in body["tools"]]
                else:
                    variants = body["response_format"]["json_schema"]["schema"]["anyOf"]
                    names = [v["properties"]["name"]["enum"][0] for v in variants]
                self.assertEqual(names, ["answer"])
