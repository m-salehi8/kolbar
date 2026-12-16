"""Build an isolated lab. Never inspect existing repositories."""

import subprocess
import sys
import tempfile
from pathlib import Path
from backend.git import git

if __name__ == "__main__":
    root = Path(tempfile.mkdtemp(prefix="devbridge-"))
    remote = root / "remote.git"
    peer = root / "peer"
    git(root, "init", "--bare", "-b", "trunk", remote)
    git(root, "init", "-b", "trunk", peer)
    (peer / "hello.py").write_text("print('DevBridge')\n")
    git(peer, "add", "hello.py")
    git(peer, "commit", "-m", "Initial demo")
    git(peer, "push", remote, "HEAD:trunk")
    print("Local lab (retained for recovery):", root, flush=True)
    jobs = []
    try:
        for role, port in [("internal", "8787"), ("laptop", "8788")]:
            args = [
                sys.executable,
                "-m",
                "backend.server",
                "--home",
                str(root / role),
                "--port",
                port,
            ]
            if role == "internal":
                args += ["--remote", str(remote)]
            jobs.append(subprocess.Popen(args))
        for job in jobs:
            job.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for job in jobs:
            if job.poll() is None:
                job.terminate()
            job.wait()
