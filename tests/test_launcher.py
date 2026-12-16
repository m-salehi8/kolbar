import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.launcher import first_run
from backend.service import Kolbar
from demo import prepare, prepare_direct


class LauncherTests(unittest.TestCase):
    def test_default_home(self):
        from backend.server import default_home
        from backend.domain import LEGACY_NAME

        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", LOCALAPPDATA=tmp):
            old, new = Path(tmp) / LEGACY_NAME, Path(tmp) / "kolbar"
            self.assertEqual(default_home(), new)
            Kolbar(old).call("status")
            self.assertEqual(default_home(), old)
            Kolbar(new).call("status")
            self.assertEqual(default_home(), new)

    def test_choices(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "unused"
            url = "https://example.invalid/team/repo.git"
            with patch("builtins.input", side_effect=["", "3", "2", "", "2", url]):
                self.assertEqual(first_run(home), ["--demo"])
                self.assertEqual(first_run(home), [])
                self.assertEqual(first_run(home), ["--gitea", url])
            self.assertFalse(home.exists())

    def test_direct_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            prepare_direct(root)
            laptop = Kolbar(root / "laptop")
            company = Kolbar(root / "internal")
            history = laptop.call("history")
            self.assertEqual(history["count"], 5)
            self.assertEqual(len(history["rows"]), 9)
            self.assertEqual(len(company.call("history")["rows"]), 4)
            self.assertEqual(company.call("history")["head"], laptop.call("status")["cursor"])
            with patch("builtins.input", side_effect=["", "6", "0"]):
                self.assertEqual(first_run(laptop.home, menu=True), ["--demo"])
                self.assertEqual(first_run(laptop.home, menu=True), ["--legacy-demo"])
                self.assertEqual(first_run(laptop.home, menu=True), [])

    def test_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            prepare(root)
            internal = Kolbar(root / "internal").call("status")
            laptop = Kolbar(root / "laptop").call("status")
            for key in ("target", "project_id", "channel_id"):
                self.assertEqual(internal[key], laptop[key])
            self.assertEqual(internal["target"], "refs/heads/trunk")
            self.assertIsNone(laptop["L"])
            self.assertIsNone(internal["A"])
            with patch("builtins.input", side_effect=AssertionError):
                self.assertEqual(first_run(root / "internal"), [])
            with patch("builtins.input", side_effect=["2", internal["remote"]]):
                self.assertEqual(first_run(root / "new"), ["--remote", internal["remote"]])
