import json
import multiprocessing
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.domain import LIMIT, Stop, decode, filename, inspect_bytes
from backend.git import git, ref
from backend.service import Bridge, locked
from backend.transport import unpack
from backend import checks
from tests.test_core import Pair, edit
from tests.test_workflow import fixture


def contender(home, results):
    try:
        Bridge(home).call("status")
    except Stop as e:
        results.put(e.code)


class Policy(unittest.TestCase):
    def test_AT11(self):
        with tempfile.TemporaryDirectory() as tmp:
            large = Path(tmp) / "large"
            with large.open("wb") as f:
                f.truncate(LIMIT + 70001)
            with self.assertRaisesRegex(Stop, "TOO_LARGE"):
                unpack(large, Path(tmp) / "unused")
        with self.assertRaisesRegex(Stop, "DUPLICATE_KEY"):
            decode(b'{"version":1,"version":1}', "manifest")

    def test_policy(self):
        for name in (
            ".env",
            "config/.env.local",
            "con.txt",
            "aux",
            "db.sqlite3",
            "windows.",
            "a:b",
        ):
            with self.assertRaises(Stop):
                filename(name)
        filename(".env.example")
        with self.assertRaises(Stop):
            inspect_bytes(b"API_KEY=sampleValueForTest")
        with self.assertRaises(Stop):
            inspect_bytes(b"version https://git-lfs.github.com/spec/v1")

    def test_AT13_real_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def execute(settings, step):
                (root / "settings.py").write_text(settings)
                return fixture(root, None, step)

            valid = """SECRET_KEY='abc'
DATABASES={'default':{'ENGINE':'django.db.backends.sqlite3','NAME':':memory:'}}
"""
            self.assertEqual(execute("DATABASES={}", checks.STEPS[0])[0], 78)
            self.assertIn(
                b"ModuleNotFoundError",
                execute(
                    valid + "INSTALLED_APPS=['missing_test_module']", checks.STEPS[0]
                )[1],
            )
            app = root / "fixture"
            app.mkdir()
            (app / "__init__.py").touch()
            (app / "migrations").mkdir()
            (app / "migrations/__init__.py").touch()
            (app / "models.py").write_text(
                "from django.db import models\nclass Missing(models.Model):\n    name=models.TextField()"
            )
            code, msg = execute(valid + "INSTALLED_APPS=['fixture']", checks.STEPS[1])
            self.assertEqual(code, 1)
            self.assertIn(b"Create model Missing", msg)
            (root / "test_failure.py").write_text(
                "from unittest import TestCase\nclass Fail(TestCase):\n    def test_failure(self): self.fail()"
            )
            code, msg = execute(valid, checks.STEPS[3])
            self.assertEqual(code, 1)
            self.assertIn(b"FAILED", msg)


class Faults(Pair):
    def test_AT09_AT10(self):
        edit(self.peer, "u1")
        self.push()
        one = self.export(self.w)
        other = Bridge(self.root / "other")
        other.call("setup", role="laptop", target=self.target, **self.w.pair())
        self.receive(other, self.boot)
        self.ack(self.receive(self.l, one))
        edit(self.peer, "u2")
        self.push()
        two = self.export(self.w)
        with self.assertRaisesRegex(Stop, "OUT_OF_ORDER"):
            self.receive(other, two)
        self.assertEqual(ref(other.repo, "refs/devbridge/upstream"), self.b)
        self.ack(self.receive(self.l, two))
        # Rewrite only the disposable origin to model an upstream rollback.
        git(self.origin, "update-ref", self.target, self.b)
        with self.assertRaisesRegex(Stop, "HISTORY_REWRITE"):
            self.export(self.w)

    def test_AT14_process(self):
        ctx = multiprocessing.get_context("spawn")
        results = ctx.Queue()
        with locked(self.l.home):
            worker = ctx.Process(target=contender, args=(self.l.home, results))
            worker.start()
            worker.join(20)
            self.assertEqual(worker.exitcode, 0)
            self.assertEqual(results.get(timeout=1), "BUSY")

    def test_AT12_history(self):
        edit(self.task, "config.txt", b"API_KEY=sampleValueForTest")
        edit(self.task, "config.txt", b"removed")
        with self.assertRaisesRegex(Stop, "SECRET_HISTORY"):
            self.export(self.l, "T1")

    def test_AT17_workflow(self):
        marker = self.root / "not-run"
        hook = self.w.repo / "hooks/post-checkout"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text('#!/bin/sh\ntouch "' + str(marker) + '"\n')
        hook.chmod(0o700)
        folder = self.task / ".github/workflows"
        folder.mkdir(parents=True)
        edit(self.task, ".github/workflows/build.yml", b"name: test")
        r = self.incoming()
        self.assertIn(".github/workflows/build.yml", r["task"]["risks"])
        self.assertFalse(marker.exists())
        with self.assertRaisesRegex(Stop, "ROLE"):
            self.l.call("review", pid=r["id"])


class RemoteRegistration(unittest.TestCase):
    def test_registration_only(self):
        from backend.remote import register

        ok = "https://example.invalid/team/project.git"
        self.assertEqual(register(ok), ok)
        for v in [
            ok + "?query",
            ok + "#fragment",
            ok.replace("https", "http"),
            ok.replace("team", ".."),
            ok.replace("//", "//name@"),
        ]:
            with self.assertRaises(Stop):
                register(v)
