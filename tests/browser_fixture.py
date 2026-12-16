import sys
from pathlib import Path
from backend.git import git
from tests.test_core import edit

root = Path(sys.argv[1])
if sys.argv[-1] == "advance":
    edit(root / "peer", "colleague.txt")
    git(root / "peer", "push", root / "remote.git", "HEAD:trunk")
elif len(sys.argv) > 2:
    edit(root / "laptop/task-T42", "نمونه.html", b"<strong>literal markup</strong>")
else:
    git(root, "init", "--bare", "-b", "trunk", "remote.git")
    git(root, "init", "-b", "trunk", "peer")
    edit(root / "peer")
    git(root / "peer", "push", root / "remote.git", "HEAD:trunk")
