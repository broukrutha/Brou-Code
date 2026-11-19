"""Run from project root: python bench/run.py --variant baseline --trials 3"""
import argparse
import json
from pathlib import Path
import platform
import os
import shutil
import statistics
import subprocess
import tempfile
import time

from codeagent.agent import engage
from codeagent.models import DEMO_TASK, Endpoint, Script, action
from codeagent.runner import run_tests
from codeagent.workspace import Workspace

ROOT = Path(__file__).resolve().parents[1]
# (id, kind, natural-language request, function, bad expression, good expression, input, output)
CASES = [
 ("absolute","fix","Return the magnitude of a signed temperature offset.","magnitude","x","abs(x)",-8,8),
 ("initial","fix","Return the first initial of a name, handling empty input.","initial","x[0]","x[:1]","",""),
 ("cap","fix","Cap the retry delay at 30 seconds.","delay","max(x, 30)","min(x, 30)",48,30),
 ("slug","multi","Normalize labels by stripping spaces and lowercasing. Make the display use the normalized label.","label","x.lower()","x.strip().lower()"," A ","a"),
 ("even-test","test","Add a regression test for an even negative integer.","even","x % 2 == 1","x % 2 == 0",-4,True),
 ("lookup","nav","Which file defines the maintenance interval function?","interval","","x + 1",2,3),
 ("discount","demo",DEMO_TASK,"discounted","","",0,0),
 ("prefix","fix","Strip one leading hash from a tag while preserving any following hash.","tag","x.lstrip('#')","x.removeprefix('#')","##ok","#ok"),
 ("roundup","fix","Round an item count up to full packs of ten.","packs","x // 10","(x + 9) // 10",11,2),
 ("join","multi","Normalize a postal code to uppercase without spaces and make the display use it.","postal","x.upper()","x.replace(' ', '').upper()","ab 12","AB12"),
 ("empty-test","test","Add a test covering an empty count.","empty","x is None","x == 0",0,True),
 ("location","nav","Which file implements the inventory reserve function?","reserve","","max(0, x - 2)",5,3),
]
HELD = {"roundup","join","empty-test","location"}


def setup(repo, case):
    key, kind, task, fn, bad, good, inp, out = case
    if kind == "demo":
        shutil.copytree(ROOT/"demo", repo, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        return Script(), None
    name = f"inventory_{fn}.py"
    source = f"def {fn}(x):\n    return {good if kind in ('test','nav') else bad}\n"
    (repo/name).write_text(source)
    tests = f"import unittest\nfrom {name[:-3]} import {fn}\n\nclass Checks(unittest.TestCase):\n"
    assertion = f"        self.assertEqual({fn}({inp!r}), {out!r})\n"
    tests += "    def test_current(self):\n" + ("        self.assertTrue(callable("+fn+"))\n" if kind=="test" else assertion)
    (repo/"test_domain.py").write_text(tests)
    edits = [dict(path=name, old="return "+bad, new="return "+good)]
    steps = [action("search",query=fn),action("read",path=name,start=1,end=30)]
    if kind == "nav":
        return Script(steps+[action("answer",text=name)]), name
    if kind == "multi":
        (repo/"display.py").write_text(f"from {name[:-3]} import {fn}\n\ndef display(x):\n    return str(x)\n")
        edits.append(dict(path="display.py",old="return str(x)",new=f"return {fn}(x)"))
        steps.append(action("read",path="display.py",start=1,end=20))
    steps.append(action("read",path="test_domain.py",start=1,end=80))
    if kind == "test":
        edits = [dict(path="test_domain.py",old=tests.rstrip(),new=tests.rstrip()+"\n\n    def test_boundary(self):\n"+assertion.rstrip())]
    return Script(steps+[action("propose",edits=edits,test="test_domain.py")]), name


def oracle(ws, case, name, state):
    key, kind, _, fn, bad, good, inp, out = case
    if kind == "nav":
        return name in state.get("answer","") and not state["applied"]
    if not state["passed"]:
        return False
    if kind == "demo":
        code = ("from decimal import Decimal as D; from pricing import discounted as f; "
                "assert f(D('49.900'),0).as_tuple()==D('49.900').as_tuple(); "
                "assert f(D('10'),100)==0")
        if "test_zero" not in ws.data("test_pricing.py").decode() and not any(p["path"]=="test_pricing.py" for p in state["applied"]):
            return False
    elif kind == "test":
        # A new test must catch a known incorrect implementation. Use a temporary mutant.
        if not any(p["path"]=="test_domain.py" for p in state["applied"]):
            return False
        p = ws.path(name)
        original = p.read_bytes()
        try:
            p.write_bytes(original.replace(good.encode(), bad.encode()))
            mutated = run_tests(ws)
            return mutated["exit"]==1 and "FAIL:" in mutated["output"]
        finally:
            p.write_bytes(original)
    else:
        code = f"from {name[:-3]} import {fn}; assert {fn}({inp!r}) == {out!r}"
        if kind=="multi":
            code += f"; from display import display; assert display({inp!r}) == {out!r}"
    extra = {"absolute":(-12,12), "initial":("Ravi","R"), "cap":(3,3),
             "slug":("  Mix ED ","mix ed"), "prefix":("ok","ok"),
             "roundup":(20,2), "join":(" a b ","AB")}
    if key in extra:
        other, expected = extra[key]
        code += f"; assert {fn}({other!r}) == {expected!r}"
        if kind == "multi":
            code += f"; assert display({other!r}) == {expected!r}"
    return run_tests(ws,probe=code)["exit"] == 0


def run(case, variant, trial, profile, savedir):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)/"repo"
        repo.mkdir()
        script,name = setup(repo,case)
        for args in (["init","-q"],["add","."],["-c","user.name=Fixture","-c","user.email=a@example.invalid","commit","-qm","fixture"]):
            subprocess.run(["git","-C",str(repo),*args],check=True,capture_output=True,
                           env={**os.environ, "GIT_AUTHOR_DATE":"2026-01-01T00:00:00Z",
                                "GIT_COMMITTER_DATE":"2026-01-01T00:00:00Z"})
        ws = Workspace(repo)
        tree = subprocess.check_output(["git","-C",str(repo),"write-tree"],text=True).strip()
        model = script if profile=="fixture" else Endpoint(profile)
        started = time.perf_counter()
        statefile = Path(tmp)/"session.json"
        try:
            s = engage(repo,statefile,case[2],model,lambda _:True,compact=variant=="optimized",
                       navigation=case[1]=="nav",show=lambda _:None)
            ok = oracle(ws,case,name,s)
        except (ValueError, OSError, KeyError) as exc:
            s = json.loads(statefile.read_text()) if statefile.exists() else {}
            s["reason"] = str(exc)
            ok = False
        elapsed = time.perf_counter()-started
        prefix = f"{case[0]}-{variant}-{trial}"
        if savedir:
            (savedir/(prefix+".json")).write_text(json.dumps(s))
        events = [e for e in s.get("trace",[]) if e["event"]=="model"]
        reads = [json.dumps(e["action"]["args"],sort_keys=True) for e in events if (e.get("action") or {}).get("name")=="read"]
        tests = s.get("tests",[])
        return dict(task=case[0],held=case[0] in HELD,trial=trial,variant=variant,tree=tree,passed=ok,
                    seconds=round(elapsed,4),tools=len(events),repairs=max(0,s.get("requests",0)-1),
                    repeated_reads=len(reads)-len(set(reads)),test_seconds=round(sum(t["seconds"] for t in tests),4),
                    test_runs=len(tests),timed_out=any(t["exit"]==124 for t in tests),reason=s.get("reason"),
                    input_tokens=sum(e["usage"]["prompt_tokens"] for e in events) if events and all("prompt_tokens" in e["usage"] for e in events) else None,
                    output_tokens=sum(e["usage"]["completion_tokens"] for e in events) if events and all("completion_tokens" in e["usage"] for e in events) else None)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--variant",choices=["baseline","optimized","paired"],default="paired")
    p.add_argument("--trials",type=int,default=3)
    p.add_argument("--profile",choices=["fixture","local","remote"],default="fixture")
    p.add_argument("--split",choices=["dev","all","held"],default="all")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--traces",type=Path)
    a=p.parse_args()
    if a.traces:
        a.traces.mkdir(parents=True,exist_ok=True)
    rows=[]
    for i in range(a.trials):
        for case in CASES:
            if a.split=="dev" and case[0] in HELD or a.split=="held" and case[0] not in HELD:
                continue
            variants=["baseline","optimized"] if a.variant=="paired" else [a.variant]
            if i%2: variants.reverse()
            for v in variants:
                rows.append(run(case,v,i+1,a.profile,a.traces))
    summary = {}
    for variant in sorted({r["variant"] for r in rows}):
        group = [r for r in rows if r["variant"] == variant]
        successes = [r for r in group if r["passed"]]
        measured = successes and all(r["input_tokens"] is not None and r["output_tokens"] is not None for r in group)
        in_total = sum(r["input_tokens"] for r in group) if measured else None
        out_total = sum(r["output_tokens"] for r in group) if measured else None
        cost = None
        if measured and a.profile == "remote" and all(os.getenv(k) for k in ("CODEAGENT_INPUT_USD_PER_M", "CODEAGENT_OUTPUT_USD_PER_M")):
            cost = (in_total * float(os.environ["CODEAGENT_INPUT_USD_PER_M"])
                    + out_total * float(os.environ["CODEAGENT_OUTPUT_USD_PER_M"])) / 1_000_000
        summary[variant] = dict(passed=len(successes), attempts=len(group),
                held_out_passes=sum(r["held"] for r in successes),
                median_verified_seconds=statistics.median(r["seconds"] for r in successes) if successes else None,
                timeouts=sum(r["timed_out"] for r in group),
                tokens_per_success=(in_total + out_total)/len(successes) if measured else None,
                estimated_remote_usd=cost)
        print(variant, summary[variant])
    a.output.write_text(json.dumps(dict(profile=a.profile,platform=platform.platform(),python=platform.python_version(),
                                        model=(Script().model if a.profile=="fixture" else Endpoint(a.profile).model),
                                        revision=os.getenv("CODEAGENT_MODEL_REVISION"), peak_model_memory_bytes=None,
                                        summary=summary, rows=rows),indent=2))
