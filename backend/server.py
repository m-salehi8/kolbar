"""Local single-user WSGI service. A launch token never enters a URL."""

import argparse
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import django
from django.conf import settings
from django.core.wsgi import get_wsgi_application
from django.http import FileResponse, JsonResponse
from django.middleware.csrf import get_token, rotate_token
from django.urls import path
from django.views.decorators.csrf import ensure_csrf_cookie

from .domain import LEGACY_NAME, LIMIT, Stop, encode, need, uid
from .service import Kolbar
from . import bale
from .transport import copy, digest

DIST = Path(__file__).resolve().parents[1] / "frontend/dist"
UPLOADS = {"receive", "confirm", "patch_preview"}
ACTIONS = {
    "history", "inspect_commit", "rollback", "apply_package",
    "recover_export",
    "task",
    "preview",
    "export",
    "review",
    "resolve",
    "check",
    "approve",
    "publish",
    "pr",
    "stage",
    "setup",
} | UPLOADS
TTL = 8 * 3600


def failure(code, detail="", cid=None):
    status = {
        "ROLE": 403,
        "SESSION": 403,
        "CSRF": 403,
        "TOO_LARGE": 413,
        "INVALID": 400,
        "CONTRACT": 400,
        "ARCHIVE": 400,
        "BAD_DIGEST": 400,
    }.get(code, 409)
    return dict(
        code=code,
        message=detail,
        correlation_id=cid or uid(),
        retryable=code in ("OFFLINE", "BUSY", "TIMEOUT", "PUSH_UNKNOWN"),
        next_action="review",
        status=status,
    )


def csrf_error(request, reason=""):
    return JsonResponse(failure("CSRF"), status=403)


class Jobs:
    def __init__(self, home):
        self.home = home
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.results = {}
        self.lock = threading.Lock()
        self.db = home / "jobs.db"
        with closing(sqlite3.connect(self.db)) as db:
            db.execute(
                "create table if not exists jobs (id text primary key, signature text, action text, state text)"
            )
            db.execute(
                "update jobs set state='RECOVERY' where state in ('running','queued')"
            )
            db.commit()

    def submit(self, key, action, params, upload):
        need(re.fullmatch("[a-f0-9]{32}", key), "INVALID")
        with self.lock, closing(sqlite3.connect(self.db)) as db:
            temp = None
            try:
                fingerprint = None
                if action in UPLOADS:
                    need(upload is not None, "INVALID")
                    temp = self.home / (uid() + ".upload")
                    cap = {"confirm": 16384, "patch_preview": 2 << 20}.get(
                        action, LIMIT + 70000
                    )
                    _, fingerprint = copy(upload, temp, cap)
                signature = hashlib.sha256(
                    encode([action, params, fingerprint])
                ).hexdigest()
                row = db.execute(
                    "select signature from jobs where id=?", (key,)
                ).fetchone()
                if row:
                    need(row[0] == signature, "ID_REUSED")
                    return
                db.execute(
                    "insert into jobs values (?,?,?,?)",
                    (key, signature, action, "queued"),
                )
                db.commit()
                if temp:
                    params["path"] = temp
                self.pool.submit(self.execute, key, action, params)
                temp = None
            finally:
                if temp:
                    temp.unlink(missing_ok=True)

    def execute(self, key, action, params):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("update jobs set state='running' where id=?", (key,))
            db.commit()
            try:
                chat = params.pop("bale_chat", None) if action == "export" else None
                data = Kolbar(self.home).call(action, **params)
                if action == "preview" and (target := bale.destination()):
                    data["bale_chat"] = target
                if chat is not None:
                    data["bale_result"] = bale.deliver(self.home, data, chat)
                result = dict(data=data)
            except Stop as e:
                result = failure(e.code, e.detail, key)
            except (TypeError, ValueError, AttributeError, KeyError):
                result = failure("INVALID", cid=key)
            except OSError:
                result = failure("FILESYSTEM", cid=key)
            except Exception:
                result = failure("INTERNAL", cid=key)
            finally:
                if action in UPLOADS:
                    params["path"].unlink(missing_ok=True)
            with self.lock:
                if len(self.results) >= 32:
                    self.results.pop(next(iter(self.results)))
                self.results[key] = result
                db.execute(
                    "update jobs set state=? where id=?",
                    (result.get("code", "done"), key),
                )
                db.commit()

    def poll(self, key):
        with self.lock, closing(sqlite3.connect(self.db)) as db:
            row = db.execute("select state from jobs where id=?", (key,)).fetchone()
            need(row, "INVALID")
            if row[0] in ("running", "queued"):
                return JsonResponse(dict(job_id=key), status=202)
            result = self.results.get(key, failure("RECOVERY", cid=key))
            return JsonResponse(result, status=result.get("status", 200))


class Local:
    def __init__(self, home, port, allowed=None):
        self.home = Kolbar(home).home
        self.jobs = Jobs(self.home)
        self.allowed = allowed
        self.host = "127.0.0.1:" + str(port)
        self.token = secrets.token_urlsafe(24)
        self.expires = time.monotonic() + 180
        self.session = None
        self.role = None
        self.lock = threading.Lock()

    def dispatch(self, request, route):
        from rest_framework import serializers

        class Login(serializers.Serializer):
            token = serializers.RegexField(r"^[\w-]{32}$")

        need(request.get_host() == self.host, "SESSION")
        if route == "session" and request.method == "GET":
            return JsonResponse(
                dict(
                    csrf=get_token(request),
                    ready=self.auth(request),
                    role=self.role,
                    remote=bool(self.allowed),
                )
            )
        if request.method == "POST":
            need(request.headers.get("Origin") == "http://" + self.host, "CSRF")
        if route == "login" and request.method == "POST":
            login = Login(data=request.POST)
            with self.lock:
                need(
                    self.token
                    and time.monotonic() < self.expires
                    and login.is_valid()
                    and secrets.compare_digest(
                        self.token, login.validated_data["token"]
                    ),
                    "SESSION",
                )
                self.token = None
                self.session = secrets.token_urlsafe(32)
                self.expires = time.monotonic() + TTL
                rotate_token(request)
                resp = JsonResponse(dict(csrf=get_token(request)))
                resp.set_cookie(
                    "kolbar" + self.host.split(":")[1],
                    self.session,
                    max_age=TTL,
                    httponly=True,
                    samesite="Strict",
                )
                return resp
        need(self.auth(request), "SESSION")
        if request.method == "GET":
            if route == "status":
                return JsonResponse(Kolbar(self.home).call("status"))
            if route.startswith("jobs/"):
                return self.jobs.poll(route[5:])
            if route.startswith("download/"):
                record = Kolbar(self.home).call("status")["packages"].get(route[9:])
                need(
                    record and record.get("file") and record["state"] != "Prepared",
                    "INVALID",
                )
                file = self.home / record["file"]
                need(
                    file.resolve() == file
                    and digest(file)
                    == record.get(
                        "receipt_sha256" if file.suffix == ".json" else "sha256"
                    ),
                    "BAD_DIGEST",
                )
                return FileResponse(
                    file.open("rb"), as_attachment=True, filename=file.name
                )
        need(request.method == "POST" and route in ACTIONS, "INVALID")
        params = json.loads(request.POST.get("params", "{}"))
        need(
            isinstance(params, dict) and not {"path", "remote", "local", "source"} & params.keys(),
            "INVALID",
        )
        if route == "setup" and params.get("role") == "internal":
            need(self.allowed, "ROLE")
            params.update(remote=self.allowed)
        key = request.headers.get("Idempotency-Key", "")
        self.jobs.submit(key, route, params, request.FILES.get("file"))
        return JsonResponse(dict(job_id=key), status=202)

    def auth(self, request):
        cookie = request.COOKIES.get("kolbar" + self.host.split(":")[1], "")
        return bool(
            self.session
            and time.monotonic() < self.expires
            and cookie.isascii()
            and secrets.compare_digest(self.session, cookie)
        )


@ensure_csrf_cookie
def view(request, route=""):
    try:
        if route.startswith("api/v1/"):
            response = local.dispatch(request, route[7:])
        else:
            need(
                request.get_host() == local.host
                and (not route or re.fullmatch(r"assets/[\w.-]+", route)),
                "INVALID",
            )
            file = DIST / (route or "index.html")
            need(file.is_file(), "INVALID")
            response = FileResponse(file.open("rb"))
    except Stop as e:
        info = failure(e.code, e.detail)
        response = JsonResponse(info, status=info["status"])
    except (ValueError, TypeError):
        response = JsonResponse(failure("INVALID"), status=400)
    response["Cache-Control"] = "no-store"
    response["Content-Security-Policy"] = (
        "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


urlpatterns = [path("", view), path("<path:route>", view)]


def application(home, port, remote=None):
    global local
    local = Local(home, port, remote)
    if not settings.configured:
        settings.configure(
            SECRET_KEY=secrets.token_hex(),
            DEBUG=False,
            ROOT_URLCONF=__name__,
            ALLOWED_HOSTS=["127.0.0.1"],
            MIDDLEWARE=["django.middleware.csrf.CsrfViewMiddleware"],
            CSRF_COOKIE_NAME="dbcsrf" + str(port),
            CSRF_COOKIE_HTTPONLY=True,
            CSRF_COOKIE_SAMESITE="Strict",
            CSRF_FAILURE_VIEW=__name__ + ".csrf_error",
            FILE_UPLOAD_TEMP_DIR=str(local.home),
            DATA_UPLOAD_MAX_MEMORY_SIZE=131072,
            DATA_UPLOAD_MAX_NUMBER_FILES=1,
        )
        django.setup()
    return get_wsgi_application()


def default_home():
    root = Path(os.getenv("LOCALAPPDATA", Path.home() / ".local/share"))
    current, previous = root / "kolbar", root / LEGACY_NAME
    # Task worktrees contain absolute paths. Never move them on startup.
    if not (current / "state.db").exists() and (previous / "state.db").is_file():
        return previous
    return current


if __name__ == "__main__":
    from waitress import create_server

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--home",
        type=Path,
        default=default_home(),
    )
    parser.add_argument("--port", type=int, default=8787)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--company", type=Path, help="Connect an existing company checkout")
    sources.add_argument("--laptop", type=Path, help="Connect an existing laptop checkout")
    parser.add_argument("--pairing")
    sources.add_argument("--remote", type=Path)
    sources.add_argument("--gitea", type=str)
    sources.add_argument("--demo", action="store_true", help="Start a paired local lab")
    sources.add_argument("--legacy-demo", action="store_true", help="Open the old task demo")
    sources.add_argument("--menu", action="store_true", help="Choose demo or project")
    parser.add_argument("--bale", action="store_true", help="Pair a private Bale chat for this session")
    argv = sys.argv[1:]
    if "--bale" in argv and not {"-h", "--help"}.intersection(argv):
        if not sys.stdin.isatty():
            parser.error("Bale pairing requires an interactive terminal.")
        argv.remove("--bale")
        bale.pair()
    if argv == ["--menu"] or (not argv and sys.stdin.isatty()):
        from .launcher import first_run

        try:
            home = parser.get_default("home")
            argv = first_run(home, menu=bool(argv))
        except (EOFError, KeyboardInterrupt):
            sys.exit(0)
    elif not argv and not (default_home() / "state.db").exists():
        argv = ["--demo"]
    args = parser.parse_args(argv)
    if args.menu:
        parser.error("Run --menu alone")
    if args.demo or args.legacy_demo:
        if len(argv) != 1:
            parser.error("--demo uses isolated folders and automatic ports. Run it alone.")
        from demo import main

        sys.exit(main(legacy=args.legacy_demo))
    if args.company or args.laptop:
        from .launcher import connect
        try:
            connect(args.home, args.company or args.laptop, bool(args.company), args.pairing or "")
        except (Stop, OSError) as exc:
            parser.error(str(exc))
    if args.gitea:
        from .remote import HTTPS

        if not re.fullmatch(HTTPS, args.gitea):
            parser.error("Expected a credential-free HTTPS Git repository")
    app = application(
        args.home, args.port, str(args.remote.absolute()) if args.remote else args.gitea
    )
    server = create_server(
        app, host="127.0.0.1", port=args.port, max_request_body_size=LIMIT + 200000
    )
    state = Kolbar(args.home).call("status")
    prefix = ""
    if state:
        mode = "Direct" if state.get("source") else "Legacy tasks"
        local.role = state["role"]
        role = "Publisher (Laptop)" if local.role == "laptop" else "Receiver (Company)"
        prefix = f"{mode} | {role} | "
    print(prefix + "http://" + local.host, "   One-time code (180s)", local.token, flush=True)
    server.run()
