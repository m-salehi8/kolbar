import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from backend import checks
from backend.domain import Stop
from backend.git import git, ref, run
from tests.test_core import Pair, edit


def fixture(root, p, step):
    # This adapter is exclusive to the known source below, never user imports.
    env = dict(
        PATH=os.environ["PATH"],
        DJANGO_SETTINGS_MODULE="settings",
        PYTHONDONTWRITEBYTECODE="1",
    )
    proc = subprocess.run(
        [sys.executable, "-c", checks.RUNNER, *step],
        cwd=root,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=20,
    )
    return proc.returncode, proc.stdout


class Workflow(Pair):
    def prepare(self, conflict=False):
        (self.task / "manage.py").touch()
        (self.task / "settings.py").write_text(
            """SECRET_KEY='abc'
DATABASES={'default':{'ENGINE':'django.db.backends.sqlite3','NAME':':memory:'}}
INSTALLED_APPS=[]
"""
        )
        (self.task / "test_merge.py").write_text(
            """from unittest import TestCase
from pathlib import Path
class Merge(TestCase):
    def test_combination(self):
        self.assertTrue(Path('other').exists())
        self.assertTrue(Path('manage.py').exists())
"""
        )
        edit(self.task, "a", b"changed")
        if conflict:
            edit(self.peer, "a", b"internal")
        edit(self.peer, "other")
        self.push()
        (self.w.home / "checks.json").write_text(
            json.dumps(
                dict(
                    image="sha256:" + "1" * 64,
                    settings="settings",
                    database="sqlite-memory",
                )
            )
        )
        return self.incoming()

    def approve(self, r):
        with patch.object(checks, "isolated", fixture):
            checked = self.w.call("check", pid=r["id"], tree=r["M"], trusted=True)
        self.assertEqual(len(checked["checks"]), 4)
        self.w.call("approve", pid=r["id"], token=checked["binding"], approved=True)
        return dict(pid=r["id"], token=checked["binding"])

    def test_AT04_AT14(self):
        r = self.prepare()
        params = self.approve(r)
        from backend.workflow import remote_head

        with patch(
            "backend.workflow.remote_head", side_effect=[None, Stop("PUSH_UNKNOWN")]
        ):
            with self.assertRaisesRegex(Stop, "PUSH_UNKNOWN"):
                self.w.call("publish", **params)
        result = self.w.call("publish", **params)
        self.assertEqual(self.w.call("publish", **params), result)
        self.assertEqual(ref(self.origin, result["branch"]), r["S"])
        self.assertEqual(ref(self.origin, self.target), r["T"])
        self.w.call("pr", pid=r["id"], number=42, status="Open")

    def test_AT05_resolution(self):
        r = self.prepare(True)
        path = Path(self.w.call("resolve", pid=r["id"])["path"])
        edit(path, "a", b"resolved")
        resolved = self.w.call("resolve", pid=r["id"], finish=True)
        self.assertNotEqual(resolved["R"], r["S"])
        self.assertIsNone(resolved["approval"])
        self.w.call("publish", **self.approve(resolved))

    def test_AT06(self):
        r = self.prepare()
        params = self.approve(r)
        edit(self.peer, "advance")
        self.push()
        with self.assertRaisesRegex(Stop, "TARGET_MOVED"):
            self.w.call("publish", **params)
        self.assertEqual(self.w.s["reviews"][r["id"]]["state"], "Stale")

    def test_AT01(self):
        old = self.root / "old"
        git(self.root, "init", old)
        a = edit(old, "unrelated")
        b = edit(old, "legacy")
        (old / "unfinished").touch()
        git(old, "remote", "add", "old", self.origin)

        def snapshot():
            return [
                git(old, *args)
                for args in [
                    ("status", "--porcelain"),
                    ("write-tree",),
                    ("remote", "-v"),
                    ("branch",),
                ]
            ]

        before = snapshot()
        path = self.root / "old.patch"
        path.write_bytes(run(old, "diff", "--binary", "--full-index", a, b)[1])
        p = self.l.call("patch_preview", path=path, task_id="T1")
        self.l.call("stage", task_id="T1", token=p["token"], approved=True)
        self.assertTrue((self.task / "legacy").exists())
        self.assertEqual(snapshot(), before)

    def test_AT13(self):
        r = self.prepare()
        for step, code in [
            ("check", 1),
            ("makemigrations", 1),
            ("migrate", 78),
            ("test", 1),
            ("test", 0),
        ]:

            def fail(root, p, command):
                return (code if command[0] == step else 0), b""

            with patch.object(checks, "isolated", fail), self.assertRaises(Stop):
                self.w.call("check", pid=r["id"], tree=r["M"], trusted=True)
            with self.assertRaises(Stop):
                self.w.call("approve", pid=r["id"], token="", approved=True)

    def test_AT15_push_requires_remote(self):
        r = self.prepare()
        params = self.approve(r)
        disconnected = self.root / "disconnected.git"
        self.origin.rename(disconnected)
        with self.assertRaisesRegex(Stop, "OFFLINE"):
            self.w.call("publish", **params)
        branch = "refs/heads/review/kolbar-" + r["id"]
        self.assertIsNone(ref(disconnected, branch))
        disconnected.rename(self.origin)
        git(self.origin, "update-ref", branch, self.b)
        with self.assertRaisesRegex(Stop, "REVIEW_EXISTS"):
            self.w.call("publish", **params)
        self.assertEqual(ref(self.origin, branch), self.b)

    def test_AT14_prepared_recovery(self):
        edit(self.peer, "update")
        self.push()
        with patch("backend.service.publish_file", side_effect=OSError):
            with self.assertRaises(OSError):
                self.export(self.w)
        pid = self.w.call("status")["pending"]
        record = self.w.call("recover_export", pid=pid)
        self.assertEqual(record["state"], "AwaitingReceipt")
        self.ack(self.receive(self.l, record))
        self.assertEqual(self.w.s["A"], ref(self.peer, "HEAD"))

    def test_profile_change_revokes_approval(self):
        r = self.prepare()
        params = self.approve(r)
        profile = self.w.home / "checks.json"
        profile.write_text(profile.read_text() + "\n")
        with self.assertRaisesRegex(Stop, "CHECKS_REQUIRED"):
            self.w.call("publish", **params)
        self.assertIsNone(ref(self.origin, "refs/heads/review/kolbar-" + r["id"]))
