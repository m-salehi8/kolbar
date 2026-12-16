import json
import os
import re
import sqlite3
import tempfile
from contextlib import contextmanager, closing
from pathlib import Path

from . import git as g, remote as adapter, direct
from .domain import Phase, Stop, TASK, UP, ZERO, decode, encode, need, now, sha, uid
from .transport import copy, digest, publish_file, seal, unpack
from .domain import LIMIT


@contextmanager
def locked(home):
    with (home / "lock").open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt

                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Stop("BUSY") from None
        yield


class Kolbar:
    def __init__(self, home):
        self.home = Path(home).absolute()
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        need(
            self.home.resolve() == self.home and not (self.home / ".git").exists(),
            "UNSAFE_PATH",
        )
        self.repo = self.home / "managed.git"

    def call(self, action, **params):
        actions = dict(
            recover_export=self.recover_export,
            setup=self.setup,
            connect=self.connect,
            history=lambda **kw: direct.history(self, **kw),
            inspect_commit=lambda **kw: direct.inspect_commit(self, **kw),
            rollback=lambda **kw: direct.rollback(self, **kw),
            apply_package=lambda **kw: direct.apply_package(self, **kw),
            status=self.status,
            task=self.task,
            preview=self.preview,
            export=self.export,
            receive=self.receive,
            confirm=self.confirm,
            review=self.review,
        )
        from .workflow import operations

        actions.update(operations(self))
        need(action in actions, "UNKNOWN_ACTION")
        with locked(self.home), closing(
            sqlite3.connect(self.home / "state.db")
        ) as self.db:
            self.db.execute(
                "create table if not exists channel (id integer primary key check(id=1), body text)"
            )
            row = self.db.execute("select body from channel").fetchone()
            self.s = json.loads(row[0]) if row else {}
            need(self.s or action in ("setup", "connect", "status"), "SETUP")
            if self.s:
                if self.s.get("source"):
                    need(action in ("status", "history", "inspect_commit", "rollback", "apply_package",
                                    "preview", "export", "recover_export", "receive", "review"), "ROLE")
                else:
                    need(action not in ("history", "inspect_commit", "rollback", "apply_package"), "ROLE")
                need(
                    self.repo.resolve() == self.repo and self.repo.is_dir(),
                    "UNSAFE_PATH",
                )
                for task in self.s["tasks"].values():
                    path = Path(task["path"])
                    need(
                        path.resolve() == path and path.parent == self.home,
                        "UNSAFE_PATH",
                    )
                if self.s["remote"] and not self.s["remote"].startswith("https://"):
                    remote = Path(self.s["remote"])
                    need(remote.resolve() == remote, "UNSAFE_PATH")
            try:
                return actions[action](**params)
            except Stop as e:
                if self.s:
                    self.event(action, e.code)
                raise

    def event(self, action, result):
        self.db.execute(
            "create table if not exists events (at text, action text, result text)"
        )
        self.db.execute("insert into events values (?,?,?)", (now(), action, result))
        self.db.commit()

    def save(self, step):
        self.db.execute(
            "insert or replace into channel values (1,?)", (json.dumps(self.s),)
        )
        self.event(step, "OK")

    def role(self, value):
        need(self.s["role"] == value, "ROLE")

    def connect(self, role, source, pairing=""):
        config = direct.configure(self, role, source, pairing)
        return self._setup(role, config["target"], local=config)

    def setup(self, role, target, remote=None, project_id=None, channel_id=None):
        return self._setup(role, target, remote, project_id, channel_id)

    def _setup(self, role, target, remote=None, project_id=None, channel_id=None, local=None):
        need(not self.s and not self.repo.exists(), "ALREADY_CONFIGURED")
        need(
            all(
                p.name in {"state.db", "jobs.db", "lock", "checks.json"}
                for p in self.home.iterdir()
            ),
            "NOT_EMPTY",
        )
        version = g.probe(self.home)
        need(
            role in ("internal", "laptop")
            and target.startswith("refs/heads/")
            and len(target) <= 180
            and not target.startswith(("refs/heads/review/kolbar-", "refs/heads/review/db-")),
            "INVALID_SETUP",
        )
        g.git(self.home, "check-ref-format", target)
        if local:
            project_id, channel_id = local["project_id"], local["channel_id"]
        elif role == "internal":
            remote = adapter.register(remote)
            if not remote.startswith("https://"):
                need(not self.home.is_relative_to(remote), "UNSAFE_PATH")
            project_id, channel_id = uid(), uid()
        else:
            need(
                not remote
                and all(
                    re.fullmatch("[a-f0-9]{32}", v or "")
                    for v in (project_id, channel_id)
                )
                and project_id != channel_id,
                "INVALID_SETUP",
            )
        with tempfile.TemporaryDirectory(dir=self.home) as tmp:
            repo = Path(tmp) / "managed"
            g.init(repo)
            t = None
            if remote:
                t = adapter.observe(repo, remote, target)
                g.scan_tree(repo, t, set())
            repo.rename(self.repo)
        self.s = dict(
            role=role,
            target=target,
            project_id=project_id,
            channel_id=channel_id,
            git=version,
            remote=remote,
            A=None,
            L=None,
            T=t,
            observed=now(),
            pending=None,
            tasks={},
            packages={},
            reviews={},
            intent=None,
        )
        if local:
            self.s.update(local)
        self.save("setup")
        return self.status()

    def recover_export(self, pid):
        record = self.s["packages"].get(pid)
        need(
            record and record.get("token") and record["state"] == "Prepared", "RECOVERY"
        )
        return self.finish_export(record)

    def status(self):
        if not self.s:
            return {}
        events = self.db.execute(
            "select * from events order by rowid desc limit 50"
        ).fetchall()
        return {**self.s, "events": events}

    def fresh(self):
        self.role("internal")
        t = adapter.observe(self.repo, self.s["remote"], self.s["target"])
        self.s.update(T=t, observed=now())
        self.save("fetch")
        return t

    def task(self, task_id):
        self.role("laptop")
        need(re.fullmatch(TASK, task_id) and self.s["L"], "INVALID_TASK")
        path = self.home / ("task-" + task_id)
        tasks = self.s["tasks"]
        if task_id not in tasks:
            need(
                not path.exists()
                and task_id.casefold() not in {i.casefold() for i in tasks},
                "FILE_EXISTS",
            )
            tasks[task_id] = dict(B=self.s["L"], path=str(path), ready=False)
            self.save("task-intent")
        record = tasks[task_id]
        branch = "task/" + task_id
        if not record["ready"]:
            if not path.exists():
                existing = g.ref(self.repo, "refs/heads/" + branch)
                if existing:
                    need(existing == record["B"], "RECOVERY")
                    g.git(self.repo, "worktree", "add", path, branch)
                else:
                    g.git(self.repo, "worktree", "add", "-b", branch, path, record["B"])
            need(
                g.ref(path, "HEAD") == record["B"]
                and g.git(path, "branch", "--show-current") == branch,
                "RECOVERY",
            )
            record["ready"] = True
            self.save("task")
        return record

    def pair(self):
        return {k: self.s[k] for k in ("project_id", "channel_id")}

    def endpoints(self, task_id=None, oid=None):
        if self.s.get("source"):
            return direct.endpoints(self, oid)
        need(oid is None, "INVALID")
        if self.s["role"] == "internal":
            need(not task_id and not self.s["pending"], "AWAITING_RECEIPT")
            base, tip = self.s["A"], self.fresh()
            need(base != tip, "UP_TO_DATE")
            kind = "sync" if base else "bootstrap"
        else:
            task = self.s["tasks"].get(task_id)
            need(task and task["ready"], "INVALID_TASK")
            path = task["path"]
            need(
                g.git(path, "branch", "--show-current") == "task/" + task_id,
                "WRONG_BRANCH",
            )
            dirty = g.run(path, "status", "--porcelain=v1", "-z", "-uall")[1]
            need(
                not dirty,
                "DIRTY",
                dirty[:2048].decode(errors="replace").replace("\0", "\n"),
            )
            kind, base, tip = "task", task["B"], g.ref(path, "HEAD")
            need(
                g.ref(self.repo, base + "^{tree}") != g.ref(self.repo, tip + "^{tree}"),
                "EMPTY_TASK",
            )
        g.scan(self.repo, base, tip)
        return dict(
            **self.pair(),
            kind=kind,
            target=self.s["target"],
            base=base,
            tip=tip,
            task_id=task_id
        )

    def preview(self, task_id=None, oid=None):
        spec = self.endpoints(task_id, oid)
        a, b = spec["base"], spec["tip"]
        return dict(
            **spec,
            token=sha(encode(spec)),
            diff=g.diff(self.repo, a, b),
            commits=g.git(self.repo, "log", "--format=%H %s", g.span(a, b))
        )

    def export(self, token, approved=False, task_id=None, oid=None):
        need(approved is True, "APPROVAL")
        for record in self.s["packages"].values():
            if record.get("token") == token:
                return self.finish_export(record)
        spec = self.endpoints(task_id, oid)
        need(token == sha(encode(spec)), "TARGET_MOVED")
        m = dict(
            **spec, version=1, object_format="sha1", package_id=uid(), created_utc=now()
        )
        with tempfile.TemporaryDirectory(dir=self.home) as tmp:
            payload, pack = Path(tmp) / "bundle", Path(tmp) / "pack"
            g.bundle(self.repo, m, payload)
            g.quarantine(self.repo, Path(tmp) / "check", m, payload)
            mh = seal(pack, m, payload)
            name = m["package_id"] + ".devpack"
            record = dict(
                m=m,
                mh=mh,
                sha256=digest(pack),
                size=pack.stat().st_size,
                file=name,
                token=token,
                state="Prepared",
            )
            staged = self.home / (name + ".part")
            pack.rename(staged)
            self.s["packages"][m["package_id"]] = record
            if spec["kind"] != "task":
                self.s["pending"] = m["package_id"]
            self.save("export-intent")
            return self.finish_export(record)

    def finish_export(self, record):
        path = self.home / record["file"]
        staged = path.with_suffix(".devpack.part")
        if record["state"] == "Prepared":
            publish_file(staged, path)
            record["state"] = (
                "Exported" if record["m"]["kind"] == "task" else "AwaitingReceipt"
            )
            if self.s.get("source"):
                need(record["m"]["base"] == self.s["cursor"], "OUT_OF_ORDER")
                self.s["cursor"] = record["m"]["tip"]
            self.save("export")
            staged.unlink()
        need(path.is_file() and digest(path) == record["sha256"], "RECOVERY")
        return record

    def receive(self, path, expected, approved=False):
        need(approved is True, "APPROVAL")
        with tempfile.TemporaryDirectory(dir=self.home) as tmp:
            pack, payload, q = (Path(tmp) / n for n in ("pack", "bundle", "quarantine"))
            with open(path, "rb") as f:
                _, fingerprint = copy(f, pack, LIMIT + 70000)
            need(fingerprint == expected, "BAD_DIGEST")
            m, mh = unpack(pack, payload)
            need(
                all(m[k] == v for k, v in self.pair().items())
                and m["target"] == self.s["target"],
                "WRONG_CHANNEL",
            )
            pid, base, tip = m["package_id"], m["base"], m["tip"]
            task = m["kind"] == "task"
            if self.s.get("source"):
                need(task and m["task_id"] == "direct" and base != tip, "WRONG_CHANNEL")
            self.role("internal" if task else "laptop")
            old = self.s["packages"].get(pid)
            if old:
                need(old["mh"] == mh and old["sha256"] == fingerprint, "ID_REUSED")
                if old["state"] == "ReceiptReady":
                    return self.receipt(old)
                if pid in self.s["reviews"] and self.s["reviews"][pid].get("state"):
                    if self.s.get("source"):
                        return self.review(pid)
                    return self.s["reviews"][pid]
            if task:
                for key, r in self.s["reviews"].items():
                    if (r["B"], r["S"]) == (base, tip):
                        return self.review(key) if self.s.get("source") else r
                if self.s.get("source"):
                    t = direct.head(self)
                    path = self.s["source"]
                    need(g.ref(path, base + "^{commit}") == base, "OUT_OF_ORDER")
                    need(g.ancestor(path, base, t) and g.ancestor(path, self.s["initial"], base),
                         "OUT_OF_ORDER")
                    g.fetch(self.repo, path, base, "refs/kolbar/base/" + base)
                else:
                    t = self.fresh()
                need(g.ref(self.repo, base + "^{commit}") == base, "BASE_MISSING")
                if not self.s.get("source"):
                    need(g.ancestor(self.repo, base, t), "HISTORY_REWRITE")
            else:
                need(self.s["intent"] in (None, pid), "RECOVERY")
                need(
                    base == self.s["L"] and base != tip,
                    "OUT_OF_ORDER",
                    self.s["L"] or "bootstrap",
                )
            g.quarantine(self.repo, q, m, payload)
            if task and not self.s.get("source"):
                need(
                    g.ref(q, base + "^{tree}") != g.ref(q, tip + "^{tree}"),
                    "EMPTY_TASK",
                )
            record = old or dict(
                m=m,
                mh=mh,
                sha256=fingerprint,
                state="Verified",
                at=now(),
                size=pack.stat().st_size,
            )
            self.s["packages"][pid] = record
            if not task:
                self.s["intent"] = pid
            self.save("receive-intent")
            publish_file(pack, self.home / (pid + ".incoming"))
            # Repack through upload-pack, never copy the quarantine object directory.
            dest = "refs/kolbar/accepted/" + pid
            need(g.fetch(self.repo, q, tip, dest) == tip, "BAD_TIP")
            if task:
                self.s["reviews"][pid] = dict(
                    id=pid, B=base, S=tip, R=tip, pr="Unknown"
                )
                return self.review(pid)
            actual = g.managed_ref(self.repo, UP)
            if actual != tip:
                need(actual == base, "RECOVERY")
                g.git(self.repo, "update-ref", UP, tip, base or ZERO)
            need(g.ref(self.repo, UP) == tip, "RECOVERY")
            self.s.update(L=tip, intent=None)
            return self.receipt(record)

    def receipt(self, record):
        m = record["m"]
        data = encode(
            dict(
                version=1,
                kind="receipt",
                **self.pair(),
                package_id=m["package_id"],
                manifest_sha256=record["mh"],
                applied_tip=m["tip"],
                applied_utc=record["at"]
            )
        )
        decode(data, "receipt")
        name = m["package_id"] + ".receipt.json"
        with tempfile.TemporaryDirectory(dir=self.home) as tmp:
            path = Path(tmp) / "receipt"
            path.write_bytes(data)
            publish_file(path, self.home / name)
        record.update(state="ReceiptReady", file=name, receipt_sha256=sha(data))
        self.save("receipt")
        return record

    def confirm(self, path, expected, approved=False):
        self.role("internal")
        with open(path, "rb") as f:
            raw = f.read(16385)
        need(approved is True and sha(raw) == expected, "BAD_DIGEST")
        r = decode(raw, "receipt")
        pid = r["package_id"]
        p = self.s["packages"].get(pid)
        need(
            p
            and all(r[k] == v for k, v in self.pair().items())
            and r["manifest_sha256"] == p["mh"]
            and r["applied_tip"] == p["m"]["tip"],
            "RECEIPT_MISMATCH",
        )
        if p["state"] == "Confirmed":
            need(p["receipt_sha256"] == expected, "RECEIPT_MISMATCH")
            return p
        need(
            pid == self.s["pending"]
            and self.s["A"] == p["m"]["base"]
            and p["state"] == "AwaitingReceipt",
            "RECEIPT_MISMATCH",
        )
        self.s.update(A=r["applied_tip"], pending=None)
        p.update(state="Confirmed", receipt_sha256=expected)
        self.save("confirm")
        return p

    def review(self, pid):
        if self.s.get("source"):
            return direct.review(self, pid)
        self.role("internal")
        r = self.s["reviews"].get(pid)
        need(r, "UNKNOWN_PACKAGE")
        t, b, s, h = self.fresh(), r["B"], r["S"], r["R"]
        need(g.ancestor(self.repo, b, t), "HISTORY_REWRITE")
        tree, conflicts = g.merge(self.repo, t, h)
        if (r.get("T"), r.get("M")) != (t, tree):
            if r.get("published"):
                r["stale"] = True
            r.update(
                T=t,
                M=tree,
                state=Phase.REVIEW if tree else Phase.CONFLICT,
                approval=None,
                checks=None,
            )
        if g.ancestor(self.repo, s, t):
            r["state"] = Phase.PRESENT
        self.save("review")
        return dict(
            **r,
            conflicts=conflicts,
            task=g.diff(self.repo, b, s),
            internal=g.diff(self.repo, b, t),
            effect=g.diff(self.repo, t, tree) if tree else None
        )
