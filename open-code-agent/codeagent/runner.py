import os
import re
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid

JAVA_IMAGE = "docker.io/library/eclipse-temurin:21-jdk"
IMAGE = "docker.io/library/python:3.11-alpine"


def run_tests(ws, target=None, *, probe=None):
    """Execute only in an isolated copy. The caller owns the optional acceptance probe."""
    java = target == "TestMain.java"
    if target and not java and ("/" in target or not target.startswith("test_") or not target.endswith(".py")):
        raise ValueError("Expected a test_*.py filename")
    cmd = ["python3", "-I", "-B", "-m", "unittest", "discover", "-s", ".", "-p", target or "test*.py"]
    if java:
        cmd = ["sh", "-ec", "mkdir -p /tmp/classes && find . -name '*.java' -print0 | "
               "xargs -0 java -m jdk.compiler/com.sun.tools.javac.Main -proc:none -d /tmp/classes && java -ea -cp /tmp/classes TestMain"]
    if probe is not None:
        cmd = ["python3", "-B", "-c", probe]
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        for name in ws.names:
            dest = Path(tmp) / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(ws.data(name))
        container = None
        if shutil.which("podman"):
            container = "codeagent-" + uuid.uuid4().hex
            argv = ["podman", "run", "--name", container, "--rm", "--pull=never", "--network=none",
                    "--read-only", "--cap-drop=all", "--security-opt=no-new-privileges",
                    "--pids-limit=64", "--memory=384m", "--cpus=1", "--tmpfs=/tmp:size=32m",
                    "-v", f"{tmp}:/work:ro,Z", "-w", "/work", (JAVA_IMAGE if java else IMAGE), *cmd]
        elif sys.platform.startswith("linux") and shutil.which("bwrap"):
            java_mounts = []
            if java:
                java_dirs = list(Path("/etc").glob("java-*-openjdk"))
                for d in java_dirs:
                    java_mounts.extend(["--ro-bind", str(d), str(d)])
                java_mounts.extend(["--ro-bind", "/etc/alternatives", "/etc/alternatives",
                                    "--setenv", "JAVA_TOOL_OPTIONS", "-Xmx128m -XX:ActiveProcessorCount=1"])
            argv = ["unshare", "--user", "--map-root-user", "--net", "bwrap", "--die-with-parent",
                    "--new-session", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--cap-drop", "ALL",
                    "--clearenv", "--setenv", "PATH", "/usr/bin", "--ro-bind", "/usr", "/usr",
                    "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
                    "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--ro-bind", tmp, "/work", "--chdir", "/work", *java_mounts,
                    "/usr/bin/prlimit", *( [] if java else ["--as=402653184"] ), "--cpu=20", "--nproc=64", "--fsize=4194304",
                    "--", *cmd]
        else:
            raise ValueError("Start Podman and pull " + IMAGE)
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             start_new_session=os.name == "posix", stdin=subprocess.DEVNULL)
        tail = bytearray()
        def drain():
            while block := p.stdout.read(4096):
                tail.extend(block)
                del tail[:-8192]
        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            code = p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            code = 124
        finally:
            if p.poll() is None:
                if os.name == "posix":
                    os.killpg(p.pid, signal.SIGKILL)
                else:
                    p.kill()
                p.wait()
                if container:
                    subprocess.run(["podman", "rm", "-f", container], capture_output=True, timeout=10)
            reader.join(2)
            p.stdout.close()
        output = tail.decode(errors="replace")
        if probe is None and not java and code == 0 and not re.search(r"^Ran [1-9][0-9]* tests? in ", output, re.MULTILINE):
            code = 2
        return dict(command=cmd, exit=code, output=output, seconds=round(time.perf_counter()-start, 4))
