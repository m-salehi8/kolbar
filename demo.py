"""Build an isolated lab. Never inspect existing repositories."""

import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from backend.git import git
from backend.service import Kolbar


def prepare(root):
    remote = root / "remote.git"
    peer = root / "peer"
    git(root, "init", "--bare", "-b", "trunk", remote)
    git(root, "init", "-b", "trunk", peer)
    (peer / "hello.py").write_text("print('kolbar')\n")
    git(peer, "add", "hello.py")
    git(peer, "commit", "-m", "Initial demo")
    git(peer, "push", remote, "HEAD:trunk")
    target = "refs/heads/trunk"
    state = Kolbar(root / "internal").call(
        "setup", role="internal", target=target, remote=str(remote)
    )
    Kolbar(root / "laptop").call(
        "setup", role="laptop", target=target,
        project_id=state["project_id"], channel_id=state["channel_id"],
    )


def prepare_direct(root):
    """Exercise the actual transfer once so the next range is 05 through 09."""
    source, destination = root / "source", root / "company"
    laptop, company = Kolbar(root / "laptop"), Kolbar(root / "internal")
    git(root, "init", "-b", "main", source)
    for i, title in enumerate((
        "شروع پروژه", "ثبت سفارش", "محاسبه مبلغ", "نمایش فاکتور",
        "افزودن تخفیف", "محاسبه مالیات", "ثبت هزینه ارسال", "جمع نهایی", "گزارش فروش",
    ), 1):
        with (source / "features.txt").open("a", encoding="utf-8") as f:
            f.write(f"{i:02} · {title}\n")
        git(source, "add", "features.txt")
        git(source, "commit", "-m", f"{i:02} · {title}")
        if i == 1:
            git(root, "clone", source, destination)
            state = company.call("connect", role="internal", source=str(destination))
            laptop.call("connect", role="laptop", source=str(source), pairing=state["pairing"])
        if i == 4:
            tip = git(source, "rev-parse", "HEAD")
            preview = laptop.call("preview", oid=tip)
            pack = laptop.call("export", oid=tip, token=preview["token"], approved=True)
            review = company.call("receive", path=laptop.home / pack["file"],
                                  expected=pack["sha256"], approved=True)
            company.call("apply_package", pid=review["id"], expected=review["T"], approved=True)


def demo_ports():
    with socket.socket() as internal, socket.socket() as laptop:
        for sock, port in ((internal, 8787), (laptop, 8788)):
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                sock.bind(("127.0.0.1", 0))
        return str(internal.getsockname()[1]), str(laptop.getsockname()[1])


def main(legacy=False):
    root = Path(tempfile.mkdtemp(prefix="kolbar-")).resolve()
    print("Local lab (retained for recovery):", root, flush=True)
    if legacy:
        prepare(root)
    else:
        print("Direct demo | Preparing laptop 09 and company 04...", flush=True)
        prepare_direct(root)
    internal, laptop = demo_ports()
    print(f"1. Publisher (Laptop) = {laptop} | 2. Receiver (Company) = {internal} | Ctrl+C to stop", flush=True)
    jobs = []
    try:
        for role, port in [("laptop", laptop), ("internal", internal)]:
            args = [
                sys.executable,
                "-m",
                "backend.server",
                "--home",
                str(root / role),
                "--port",
                port,
            ]
            jobs.append(subprocess.Popen(args, cwd=Path(__file__).resolve().parent))
        while all(job.poll() is None for job in jobs):
            time.sleep(0.3)
        if any(job.returncode for job in jobs):
            raise SystemExit("Demo stopped. Check the server error above.")
    except KeyboardInterrupt:
        pass
    finally:
        for job in jobs:
            if job.poll() is None:
                job.terminate()
            job.wait()


if __name__ == "__main__":
    main()
