"""Optional private delivery for approved web exports."""
import hashlib
import json
import os
import re
import secrets
from http.client import HTTPSConnection

MAX_BYTES = 50_000_000


def destination():
    token = os.getenv("KOLBAR_BALE_BOT_TOKEN", "")
    chat = os.getenv("KOLBAR_BALE_CHAT_ID", "")
    if not token and not chat:
        return None
    if re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token) and re.fullmatch(r"[1-9][0-9]{0,15}", chat):
        return chat
    return "invalid"


def deliver(home, record, chat):
    # Network errors must never invalidate a committed local export.
    try:
        if not chat or chat == "invalid" or chat != destination():
            return "invalid"
        name = record["file"]
        if not re.fullmatch(r"[a-f0-9]{32}\.devpack", name):
            return "failed"
        path = home / name
        if path.resolve() != path:
            return "failed"
        if path.stat().st_size > MAX_BYTES:
            return "large"
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        fingerprint = hashlib.sha256(data).hexdigest()
        if len(data) > MAX_BYTES or fingerprint != record["sha256"]:
            return "failed"
        manifest = record["m"]
        branch = manifest["target"].removeprefix("refs/heads/")
        base, tip = manifest["base"], manifest["tip"][:10]
        description = (
            f"تغییرات شاخهٔ {branch} از کامیت {base[:10]} تا {tip}"
            if base else f"بستهٔ اولیهٔ شاخهٔ {branch} تا کامیت {tip}"
        )
        boundary = secrets.token_hex(24)
        header = f'--{boundary}\r\nContent-Disposition: form-data; name='
        body = (
            f'{header}"chat_id"\r\n\r\n{chat}\r\n'
            f'{header}"caption"\r\n\r\n{description}\nSHA-256: {fingerprint}\r\n'
            f'{header}"document"; filename="{name}"\r\n'
            'Content-Type: application/octet-stream\r\n\r\n'
        ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
        token = os.environ["KOLBAR_BALE_BOT_TOKEN"]
        conn = HTTPSConnection("tapi.bale.ai", timeout=30)
        try:
            conn.request("POST", f"/bot{token}/sendDocument", body,
                         {"Content-Type": f"multipart/form-data; boundary={boundary}"})
            response = conn.getresponse()
            if response.status == 200 and json.loads(response.read(65536)).get("ok") is True:
                return "sent"
        finally:
            conn.close()
    except Exception:
        # Exceptions can contain the token-bearing request path.
        return "failed"
    return "failed"


def lookup(token, method):
    conn = HTTPSConnection("tapi.bale.ai", timeout=15)
    try:
        conn.request("GET", f"/bot{token}/{method}")
        response = conn.getresponse()
        if response.status != 200:
            raise SystemExit(f"Bale HTTP {response.status}. Check token and webhook settings.")
        data = json.loads(response.read())
        if data.get("ok") is not True:
            raise SystemExit("Bale rejected the request.")
        return data["result"]
    except Exception:
        raise SystemExit("Could not read Bale response. Check your connection.") from None
    finally:
        conn.close()


def pair():
    from getpass import getpass

    token = getpass("Bale bot token: ").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise SystemExit("Invalid token format.")
    bot = lookup(token, "getMe")
    code = secrets.token_hex(6)
    print(f"Send this code in a private chat to @{bot['username']} on Bale: {code}")
    for _ in range(3):
        input("Press Enter after sending the code... ")
        chats = set()
        for update in lookup(token, "getUpdates?limit=100&timeout=0"):
            message = update.get("message") or {}
            chat = message.get("chat") or {}
            if chat.get("type") == "private" and message.get("text") == code:
                chats.add(str(chat.get("id")))
        if len(chats) == 1:
            chat_id = chats.pop()
            if re.fullmatch(r"[1-9][0-9]{0,15}", chat_id):
                os.environ["KOLBAR_BALE_BOT_TOKEN"] = token
                os.environ["KOLBAR_BALE_CHAT_ID"] = chat_id
                print("Bale connected to private chat", chat_id)
                return
        print("No unique private chat matched. Check the code and bot.")
    raise SystemExit("Bale pairing failed.")
