import tempfile
import unittest
import zipfile
from pathlib import Path

from backend.service import Kolbar
from backend.domain import Stop
from backend.git import git, ref
from tests.test_core import edit


class Direct(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.a, self.b = self.root / "source", self.root / "company"
        git(self.root, "init", "-b", "main", self.a)
        self.base = edit(self.a)
        git(self.root, "clone", self.a, self.b)
        self.x, self.y = Kolbar(self.root/"x"), Kolbar(self.root/"y")
        c = self.y.call("connect", role="internal", source=str(self.b))
        self.x.call("connect", role="laptop", source=str(self.a), pairing=c["pairing"])

    def package(self, tip):
        p = self.x.call("preview", oid=tip)
        return self.x.call("export", token=p["token"], oid=tip, approved=True)

    def receive(self, r):
        return self.y.call("receive", path=self.x.home/r["file"], expected=r["sha256"], approved=True)

    def apply(self, v):
        return self.y.call("apply_package", pid=v["id"], expected=v["T"], approved=True)

    def test_incremental(self):
        ids = [edit(self.a, str(i)) for i in range(1, 10)]
        self.assertEqual(self.x.call("history")["count"], 9)
        first = self.package(ids[3])
        self.x = Kolbar(self.x.home)
        self.assertEqual(self.x.call("history")["count"], 5)
        last = self.package(ids[8])
        self.assertEqual(last["m"]["base"], ids[3])
        with zipfile.ZipFile(self.x.home/last["file"]) as z:
            self.assertEqual(z.namelist(), ["manifest.json", "payload.bundle"])
            bundle = z.read("payload.bundle")
            self.assertTrue(bundle.startswith(b"# v2 git bundle\n-" + ids[3].encode()))
        with self.assertRaisesRegex(Stop, "OUT_OF_ORDER"):
            self.receive(last)
        self.apply(self.receive(first))
        v = self.receive(last)
        self.assertEqual(ref(self.b, "HEAD"), ids[3])
        self.assertEqual(len(v["commits"].splitlines()), 5)
        self.apply(v)
        self.assertEqual(self.receive(last)["state"], "AlreadyIncluded")
        self.assertEqual(git(self.b,"rev-list","--reverse",self.base+"..HEAD").splitlines(), ids)
        self.assertTrue((self.b/"9").exists())
        self.assertEqual(self.x.call("history")["count"], 0)

    def test_guards(self):
        tip = edit(self.a, "new")
        r = self.package(tip)
        with self.assertRaisesRegex(Stop, "BAD_DIGEST"):
            self.receive(dict(r, sha256="0"*64))
        v = self.receive(r)
        (self.b/"a").write_text("work")
        with self.assertRaisesRegex(Stop, "DIRTY"):
            self.apply(v)
        other = edit(self.b, "internal")
        with self.assertRaisesRegex(Stop, "TARGET_MOVED"):
            self.apply(v)
        self.assertEqual(ref(self.b, "HEAD"), other)
        self.assertEqual(self.receive(r)["state"], "Diverged")

    def test_restore(self):
        tip = edit(self.a, "new")
        self.apply(self.receive(self.package(tip)))
        preview = self.x.call("inspect_commit", oid=self.base, restore=True)
        result = self.x.call("rollback", oid=self.base, expected=preview["head"], approved=True)
        self.assertEqual(ref(self.a, "HEAD^"), tip)
        self.assertFalse((self.a/"new").exists())
        self.apply(self.receive(self.package(result["restored"])))
        self.assertFalse((self.b/"new").exists())

    def test_merge_and_wrong_branch(self):
        git(self.a, "switch", "-c", "feature")
        side = edit(self.a, "branch")
        with self.assertRaisesRegex(Stop, "WRONG_BRANCH"):
            self.x.call("history")
        git(self.a, "switch", "main")
        main = edit(self.a, "main")
        self.apply(self.receive(self.package(main)))
        git(self.a, "merge", "--no-ff", "feature", "-m", "merged")
        tip = ref(self.a, "HEAD")
        with self.assertRaisesRegex(Stop, "OUT_OF_ORDER"):
            self.package(side)
        self.apply(self.receive(self.package(tip)))
        self.assertEqual(ref(self.b, "HEAD^2"), side)
        self.assertEqual(ref(self.b, "HEAD^1"), main)

    def test_reject_changed_history_and_hidden_secret(self):
        tip = edit(self.a, "a", b"token=sampleValueForTest")
        tip = edit(self.a, "a", b"removed")
        with self.assertRaisesRegex(Stop, "SECRET_HISTORY"):
            self.package(tip)
        self.assertEqual(self.x.call("status")["cursor"], self.base)

    def test_stale_preview_and_role(self):
        first = edit(self.a, "first")
        second = edit(self.a, "second")
        v = self.x.call("preview", oid=second)
        self.package(first)
        with self.assertRaisesRegex(Stop, "TARGET_MOVED"):
            self.x.call("export", oid=second, token=v["token"], approved=True)
        with self.assertRaisesRegex(Stop, "ROLE"):
            self.y.call("rollback", oid=first, expected=second, approved=True)

    def test_bale_export(self):
        from unittest.mock import patch
        from backend.server import Jobs
        from backend import bale

        jobs = Jobs(self.x.home)
        self.addCleanup(jobs.pool.shutdown)
        with patch.dict("os.environ", KOLBAR_BALE_BOT_TOKEN="123:test",
                        KOLBAR_BALE_CHAT_ID="456"), patch.object(bale, "HTTPSConnection") as client:
            conn = client.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"ok":true}'
            for i, expected in enumerate(("sent", "failed")):
                tip = edit(self.a, str(i))
                jobs.execute("preview", "preview", dict(oid=tip))
                preview = jobs.results["preview"]["data"]
                self.assertEqual(preview["bale_chat"], "456")
                self.assertNotIn("123:test", str(preview))
                if i:
                    conn.request.side_effect = TimeoutError()
                jobs.execute("export", "export", dict(oid=tip, token=preview["token"],
                             approved=True, bale_chat=preview["bale_chat"]))
                record = jobs.results["export"]["data"]
                self.assertEqual(record["bale_result"], expected)
                body = conn.request.call_args.args[2]
                description = f"تغییرات شاخهٔ main از کامیت {preview['base'][:10]} تا {tip[:10]}"
                self.assertIn(description.encode(), body)
                self.assertIn((self.x.home / record["file"]).read_bytes(), body)
                self.assertEqual(bale.deliver(self.x.home, record, "789"), "invalid")
                with patch.object(bale, "MAX_BYTES", 1):
                    self.assertEqual(bale.deliver(self.x.home, record, "456"), "large")
                self.assertEqual(conn.request.call_count, i + 1)
                self.assertEqual(client.call_args.args[0], "tapi.bale.ai")
                self.assertEqual(conn.request.call_args.args[:2], ("POST", "/bot123:test/sendDocument"))
                self.assertIn(b"SHA-256: " + record["sha256"].encode(), body)
                self.assertNotIn(b"parse_mode", body)
