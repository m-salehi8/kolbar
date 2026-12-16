import hashlib
import json
import re
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker

ZERO = "0" * 40
# Only used to open existing installations and read v1 bundles.
LEGACY_NAME = "DevBridge"
LEGACY_REF = "refs/" + LEGACY_NAME.lower() + "/"
UP = "refs/kolbar/upstream"
LIMIT = 512 << 20
TASK = r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}"
SCHEMAS = {
    p.name.split("-")[0]: Draft202012Validator(
        json.loads(p.read_bytes()), format_checker=FormatChecker()
    )
    for p in (Path(__file__).resolve().parents[1] / "contracts").glob("*.json")
}


class Phase(StrEnum):
    REVIEW = "Previewed"
    CONFLICT = "Conflict"
    PASSED = "ChecksPassed"
    FAILED = "Failed"
    APPROVED = "Approved"
    STALE = "Stale"
    PUSHING = "Publishing"
    SENT = "Published"
    PRESENT = "AlreadyIncluded"


class Stop(Exception):
    def __init__(self, code, detail=""):
        self.code, self.detail = code, detail
        super().__init__(code, detail)


def need(condition, code, detail=""):
    if not condition:
        raise Stop(code, detail)


def uid():
    return uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False).encode()


def unique(pairs):
    obj = dict(pairs)
    need(len(pairs) == len(obj), "DUPLICATE_KEY")
    return obj


def decode(data, kind):
    need(len(data) <= (16384 if kind == "receipt" else 65536), "TOO_LARGE")
    try:
        obj = json.loads(data.decode("utf8"), object_pairs_hook=unique)
        need(SCHEMAS[kind].is_valid(obj), "CONTRACT")
        need(
            type(obj["version"]) is int and type(obj.get("payload_bytes", 1)) is int,
            "CONTRACT",
        )
        for value in obj.values():
            if isinstance(value, str):
                need(all(c.isprintable() for c in value), "CONTRACT")
                value.encode()
        return obj
    except (ValueError, RecursionError, TypeError, OverflowError):
        raise Stop("CONTRACT") from None


def filename(path):
    for component in path.split("/"):
        name = component.casefold()
        need(
            name
            and name[-1] not in ". "
            and len(name) <= 240
            and not re.search(r'[<>:"\\|?*\x00-\x1f]', name)
            and not re.fullmatch(
                r"con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³]", name.split(".")[0].rstrip()
            ),
            "WINDOWS_PATH",
            path,
        )
        need(
            name
            not in {
                ".git",
                ".gitmodules",
                ".lfsconfig",
                ".venv",
                "venv",
                "__pycache__",
                "id_rsa",
                "id_ed25519",
                "credentials.json",
                "secrets.json",
                "data",
                "dumps",
            }
            and not name.endswith(
                (
                    ".pem",
                    ".p12",
                    ".key",
                    ".pfx",
                    ".sql",
                    ".dump",
                    ".sqlite3",
                    ".sqlite",
                    ".db",
                    ".bak",
                    ".env",
                    ".pyc",
                )
            )
            and (not name.startswith(".env") or name == ".env.example"),
            "POLICY_BLOCKED",
            path,
        )


def inspect_bytes(data):
    need(
        b"version https://git-lfs.github.com/spec/" not in data
        and b"filter=lfs" not in data,
        "LFS",
    )
    need(
        not re.search(
            rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|AKIA[A-Z0-9]{16}|gh[pousr]_[\w]{20,}|"
            rb'(?i:(?:password|secret[_-]?key|api[_-]?key|token)\s*[:=]\s*["\x27]?[\w/+.-]{6,}|'
            rb"://[^/\s:]+:[^/\s]+@)",
            data,
        ),
        "SECRET_HISTORY",
    )
