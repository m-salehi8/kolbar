import os
import unittest
from unittest.mock import patch

from backend import bale


class Pairing(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    @patch("getpass.getpass", return_value="123:test")
    @patch("builtins.input", return_value="")
    @patch("builtins.print")
    @patch("backend.bale.secrets.token_hex", return_value="abc123")
    @patch("backend.bale.lookup")
    def test_private_code_only(self, lookup, *_):
        def update(kind, chat_id, text):
            return {"message": {"chat": {"type": kind, "id": chat_id}, "text": text}}

        lookup.side_effect = [
            {"username": "test_bot"},
            [update("group", 1, "abc123"), update("private", 2, "/start")],
            [update("private", 3, "abc123"), update("private", 4, "abc123")],
            [update("private", 5, "abc123")],
        ]
        bale.pair()
        self.assertEqual(bale.destination(), "5")
        self.assertEqual(lookup.call_count, 4)
