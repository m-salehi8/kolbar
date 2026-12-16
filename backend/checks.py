"""Run only a fixed Django profile in an explicitly provisioned offline container."""

import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
import sys
from .domain import Stop, need, sha
from .git import git

STEPS = [
    ("check",),
    ("makemigrations", "--check", "--dry-run"),
    ("migrate", "--plan"),
    ("test",),
]


def profile(home):
    path = home / "checks.json"
    need(path.is_file(), "PROFILE_MISSING")
    data = path.read_bytes()
    try:
        p = json.loads(data)
        if "venv" in p:
            env = Path(p["venv"])
            need(
                env.is_absolute()
                and env.resolve() == env
                and (env / "bin/python").is_file(),
                "PROFILE_INVALID",
            )
            need(
                env != Path(sys.prefix) and not env.is_relative_to(home),
                "PROFILE_INVALID",
            )
        else:
            need(re.fullmatch("sha256:[a-f0-9]{64}", p["image"]), "PROFILE_INVALID")
        need(
            re.fullmatch(r"[a-zA-Z_]\w*(\.[a-zA-Z_]\w*)*", p["settings"])
            and p["database"] == "sqlite-memory",
            "PROFILE_INVALID",
        )
    except (KeyError, TypeError, ValueError):
        raise Stop("PROFILE_INVALID") from None
    return p, sha(data)


def isolated(root, p, step):
    if "venv" in p:
        tool = shutil.which("bwrap")
        need(tool and sys.platform == "linux", "ISOLATION_UNAVAILABLE")
        cmd = [
            tool,
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--ro-bind",
            "/usr",
            "/usr",
            "--symlink",
            "usr/lib",
            "/lib",
            "--symlink",
            "usr/lib64",
            "/lib64",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--ro-bind",
            p["venv"],
            "/env",
            "--ro-bind",
            str(root),
            "/src",
            "--chdir",
            "/src",
            "--setenv",
            "DJANGO_SETTINGS_MODULE",
            p["settings"],
            "--setenv",
            "PYTHONDONTWRITEBYTECODE",
            "1",
            "/env/bin/python",
            "-c",
            RUNNER,
            *step,
        ]
    else:
        docker = shutil.which("docker")
        need(docker, "ISOLATION_UNAVAILABLE")
        # An immutable, locally provisioned image supplies Python and project dependencies.
        cmd = [
            docker,
            "run",
            "--rm",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--user=65534:65534",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=768m",
            "--cpus=1",
            "--pids-limit=64",
            "--tmpfs=/tmp:size=128m",
            "--mount",
            f"type=bind,src={root},dst=/src,readonly",
            "-w",
            "/src",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "DJANGO_SETTINGS_MODULE=" + p["settings"],
            "--entrypoint",
            "python",
            p["image"],
            "-c",
            RUNNER,
            *step,
        ]
    try:
        with tempfile.TemporaryFile() as out:
            result = subprocess.run(
                cmd, stdout=out, stderr=subprocess.STDOUT, timeout=180
            )
            need(out.tell() < 4 << 20, "TOO_LARGE")
            out.seek(0)
            output = out.read()
            need(not output.startswith(b"bwrap:"), "ISOLATION_UNAVAILABLE")
            return result.returncode, output
    except subprocess.TimeoutExpired:
        raise Stop("TIMEOUT") from None


RUNNER = """
import sys
if sys.platform=='linux':
    import resource
    for key,limit in [(resource.RLIMIT_CPU,120),(resource.RLIMIT_AS,1024**3),(resource.RLIMIT_FSIZE,32<<20),(resource.RLIMIT_NPROC,128)]:
        old=resource.getrlimit(key)[1]
        cap=min(old,limit) if old>=0 else limit
        resource.setrlimit(key,(cap,cap))
from django.conf import settings
db=settings.DATABASES
if set(db)!={'default'} or db['default']['ENGINE']!='django.db.backends.sqlite3' or db['default']['NAME']!=':memory:' or db['default'].get('TEST',{}).get('NAME') not in (None,':memory:'):
    sys.exit(78)
from django.core.management import execute_from_command_line
execute_from_command_line(['manage.py',*sys.argv[1:]])
"""


def execute(service, r, profile_data, results):
    with tempfile.TemporaryDirectory(dir=service.home) as tmp:
        root = Path(tmp) / "source"
        commit = git(
            service.repo,
            "commit-tree",
            r["M"],
            "-p",
            r["T"],
            "-p",
            r["R"],
            "-m",
            "local check",
        )
        git(service.repo, "worktree", "add", "--detach", root, commit)
        try:
            need(
                git(root, "write-tree") == r["M"] and (root / "manage.py").is_file(),
                "PROFILE_INVALID",
            )
            for step in STEPS:
                start = time.monotonic()
                code, out = isolated(root, profile_data, step)
                entry = dict(
                    step=step[0], code=code, seconds=round(time.monotonic() - start, 3)
                )
                results.append(entry)
                if code == 78:
                    raise Stop("DATABASE_BLOCKED")
                need(code != 125, "ISOLATION_UNAVAILABLE")
                need(code == 0, "CHECKS_FAILED", step[0])
                if step[0] == "test":
                    need(
                        re.search(rb"Ran [1-9]\d* tests? in ", out)
                        and b"skipped=" not in out,
                        "NO_TESTS",
                    )
                if step[0] == "migrate":
                    entry["plan"] = out[:16384].decode(errors="replace")
        finally:
            git(service.repo, "worktree", "remove", root)
