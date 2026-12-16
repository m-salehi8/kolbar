"""Offline installation into a new environment beside this file."""

from pathlib import Path
import os
import shutil
import subprocess
import sys
import venv

root = Path(__file__).resolve().parent
if sys.version_info[:2] != (3, 14) or not shutil.which("git"):
    raise SystemExit("Requires CPython 3.14 x64 and Git with merge-tree --write-tree")
target = root / ".venv"
marker = target / ".installing"
if target.exists() and not marker.is_file():
    raise SystemExit(
        "Use a new extraction directory or launch the existing installation."
    )
target.mkdir(exist_ok=True)
marker.touch()
venv.create(target, with_pip=True)
python = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
subprocess.run(
    [
        python,
        "-m",
        "pip",
        "--isolated",
        "install",
        "--no-index",
        "--disable-pip-version-check",
        "--find-links",
        root / "packaging/wheels",
        "-r",
        root / "requirements.txt",
    ],
    check=True,
)
subprocess.run([python, "-m", "pip", "check"], check=True)
subprocess.run(
    [
        python,
        "-c",
        "from backend.git import probe; import tempfile; print(probe(tempfile.gettempdir()))",
    ],
    cwd=root,
    check=True,
)
marker.unlink()
