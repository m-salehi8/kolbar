"""Offline negative and positive schema fixtures. Requires jsonschema >= 4.18."""
import json
from pathlib import Path
import unittest
from jsonschema import Draft202012Validator, FormatChecker

def validator(kind):
    file = Path(__file__).resolve().parent.parent / "contracts" / (kind+"-v1.schema.json")
    schema = json.loads(file.read_text("utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())

M = validator("manifest")
R = validator("receipt")
common = dict(version=1, project_id="1"*32,channel_id="2"*32,package_id="3"*32)
date = "2026-12-16T00:30:00Z"
task = dict(**common,kind="task",object_format="sha1",task_id="T-42",base="a"*40,tip="b"*40,
            target="refs/heads/release/test",payload_bytes=100,payload_sha256="c"*64,created_utc=date)
receipt = dict(**common,kind="receipt",applied_tip="a"*40,applied_utc=date,manifest_sha256="d"*64)

class TestContracts(unittest.TestCase):
    def test_positive(self):
        M.validate(task)
        M.validate(dict(task,kind="bootstrap",base=None,task_id=None))
        M.validate(dict(task,kind="sync",task_id=None))
        R.validate(receipt)

    def test_bad_manifest(self):
        for field in task:
            self.assertFalse(M.is_valid({k:v for k,v in task.items() if k!=field}),field)
        for changes in [dict(kind="sync"),dict(base=None),dict(task_id=None),dict(version=2),
                        dict(task_id="../test"),dict(tip="ab"),dict(remote="unused"),
                        dict(target="refs/heads/here there"),dict(payload_bytes=536870913),
                        dict(payload_bytes=0),dict(kind="bootstrap",task_id=None),
                        dict(created_utc="not a date"),dict(payload_sha256="abcd")]:
            self.assertFalse(M.is_valid(dict(task,**changes)),changes)

    def test_bad_receipt(self):
        for field in receipt:
            self.assertFalse(R.is_valid({k:v for k,v in receipt.items() if k!=field}),field)
        for changes in [dict(kind="sync"),dict(applied_tip="short"),dict(extra=True),
                        dict(applied_utc="invalid"),dict(manifest_sha256="m"*64)]:
            self.assertFalse(R.is_valid(dict(receipt,**changes)),changes)

if __name__=="__main__":
    unittest.main(verbosity=2)
