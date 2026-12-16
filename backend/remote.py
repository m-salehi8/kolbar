"""Only the trusted launcher or local CLI supplies an internal repository."""

import re
from pathlib import Path
from . import git as g
from .domain import Stop, need, uid

HTTPS = r"https://[a-zA-Z0-9][a-zA-Z0-9.-]*(?::[0-9]{1,5})?/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\.git"


def register(value):
    if isinstance(value, str) and value.startswith("https://"):
        need(re.fullmatch(HTTPS, value), "INVALID_REMOTE")
        return value
    need(value and "://" not in str(value), "INVALID_REMOTE")
    path = Path(value).absolute()
    need(
        path.is_dir()
        and path.resolve() == path
        and g.git(path, "rev-parse", "--is-bare-repository") == "true"
        and g.git(path, "rev-parse", "--show-object-format") == "sha1"
        and g.git(path, "rev-parse", "--is-shallow-repository") == "false"
        and not (path / "objects/info/alternates").exists()
        and not list((path / "objects/pack").glob("*.promisor")),
        "UNSUPPORTED_REPO",
    )
    return str(path)


def options(value):
    if not value.startswith("https://"):
        need(Path(value).resolve() == Path(value), "UNSAFE_PATH")
        return {}
    need(re.fullmatch(HTTPS, value), "INVALID_REMOTE")
    return dict(internal_https=True)


def observe(repo, value, target):
    tracking = "refs/kolbar/internal"
    observed = "refs/kolbar/fetch/" + uid()
    old = g.managed_ref(repo, tracking)
    try:
        t = g.fetch(repo, value, target, observed, **options(value))
    except Stop as exc:
        if exc.code != "GIT_FAILED":
            raise
        raise Stop("OFFLINE") from None
    try:
        need(
            t
            and re.fullmatch("[0-9a-f]{40}", t)
            and g.git(repo, "rev-parse", "--is-shallow-repository") == "false",
            "UNSUPPORTED_REPO",
        )
        need(not old or g.ancestor(repo, old, t), "HISTORY_REWRITE")
        g.git(repo, "update-ref", tracking, t, old or g.ZERO)
        return t
    finally:
        if t:
            g.git(repo, "update-ref", "-d", observed, t)


def head(repo, value, branch):
    try:
        line = g.git(repo, "ls-remote", "--refs", value, branch, **options(value))
    except Stop as e:
        if e.code == "GIT_FAILED":
            raise Stop("OFFLINE") from None
        raise
    return line.split()[0] if line else None


def create(repo, value, branch, tip):
    need(re.fullmatch("refs/heads/review/(?:kolbar|db)-[a-f0-9]{32}", branch), "INVALID_REMOTE")
    g.git(
        repo,
        "push",
        "--no-follow-tags",
        "--force-with-lease=" + branch + ":",
        value,
        tip + ":" + branch,
        **options(value)
    )
