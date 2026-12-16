"""One-way transfers between existing, trusted local Git checkouts."""
import re
from pathlib import Path

from . import git as g
from .domain import need, now, uid


def checkout(path, target=None):
    need(path.is_absolute() and path.resolve() == path and path.is_dir(), "UNSAFE_PATH")
    need(
        Path(g.git(path, "rev-parse", "--show-toplevel")).resolve() == path
        and g.git(path, "rev-parse", "--show-object-format") == "sha1"
        and g.git(path, "rev-parse", "--is-shallow-repository") == "false",
        "UNSUPPORTED_REPO",
    )
    branch = g.git(path, "symbolic-ref", "-q", "HEAD", ok=(0, 1))
    need(branch.startswith("refs/heads/") and (not target or branch == target), "WRONG_BRANCH")
    tip = g.ref(path, "HEAD")
    need(tip, "BASE_MISSING")
    return branch, tip


def configure(app, role, source, pairing=""):
    path = Path(source)
    branch, tip = checkout(path)
    need(not app.home.is_relative_to(path) and not path.is_relative_to(app.home), "UNSAFE_PATH")
    if role == "internal":
        project, channel, base = uid(), uid(), tip
    else:
        match = re.fullmatch(r"kolbar-local1:([a-f0-9]{32}):([a-f0-9]{32}):([a-f0-9]{40}):([^:]+)", pairing)
        need(match and role == "laptop", "INVALID_SETUP")
        project, channel, base, name = match.groups()
        need(branch[11:] == name, "WRONG_BRANCH")
        need(g.ref(path, base + "^{commit}") == base and g.ancestor(path, base, tip), "BASE_MISSING")
    return dict(source=str(path), target=branch, project_id=project, channel_id=channel,
                cursor=base, initial=base, pairing=f"kolbar-local1:{project}:{channel}:{base}:{branch[11:]}")


def head(app):
    return checkout(Path(app.s["source"]), app.s["target"])[1]


def history(app, offset=0):
    need(type(offset) is int and 0 <= offset <= 10000000, "INVALID")
    path, tip, cursor = app.s["source"], head(app), app.s["cursor"]
    need(g.ancestor(path, cursor, tip), "HISTORY_REWRITE")
    raw = g.run(path, "log", "--topo-order", "-z", "--format=%H%x00%aI%x00%an%x00%s",
                f"--skip={offset}", "-51", tip, "--")[1].decode(errors="replace").split("\0")[:-1]
    pending = set(g.git(path, "rev-list", g.span(cursor, tip)).splitlines())
    exported = set(g.git(path, "rev-list", g.span(app.s["initial"], cursor)).splitlines())
    rows = []
    for i in range(0, min(len(raw), 200), 4):
        oid, date, author, title = raw[i:i+4]
        rows.append(dict(oid=oid, date=date, author=author, title=title,
                         exported=oid in exported, pending=oid in pending, selectable=oid in pending and g.ancestor(path, cursor, oid)))
    return dict(rows=rows, more=len(raw)>200, offset=offset, head=tip, count=len(pending))


def selected(app, oid):
    path, tip = app.s["source"], head(app)
    need(re.fullmatch("[a-f0-9]{40}", oid) and g.ref(path, oid+"^{commit}") == oid
         and g.ancestor(path, oid, tip), "TARGET_MOVED")
    return path, tip


def inspect_commit(app, oid, restore=False):
    path, tip = selected(app, oid)
    base = tip if restore else g.ref(path, oid + "^1")
    return dict(oid=oid, head=tip, restore=restore, diff=g.diff(path, base, oid),
                description=g.git(path, "show", "-s", "--format=fuller", oid))


def endpoints(app, oid):
    app.role("laptop")
    path, _ = selected(app, oid)
    base = app.s["cursor"]
    need(oid != base and g.ancestor(path, base, oid), "OUT_OF_ORDER")
    need(not any(p["state"] == "Prepared" for p in app.s["packages"].values()), "RECOVERY")
    need(g.fetch(app.repo, path, oid, "refs/kolbar/source/" + oid) == oid, "BAD_TIP")
    g.scan(app.repo, base, oid)
    return dict(**app.pair(), kind="task", target=app.s["target"], base=base, tip=oid, task_id="direct")


def clean(app, expected):
    path = Path(app.s["source"])
    need(head(app) == expected, "TARGET_MOVED")
    gitdir = Path(g.git(path, "rev-parse", "--absolute-git-dir"))
    need(not any((gitdir / name).exists() for name in (
        "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer", "BISECT_LOG"
    )), "BUSY")
    need(not g.run(path, "status", "--porcelain=v1", "-z", "-uall")[1], "DIRTY")
    return path


def advance(app, expected, tip):
    path = clean(app, expected)
    need(g.ancestor(path, expected, tip), "HISTORY_REWRITE")
    g.git(path, "merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", tip)
    need(head(app) == tip, "TARGET_MOVED")


def rollback(app, oid, expected, approved=False):
    app.role("laptop")
    need(approved is True, "APPROVAL")
    path, tip = selected(app, oid)
    need(tip != oid and tip == expected, "TARGET_MOVED")
    clean(app, expected)
    tree = g.ref(path, oid+"^{tree}")
    need(tree != g.ref(path, tip+"^{tree}"), "UP_TO_DATE")
    new = g.git(path, "commit-tree", tree, "-p", tip, "-m", "Restore tree of " + oid)
    advance(app, expected, new)
    app.save("restore-" + oid)
    return dict(restored=new)


def review(app, pid):
    app.role("internal")
    r = app.s["reviews"].get(pid)
    need(r, "UNKNOWN_PACKAGE")
    current = head(app)
    base, tip = r["B"], r["S"]
    path = app.s["source"]
    if g.ref(path, tip + "^{commit}") and g.ancestor(path, tip, current):
        state = "AlreadyIncluded"
        if g.ancestor(path, app.s["cursor"], tip):
            app.s["cursor"] = tip
    elif current == base:
        state = "Previewed"
    else:
        state = "Diverged"
    r.update(T=current, state=state)
    app.s["packages"][pid]["state"] = state
    app.save("review")
    return dict(**r, diff=g.diff(app.repo, base, tip),
                commits=g.git(app.repo, "log", "--format=%H %s", g.span(base, tip)))


def apply_package(app, pid, expected, approved=False):
    need(approved is True, "APPROVAL")
    r = review(app, pid)
    if r["state"] == "AlreadyIncluded":
        return r
    need(r["state"] == "Previewed" and expected == r["B"], "TARGET_MOVED")
    path = clean(app, expected)
    tip = r["S"]
    need(g.fetch(path, app.repo, tip, "refs/kolbar/import/" + pid) == tip, "BAD_TIP")
    advance(app, expected, tip)
    app.s["cursor"] = tip
    app.s["reviews"][pid]["applied"] = now()
    app.save("apply")
    return review(app, pid)
