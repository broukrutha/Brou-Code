"""Launch BrouCode on loopback. Run from this checkout with Python 3.11+."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import tempfile
import threading
import uuid
import webbrowser

from codeagent.models import Endpoint
from codeagent.trial import trial

ROOT = Path(__file__).resolve().parent / "studio"
LOCK = threading.Condition()
JOBS = {}
CHAT_SLOT = threading.BoundedSemaphore(1)


def execute(job_id, task, repo, suite):
    job = JOBS[job_id]
    def show(message):
        with LOCK:
            job["log"] = (job["log"] + str(message) + "\n")[-60000:]
    def approve(question):
        show(question)
        with LOCK:
            job.update(waiting=True, decision=None)
            LOCK.wait_for(lambda: job["decision"] is not None, timeout=600)
            job["waiting"] = False
            return job["decision"] is True
    result = dict(id=job_id, title=task[:65], brief=task, mode="Local model", status="Stopped", checks=[], diff="")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            record, patch = Path(tmp)/"session.json", Path(tmp)/"verified.patch"
            try:
                state = trial(repo, record, task, Endpoint("local"), approve, suite, patch, show=show)
                result.update(status="Verified" if state.get("patch_exported") else "Stopped",
                              summary=state.get("reason","Finished"), checks=state.get("tests",[]))
                if patch.is_file():
                    result["diff"] = patch.read_text(encoding="utf-8")
            finally:
                if record.is_file():
                    from codeagent.receipt import receipt
                    result["receipt"] = receipt(json.loads(record.read_text()))
    except Exception as exc:
        result["summary"] = str(exc)
    with LOCK:
        job.update(result=result, waiting=False)


class Handler(BaseHTTPRequestHandler):
    def send(self, code, data, kind="application/json"):
        if kind=="application/json":
            data=json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.valid_host():
            return self.send(403,{})
        path=self.path.partition("?")[0]
        if path=="/api/status":
            with LOCK:
                return self.send(200,dict(local=True,active=next((k for k,v in JOBS.items() if not v["result"]),None)))
        if path.startswith("/api/job/"):
            with LOCK:
                job=JOBS.get(path.split("/")[-1])
                return self.send(200 if job else 404,job or {"error":"Unknown trial"})
        files={"index.html":"text/html; charset=utf-8","studio.css":"text/css","studio.js":"text/javascript",
               "sculpture.js":"text/javascript","starter.js":"text/javascript","examples.json":"application/json; charset=utf-8","skills.json":"application/json; charset=utf-8",
               "copilot.js":"text/javascript","inference-worker.js":"text/javascript","motion.css":"text/css"}
        name=path[1:] or "index.html"
        if name not in files:
            return self.send(404,{})
        self.send(200,(ROOT/name).read_bytes(),files[name])

    def do_POST(self):
        origin=f"http://127.0.0.1:{self.server.server_port}"
        if not self.valid_host() or self.headers.get("Origin")!=origin or self.headers.get_content_type()!="application/json":
            return self.send(403,{"error":"Use the local workspace tab"})
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=24000:
                raise ValueError("Invalid request size")
            data=json.loads(self.rfile.read(length))
            if self.path == "/api/chat":
                messages = data["messages"]
                if not isinstance(messages, list) or not 1 <= len(messages) <= 48:
                    raise ValueError("Invalid conversation")
                for index, message in enumerate(messages):
                    roles = {"system", "user"} if index == 0 else {"user", "assistant"}
                    if (not isinstance(message, dict) or set(message) != {"role", "content"}
                            or message["role"] not in roles or not isinstance(message["content"], str)
                            or not 0 < len(message["content"]) <= 16000):
                        raise ValueError("Invalid conversation turn")
                if messages[-1]["role"] != "user":
                    raise ValueError("Expected a user request")
                if not CHAT_SLOT.acquire(blocking=False):
                    return self.send(429, {"error": "A local response is still running."})
                try:
                    endpoint = Endpoint("local")
                    response = endpoint.request("/chat/completions", dict(model=endpoint.model,
                        messages=messages, temperature=0.15, max_tokens=768))
                    answer = response["choices"][0]["message"]["content"]
                    if not isinstance(answer, str) or not answer.strip():
                        raise ValueError("Empty answer")
                except (OSError, ValueError, IndexError, KeyError, TypeError):
                    return self.send(502, {"error": "Local model could not answer. Check the configured checkpoint, server and context size."})
                finally:
                    CHAT_SLOT.release()
                return self.send(200, {"answer": answer})
            with LOCK:
                if self.path=="/api/start":
                    task=data["brief"].strip()
                    repo,suite=Path(data["repo"]).expanduser(),Path(data["suite"]).expanduser()
                    if not task or not repo.is_absolute() or not repo.is_dir() or not suite.is_absolute() or not suite.is_file():
                        raise ValueError("Supply a brief and existing absolute repository and suite paths")
                    if any(not j["result"] for j in JOBS.values()):
                        raise ValueError("Finish the current trial first")
                    for key in list(JOBS)[:-9]: del JOBS[key]
                    key=uuid.uuid4().hex
                    JOBS[key]=dict(result=None,log="",waiting=False,decision=None)
                    threading.Thread(target=execute,args=(key,task,repo,suite),daemon=True).start()
                    return self.send(202,{"id":key})
                if self.path=="/api/decision":
                    job=JOBS[data["id"]]
                    if not job["waiting"] or job["decision"] is not None or type(data["allow"]) is not bool:
                        raise ValueError("No pending decision")
                    job["decision"]=data["allow"]
                    LOCK.notify_all()
                    return self.send(200,{"ok":True})
        except (ValueError,KeyError,TypeError,AttributeError) as exc:
            return self.send(400,{"error":str(exc)})
        self.send(404,{})


if __name__=="__main__":
    os.environ.setdefault("CODEAGENT_TOOL_FORMAT","json")
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        url=f"http://127.0.0.1:{server.server_port}"
        print("BrouCode is ready at",url,flush=True)
        webbrowser.open(url)
        server.serve_forever()
