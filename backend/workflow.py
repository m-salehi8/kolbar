import re
from functools import partial
from pathlib import Path

from . import checks, git as g, remote
from .domain import Phase, Stop, encode, inspect_bytes, need, now, sha


def review_record(app, pid):
    app.role("internal")
    r = app.s["reviews"].get(pid)
    need(r, "UNKNOWN_PACKAGE")
    return r


def binding(app, r, profile_hash):
    return sha(
        encode(
            [
                r["id"],
                app.s["packages"][r["id"]]["mh"],
                r["T"],
                r["R"],
                r["M"],
                "policy-1",
                profile_hash,
            ]
        )
    )


def check_target(app, r):
    if app.fresh() != r["T"]:
        r.update(state=Phase.STALE, approval=None)
        app.save("stale")
        raise Stop("TARGET_MOVED")


def check(app, pid, tree, trusted=False):
    r = review_record(app, pid)
    need(
        trusted is True
        and tree
        and tree == r["M"]
        and r["state"] in (Phase.REVIEW, Phase.PASSED, Phase.FAILED),
        "REVIEW_REQUIRED",
    )
    check_target(app, r)
    r.update(checks=[], state=Phase.FAILED, approval=None, reason=None, reviewed=now())
    app.save("check-start")
    try:
        p, h = checks.profile(app.home)
        checks.execute(app, r, p, r["checks"])
        r.update(state=Phase.PASSED, binding=binding(app, r, h))
    except Stop as e:
        r.update(reason=e.code)
        raise
    finally:
        app.save("checks")
    return r


def approve(app, pid, token, approved=False):
    r = review_record(app, pid)
    need(
        approved is True
        and r["state"] == Phase.PASSED
        and token == r["binding"] == binding(app, r, checks.profile(app.home)[1]),
        "CHECKS_REQUIRED",
    )
    check_target(app, r)
    r.update(state=Phase.APPROVED, approval=token, approved_at=now(), actor="local")
    app.save("approve")
    return r


def remote_head(app, branch):
    return remote.head(app.repo, app.s["remote"], branch)


def publish(app, pid, token):
    r = review_record(app, pid)
    branch = "refs/heads/review/kolbar-" + pid
    if r.get("branch") == "refs/heads/review/db-" + pid:
        branch = r["branch"]
    need(
        token
        and token == r.get("approval")
        and r["state"] in (Phase.APPROVED, Phase.PUSHING, Phase.SENT),
        "APPROVAL",
    )
    if r["state"] == Phase.APPROVED:
        check_target(app, r)
    head = remote_head(app, branch)
    need(head in (None, r["R"]), "REVIEW_EXISTS")
    if not head:
        need(r["state"] != Phase.SENT, "REVIEW_REMOVED")
        need(token == binding(app, r, checks.profile(app.home)[1]), "CHECKS_REQUIRED")
        if r["state"] == Phase.PUSHING:
            check_target(app, r)
        r.update(state=Phase.PUSHING, branch=branch)
        app.save("push-intent")
        remote.create(app.repo, app.s["remote"], branch, r["R"])
        need(remote_head(app, branch) == r["R"], "PUSH_UNKNOWN")
    r.update(state=Phase.SENT, branch=branch, published=r["R"])
    app.save("published")
    return r


def pr(app, pid, number, status):
    r = review_record(app, pid)
    need(
        r.get("published") == r["R"]
        and type(number) is int
        and number > 0
        and status in ("Open", "Closed", "Merged")
        and r.get("number", number) == number,
        "INVALID_PR",
    )
    if status == "Open":
        need(remote_head(app, r["branch"]) == r["R"], "REVIEW_REMOVED")
    u = app.fresh()
    r.update(
        pr=status,
        number=number,
        source="manual",
        U=u,
        recorded=now(),
        stale=u != r["T"],
    )
    app.save("pr")
    return r


def resolve(app, pid, finish=False):
    r = review_record(app, pid)
    need(r["state"] == Phase.CONFLICT, "NO_CONFLICT")
    check_target(app, r)
    path = app.home / ("resolve-" + pid + "-" + r["T"][:10])
    if not finish:
        if not path.exists():
            r.update(work=str(path))
            app.save("resolve-intent")
            g.git(app.repo, "worktree", "add", "--detach", path, r["T"])
            g.run(path, "merge", "--no-commit", "--no-ff", r["S"], ok=(1,))
        return dict(path=str(path))
    need(path.is_dir() and not g.git(path, "status", "--porcelain"), "DIRTY")
    h = g.ref(path, "HEAD")
    need(
        g.git(path, "show", "-s", "--format=%P", h) == r["T"] + " " + r["S"],
        "BAD_PARENTS",
    )
    g.scan(app.repo, r["T"], h)
    r.update(R=h, M=None, T=None)
    return app.review(pid)


def patch_preview(app, path, task_id):
    app.role("laptop")
    task = app.s["tasks"].get(task_id)
    need(task and task["B"] == app.s["L"], "INVALID_TASK")
    root = Path(task["path"])
    need(
        g.ref(root, "HEAD") == task["B"]
        and not g.git(root, "status", "--porcelain", "--ignored"),
        "DIRTY",
    )
    with open(path, "rb") as f:
        data = f.read((2 << 20) + 1)
    need(0 < len(data) <= 2 << 20, "TOO_LARGE")
    inspect_bytes(data)
    g.git(root, "apply", "--check", "--index", data=data)
    import tempfile

    with tempfile.TemporaryDirectory(dir=app.home) as tmp:
        trial = Path(tmp) / "trial"
        g.git(app.repo, "worktree", "add", "--detach", trial, task["B"])
        try:
            g.git(trial, "apply", "--index", data=data)
            tree = g.git(trial, "write-tree")
            g.scan_tree(app.repo, tree, set())
            diff = g.diff(app.repo, task["B"], tree)
        finally:
            # Disposable worktree created here exclusively for this preview.
            g.git(app.repo, "worktree", "remove", "--force", trial)
    token = sha(encode([task_id, task["B"], tree, sha(data)]))
    stored = app.home / (token + ".patch")
    if not stored.exists():
        with stored.open("xb") as f:
            f.write(data)
    return dict(token=token, diff=diff, raw=data.decode(errors="replace"), tree=tree)


def stage(app, task_id, token, approved=False):
    need(approved is True and re.fullmatch("[a-f0-9]{64}", token), "APPROVAL")
    path = app.home / (token + ".patch")
    preview = patch_preview(app, path, task_id)
    need(token == preview["token"], "BAD_DIGEST")
    root = app.s["tasks"][task_id]["path"]
    app.s["patch_intent"] = dict(token=token, task=task_id, tree=preview["tree"])
    app.save("patch-intent")
    g.git(root, "apply", "--index", data=path.read_bytes())
    need(g.git(root, "write-tree") == preview["tree"], "RECOVERY")
    app.s["patch_intent"] = None
    app.save("stage")
    return dict(path=root)


def operations(app):
    return {
        fn.__name__: partial(fn, app)
        for fn in (check, approve, publish, pr, resolve, patch_preview, stage)
    }
