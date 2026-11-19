"""Replay a real, pinned source module in a disposable Git repository."""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path
import shutil
import subprocess
import tempfile

from codeagent.agent import engage
from codeagent.trial import trial
from codeagent.models import Endpoint, Script, action
from codeagent.receipt import receipt as make_receipt
from codeagent.runner import run_tests
from codeagent.workspace import Workspace

HERE = Path(__file__).resolve().parent
SOURCE = "voice_agent/booking/store.py"
REVISION = "8cd882b8ec89b20ade0267f1064c07ae97d03393"
SOURCE_HASH = "1fb75262e43b68ef2779bd69e068ac79f8a4f7f3fe0a5e825edeff0e491e6727"
REQUEST = ("Make saving a booking retry-safe by provider booking UID. A duplicate delivery must return "
           "the original database ID and reference, even when six workers deliver at once. "
           "Preserve the first payload and cancellation state. Unrelated integrity errors must still surface.")
CONTRACT = HERE / "booking_contract.py"


def replay():
    anchor = "        ref_code = _new_ref_code(conn)"
    # Scripted wrong attempt passes the smoke suite and fails the operator contract.
    first = """        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT id, ref_code FROM bookings WHERE cal_booking_uid = ?", (cal_booking_uid,)
        ).fetchone()
        if existing:
            return {"id": existing["id"], "ref_code": ""}
""" + anchor
    def edit(old, new):
        return action("propose", edits=[dict(path=SOURCE, old=old, new=new)], test="test_booking_smoke.py")
    return Script([action("search", query="def save_booking"), action("read", path=SOURCE, start=135, end=190),
                   edit(anchor,first), action("read",path=SOURCE,start=145,end=190),
                   edit('"ref_code": ""', '"ref_code": existing["ref_code"]')])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout", type=Path, help="Local Ai-Calling-Agent repository at the pinned revision")
    parser.add_argument("--profile", choices=["fixture","local"], default="fixture")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trial", action="store_true", help="Use disposable trial with baseline failure localization")
    args = parser.parse_args()
    data = (args.checkout / SOURCE).read_bytes().replace(b"\r\n", b"\n").rstrip(b"\n") + b"\n"
    if hashlib.sha256(data).hexdigest() != SOURCE_HASH:
        raise SystemExit("Unexpected store.py. Check out " + REVISION)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)/"repo"
        dest = root/SOURCE
        dest.parent.mkdir(parents=True)
        dest.write_bytes(data)
        for mod, contents in {"config":"BOOKINGS_DB_PATH = ''", "clock":"", "__init__":"",
                "logging_config":"def mask_email(value): return 'test'\ndef mask_phone(value): return 'test'"}.items():
            (root/"voice_agent"/(mod+".py")).write_text(contents)
        (dest.parent/"__init__.py").touch()
        shutil.copy(HERE/"test_booking_smoke.py", root)
        for command in (["init","-q"],["add","."],["-c","user.name=Pilot","-c","user.email=pilot@example.invalid","commit","-qm","pilot"]):
            subprocess.run(["git","-C",str(root),*command],check=True)
        ws = Workspace(root)
        before = run_tests(ws,acceptance=CONTRACT.read_bytes())
        if before["exit"] != 1 or "UNIQUE constraint failed" not in before["output"]:
            raise RuntimeError("Unable to reproduce replay failure: "+before["output"])
        model = replay() if args.profile == "fixture" else Endpoint("local")
        file = Path(tmp)/"session.json"
        receipt = dict(source_revision=REVISION, source_sha256=SOURCE_HASH, profile=args.profile,
                       model=model.model, before=before, synthetic_records=True)
        start = time.perf_counter()
        try:
            if args.trial:
                patchfile = Path(tmp)/"candidate.patch"
                state = trial(root,file,REQUEST,model,lambda _:True,CONTRACT,patchfile)
                receipt["exported_patch"] = patchfile.read_text() if patchfile.exists() else None
            else:
                state = engage(root,file,REQUEST,model,lambda _:True,acceptance=CONTRACT)
        except (ValueError, OSError, KeyError) as exc:
            state = json.loads(file.read_text()) if file.exists() else {}
            state.update(passed=False,reason=str(exc))
        receipt.update(passed=state.get("passed",False), reason=state.get("reason"),
                       calls=state.get("calls"), checks=state.get("tests",[]),
                       usage=[e["usage"] for e in state.get("trace",[]) if e["event"]=="model"],
                       final_diff=subprocess.check_output(["git","-C",str(root),"diff"],text=True))
        if "trace" in state:
            receipt["review_summary"] = make_receipt(state)
        receipt["elapsed_seconds"] = round(time.perf_counter() - start, 3)
        receipt["tool_format"] = os.getenv("CODEAGENT_TOOL_FORMAT", "native") if args.profile != "fixture" else "script"
        receipt["actions"] = [e["action"]["name"] if isinstance(e.get("action"),dict) else None
                              for e in state.get("trace",[]) if e["event"]=="model"]
        args.output.write_text(json.dumps(receipt,indent=2)+"\n")
        return 0 if receipt["passed"] else 1


if __name__=="__main__":
    raise SystemExit(main())
