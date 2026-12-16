import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from pathlib import Path

from .domain import LEGACY_NAME, LEGACY_REF, ZERO, Stop, filename, inspect_bytes, need

GIT = shutil.which("git")
ENV = {
    k: os.environ[k]
    for k in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "COMSPEC")
    if k in os.environ
}
ENV.update(
    GIT_CONFIG_GLOBAL=os.devnull,
    GIT_CONFIG_NOSYSTEM="1",
    GIT_TERMINAL_PROMPT="0",
    GIT_ALLOW_PROTOCOL="file",
    GIT_NO_REPLACE_OBJECTS="1",
    GIT_ATTR_NOSYSTEM="1",
    GIT_AUTHOR_NAME="kolbar",
    GIT_COMMITTER_NAME="kolbar",
    GIT_AUTHOR_EMAIL="local@invalid",
    GIT_COMMITTER_EMAIL="local@invalid",
    LC_ALL="C",
)


def run(repo, *args, ok=(0,), data=None, limit=16 << 20, internal_https=False):
    need(GIT, "GIT_MISSING")
    cmd = [
        GIT,
        "-C",
        str(repo),
        "-c",
        "core.hooksPath=" + os.devnull,
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.autocrlf=false",
        "-c",
        "gc.auto=0",
        "-c",
        "fetch.fsckObjects=true",
        "-c",
        "protocol.ext.allow=never",
        "-c",
        "core.quotePath=false",
        *map(str, args),
    ]
    env = ENV
    if internal_https:
        need(args[0] in ("fetch", "ls-remote", "push"), "INVALID_REMOTE")
        env = {**ENV, "GIT_ALLOW_PROTOCOL": "https", "GCM_INTERACTIVE": "never"}
        cmd[3:3] = [
            "-c",
            "http.followRedirects=false",
            "-c",
            "http.sslVerify=true",
            "-c",
            "credential.useHttpPath=true",
            "-c",
            "credential.helper=manager",
        ]
    try:
        with tempfile.TemporaryFile() as out:
            p = subprocess.run(
                cmd,
                input=data or b"",
                stdout=out,
                stderr=subprocess.DEVNULL,
                env=env,
                timeout=90,
            )
            need(p.returncode in ok, "GIT_FAILED", args[0])
            need(out.tell() <= limit, "TOO_LARGE")
            out.seek(0)
            return p.returncode, out.read()
    except subprocess.TimeoutExpired:
        raise Stop("TIMEOUT") from None


def git(repo, *args, **kwargs):
    return run(repo, *args, **kwargs)[1].decode("utf8", "replace").strip()


def init(repo):
    repo.mkdir()
    git(repo, "init", "--bare", "--template=", "--object-format=sha1", "-b", "unused")


def probe(home):
    need(shutil.disk_usage(home).free > 1 << 29, "DISK")
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        repo = Path(tmp) / "probe"
        init(repo)
        tree = git(repo, "mktree")
        head = git(repo, "commit-tree", tree, "-m", "probe")
        need(
            git(repo, "merge-tree", "--write-tree", head, head) == tree,
            "UNSUPPORTED_REPO",
        )
        return git(repo, "--version")


def ref(repo, name):
    return git(repo, "rev-parse", "--verify", "--quiet", name, ok=(0, 1)) or None


def ancestor(repo, a, b):
    return run(repo, "merge-base", "--is-ancestor", a, b, ok=(0, 1))[0] == 0


def fetch(repo, source, branch, dest, **options):
    git(
        repo,
        "fetch",
        "--no-tags",
        "--no-write-fetch-head",
        "--no-recurse-submodules",
        "--",
        source,
        branch + ":" + dest,
        **options,
    )
    return ref(repo, dest)


def scan_tree(repo, tree, seen):
    names = {}
    blobs = []
    total = 0
    records = run(repo, "ls-tree", "-rtzl", tree)[1]
    for record in records.split(b"\0")[:-1]:
        attr, raw = record.split(b"\t", 1)
        mode, kind, oid, size = attr.decode().split()
        try:
            path = raw.decode()
        except UnicodeError:
            raise Stop("WINDOWS_PATH") from None
        filename(path)
        key = unicodedata.normalize("NFC", path).casefold()
        need(key not in names, "NAME_COLLISION", path)
        names[key] = path
        if kind == "tree":
            continue
        need(mode in ("100644", "100755") and kind == "blob", "UNSUPPORTED_REPO", path)
        if oid not in seen:
            size = int(size)
            need(size <= 16 << 20, "TOO_LARGE", path)
            if blobs and (total + size > 16 << 20 or len(blobs) >= 4096):
                scan_blobs(repo, blobs)
                blobs, total = [], 0
            blobs.append((oid, size))
            total += size
            seen.add(oid)
    if blobs:
        scan_blobs(repo, blobs)


def scan_blobs(repo, blobs):
    """Bound a batch and inspect each binary blob independently, including embedded newlines."""
    request = "".join(oid + "\n" for oid, _ in blobs).encode()
    data = run(repo, "cat-file", "--batch", data=request, limit=17 << 20)[1]
    pos = 0
    for oid, size in blobs:
        header = f"{oid} blob {size}\n".encode()
        need(data.startswith(header, pos), "BAD_OBJECT")
        pos += len(header)
        need(data[pos+size:pos+size+1] == b"\n", "BAD_OBJECT")
        inspect_bytes(data[pos:pos+size])
        pos += size + 1
    need(pos == len(data), "BAD_OBJECT")


def span(base, tip):
    return base + ".." + tip if base else tip


def scan(repo, base, tip):
    need(git(repo, "cat-file", "-t", tip) == "commit", "NOT_COMMIT")
    if base:
        need(ancestor(repo, base, tip), "HISTORY_REWRITE")
    objects = git(
        repo, "rev-list", "--objects", "--no-object-names", span(base, tip)
    ).splitlines()
    need(len(objects) <= 200000, "TOO_LARGE")
    if objects:
        sizes = git(
            repo,
            "cat-file",
            "--batch-check=%(objectsize)",
            data=("\n".join(objects) + "\n").encode(),
        )
        need(sum(map(int, sizes.splitlines())) <= 2 << 30, "TOO_LARGE")
    commits = git(repo, "rev-list", "--max-count=5001", span(base, tip)).splitlines()
    need(len(commits) <= 5000, "TOO_LARGE")
    seen = set()
    for commit in commits:
        inspect_bytes(run(repo, "cat-file", "commit", commit)[1])
        scan_tree(repo, commit, seen)


def managed_ref(repo, name):
    """Seed the renamed ref once without deleting the old installation's ref."""
    current = ref(repo, name)
    if current is None:
        old = ref(repo, name.replace("refs/kolbar/", LEGACY_REF, 1))
        if old:
            git(repo, "update-ref", name, old, ZERO)
            return old
    return current


def xref(m):
    return "refs/heads/kolbar/x-" + m["package_id"]


def bundle(repo, m, path):
    x = xref(m)
    git(repo, "update-ref", x, m["tip"], ZERO)
    try:
        git(repo, "bundle", "create", "--version=2", path, span(m["base"], x))
        git(repo, "bundle", "verify", path)
    finally:
        git(repo, "update-ref", "-d", x, m["tip"])


def quarantine(source, repo, m, path):
    init(repo)
    base, tip, x = m["base"], m["tip"], xref(m)
    if base:
        need(ref(source, base + "^{commit}") == base, "BASE_MISSING")
        fetch(repo, source, base, "refs/kolbar/base")
    with path.open("rb") as f:
        need(f.readline(128) == b"# v2 git bundle\n", "BUNDLE_HEADER")
        line = f.readline(65536)
        while line.startswith(b"-"):
            dep = line[1:41].decode("ascii", "replace")
            need(
                base
                and re.fullmatch("[0-9a-f]{40}", dep)
                and ref(repo, dep + "^{commit}") == dep
                and ancestor(repo, dep, base),
                "BASE_MISSING",
            )
            line = f.readline(65536)
        previous = f"refs/heads/{LEGACY_NAME.lower()}/x-{m['package_id']}"
        if line == f"{tip} {previous}\n".encode():
            x = previous
        need(
            line == f"{tip} {x}\n".encode() and f.readline(2) == b"\n", "UNEXPECTED_REF"
        )
        need(f.read(4) == b"PACK", "BUNDLE_HEADER")
        f.read(4)
        need(int.from_bytes(f.read(4), "big") <= 200000, "TOO_LARGE")
    git(repo, "bundle", "verify", path)
    incoming = "refs/kolbar/incoming/" + m["package_id"]
    need(fetch(repo, path, x, incoming) == tip, "BAD_TIP")
    need(
        not git(repo, "fsck", "--strict", "--no-reflogs", "--unreachable", tip),
        "EXTRA_OBJECT",
    )
    scan(repo, base, tip)


def diff(repo, a, b):
    revisions = [a, b] if a else [git(repo, "mktree"), b]
    args = ["diff", "--no-ext-diff", "--no-textconv", "-M"]
    changes = (
        run(repo, *args, "--name-status", "-z", *revisions, "--")[1]
        .decode()
        .split("\0")[:-1]
    )
    patch = run(repo, *args, "--stat", "--patch", *revisions, "--")[1]
    risks = [
        p
        for p in changes
        if re.search(
            r"migration|settings|models|requirements|lock|workflow|\.ci|Docker|pyproject|\.sh|package.json",
            p,
            re.I,
        )
    ]
    risks += re.findall(r"(?m)^.*mode 100755.*$", patch.decode(errors="replace"))
    return dict(
        files=changes,
        risks=risks,
        patch=patch[:300000].decode(errors="replace"),
        truncated=len(patch) > 300000,
    )


def merge(repo, t, r):
    code, out = run(repo, "merge-tree", "--write-tree", "-z", t, r, ok=(0, 1))
    tree, *entries = out.split(b"\0")
    if not code:
        scan_tree(repo, tree.decode(), set())
        return tree.decode(), {}
    conflicts = {}
    for entry in entries:
        if not entry:
            break
        attr, path = entry.split(b"\t", 1)
        _, oid, stage = attr.decode().split()
        data = run(repo, "cat-file", "blob", oid)[1]
        conflicts.setdefault(path.decode(), {})[stage] = data[:32768].decode(
            errors="replace"
        )
    return None, conflicts
