import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from backend.domain import LEGACY_NAME, LEGACY_REF, UP, Stop, encode, sha
from backend.git import git, ref, run
from backend.service import Kolbar, locked
from backend.transport import digest


def edit(repo, name="a", data=b"base\n"):
    (repo / name).write_bytes(data)
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "change " + name)
    return ref(repo, "HEAD")


class Pair(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.origin = self.root / "remote.git"
        self.peer = self.root / "peer"
        git(self.root, "init", "--bare", "-b", "trunk", self.origin)
        git(self.root, "init", "-b", "trunk", self.peer)
        (self.peer / "remove-me").write_text("gone")
        self.b = edit(self.peer)
        self.push()
        self.w, self.l = Kolbar(self.root / "internal"), Kolbar(self.root / "laptop")
        self.target = "refs/heads/trunk"
        self.w.call("setup", role="internal", remote=self.origin, target=self.target)
        self.l.call("setup", role="laptop", target=self.target, **self.w.pair())
        self.boot = self.export(self.w)
        self.received = self.receive(self.l, self.boot)
        self.assertIsNone(self.w.call("status")["A"])
        self.ack(self.received)
        self.task = Path(self.l.call("task", task_id="T1")["path"])

    def push(self):
        git(self.peer, "push", self.origin, "HEAD:refs/heads/trunk")

    def export(self, side, task_id=None):
        token = side.call("preview", task_id=task_id)["token"]
        return side.call("export", token=token, task_id=task_id, approved=True)

    def receive(self, side, record):
        source = self.l if side is self.w else self.w
        return side.call(
            "receive",
            path=source.home / record["file"],
            expected=record["sha256"],
            approved=True,
        )

    def ack(self, record):
        return self.w.call(
            "confirm",
            path=self.l.home / record["file"],
            expected=record["receipt_sha256"],
            approved=True,
        )

    def incoming(self):
        self.package = self.export(self.l, "T1")
        return self.receive(self.w, self.package)


class Core(Pair):
    def test_upgrade_existing_refs_and_bundle(self):
        for side, name in [(self.l, "upstream"), (self.w, "internal")]:
            git(side.repo, "update-ref", LEGACY_REF + name, self.b)
            git(side.repo, "update-ref", "-d", "refs/kolbar/" + name, self.b)
        tip = edit(self.peer, "next")
        self.push()
        with patch("backend.git.xref", lambda m: (
            "refs/heads/" + LEGACY_NAME.lower() + "/x-" + m["package_id"]
        )):
            update = self.export(self.w)
        self.ack(self.receive(self.l, update))
        self.assertEqual(ref(self.l.repo, UP), tip)
        self.assertEqual(ref(self.w.repo, "refs/kolbar/internal"), tip)
        self.assertEqual(ref(self.l.repo, LEGACY_REF + "upstream"), self.b)

    def test_AT02_AT03(self):
        self.assertEqual(ref(self.l.repo, UP), self.b)
        self.assertEqual(self.w.s["A"], self.b)
        git(self.task, "mv", "a", "نام من")
        (self.task / "remove-me").unlink()
        (self.task / "cr lf").write_bytes(b"one\r\ntwo\r\n")
        edit(self.task, "deleted", b"tmp")
        (self.task / "deleted").unlink()
        s = edit(self.task, "binary", b"\x00\xff")
        r = self.incoming()
        self.assertEqual(r["S"], s)
        self.assertEqual(r["M"], ref(self.l.repo, s + "^{tree}"))
        self.assertIn("نام من", r["task"]["files"])
        self.assertIn("D", r["task"]["files"])
        self.assertIn("R100", r["task"]["files"])
        self.assertEqual(run(self.w.repo, "show", s + ":cr lf")[1], b"one\r\ntwo\r\n")
        self.assertEqual(self.receive(self.w, self.package)["id"], r["id"])

    def test_AT05(self):
        edit(self.task, "a", b"local")
        t = edit(self.peer, "a", b"other")
        self.push()
        r = self.incoming()
        self.assertEqual(r["state"], "Conflict")
        self.assertEqual(set(r["conflicts"]["a"]), {"1", "2", "3"})
        self.assertEqual(ref(self.origin, self.target), t)

    def test_AT08_AT09_AT14_AT18(self):
        edit(self.task, "work", b"wip")
        (self.task / "work").write_text("staged")
        git(self.task, "add", "work")
        (self.task / "work").write_text("unstaged")
        before = git(self.task, "write-tree"), ref(self.task, "HEAD")
        u = edit(self.peer, "other")
        self.push()
        update = self.export(self.w)
        with self.assertRaisesRegex(Stop, "AWAITING"):
            self.export(self.w)
        with patch.object(self.l, "receipt", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.receive(self.l, update)
        self.assertEqual(ref(self.l.repo, UP), u)
        result = self.receive(self.l, update)
        (self.l.home / result["file"]).unlink()
        self.assertEqual(self.receive(self.l, update), result)
        self.ack(result)
        self.ack(result)
        self.ack(self.received)
        self.assertEqual(self.w.s["A"], u)
        self.assertEqual(self.l.s["tasks"]["T1"]["B"], self.b)
        self.assertEqual((git(self.task, "write-tree"), ref(self.task, "HEAD")), before)
        self.assertEqual((self.task / "work").read_text(), "unstaged")
        with locked(self.l.home), self.assertRaisesRegex(Stop, "BUSY"):
            Kolbar(self.l.home).call("status")

    def test_AT12(self):
        edit(self.task, ".env", b"xxx")
        (self.task / ".env").unlink()
        edit(self.task, "x")
        with self.assertRaisesRegex(Stop, "POLICY_BLOCKED"):
            self.export(self.l, "T1")

    def test_AT07(self):
        task_id = "T1"
        for mode in ("merge", "squash", "replay"):
            s = edit(self.task, mode)
            t = edit(self.peer, "other-" + mode)
            self.push()
            r = self.receive(self.w, self.export(self.l, task_id))
            self.assertEqual(r["T"], t)
            git(self.peer, "fetch", self.w.repo, s)
            if mode == "replay":
                git(self.peer, "cherry-pick", s)
            elif mode == "squash":
                git(self.peer, "merge", "--squash", s)
                git(self.peer, "commit", "-m", mode)
            else:
                git(self.peer, "merge", "--no-ff", "-m", mode, s)
            u = ref(self.peer, "HEAD")
            self.assertEqual(ref(self.peer, "HEAD^{tree}"), r["M"])
            self.push()
            self.ack(self.receive(self.l, self.export(self.w)))
            self.assertEqual(self.w.s["A"], u)
            self.assertEqual(self.l.s["L"], u)
            self.assertEqual(self.w.s["reviews"][r["id"]]["pr"], "Unknown")
            self.task = Path(self.l.call("task", task_id=mode)["path"])
            task_id = mode

    def test_AT10_AT11(self):
        edit(self.task, "foo")
        p = self.export(self.l, "T1")
        path = self.l.home / p["file"]
        with zipfile.ZipFile(path) as z:
            m = json.loads(z.read("manifest.json"))
            payload = z.read("payload.bundle")
        bad = self.root / "bad"

        def reject(code, body=payload, member="payload.bundle", **fields):
            with zipfile.ZipFile(bad, "w") as z:
                z.writestr("manifest.json", encode({**m, **fields}))
                z.writestr(member, body)
            with self.assertRaisesRegex(Stop, code):
                self.w.call("receive", path=bad, expected=digest(bad), approved=True)

        reject("ARCHIVE", member="../payload.bundle")
        with self.assertWarns(UserWarning):
            reject("ARCHIVE", member="manifest.json")
        reject("WRONG_CHANNEL", channel_id="0" * 32)
        reject("BAD_DIGEST", body=payload + b"x")
        reject("BASE_MISSING", base="0" * 40)
        extra = payload.replace(
            b"\n\nPACK", b"\n" + m["tip"].encode() + b" refs/heads/extra\n\nPACK"
        )
        reject(
            "UNEXPECTED_REF", extra, payload_bytes=len(extra), payload_sha256=sha(extra)
        )
        self.receive(self.w, p)
        reject("ID_REUSED", task_id="another")
        self.assertEqual(ref(self.origin, self.target), self.b)

    def test_AT15(self):
        self.origin.rename(self.root / "disconnected")
        edit(self.task, "offline")
        p = self.export(self.l, "T1")
        with self.assertRaisesRegex(Stop, "OFFLINE"):
            self.receive(self.w, p)
