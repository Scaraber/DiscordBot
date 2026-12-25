"""The admin app's server: sign-in, protection, and serving the files in static/.

    python -m discordbot --admin

Security, in short:
  - A separate process that runs only while you need it, and stops when idle.
  - Listens on 127.0.0.1 only. On a server, reach it through an SSH tunnel.
  - Each start makes a one-time sign-in link. It stops working once used.
  - The session lives in the page and is sent as a header, not a cookie, so other
    sites can't make requests with it. Host and Origin are checked as well.
  - Keys go in but never come out: the page only sees the last four characters.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import os
import secrets
import sys
import time
import webbrowser
from pathlib import Path

from aiohttp import web

from .. import config
from ..keystore import KeyStoreError, Rejected
from ..models import ModelsConfigError
from ..settings import write_private
from .api import Api

log = logging.getLogger(__name__)

PORT = 4100
IDLE_SECONDS = 15 * 60
MAX_WRONG_CODES = 5
STATIC = Path(__file__).parent / "static"
KINDS = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
         ".woff2": "font/woff2"}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                               "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


class AdminServer:
    def __init__(self, cfg, port: int = PORT) -> None:
        self.port = port
        self.api = Api(cfg)
        self.code: str | None = secrets.token_urlsafe(32)
        self.session: str | None = None
        self.wrong_codes = 0
        self.last_used = time.monotonic()
        self.stopped = asyncio.Event()
        # a fixed list of files, so no path from a request ever reaches the disk
        self.files = {f"/{p.relative_to(STATIC).as_posix()}": p for p in STATIC.rglob("*") if p.suffix in KINDS}
        self.files["/"] = STATIC / "index.html"
        self.app = web.Application(middlewares=[self._guard], client_max_size=256 * 1024)
        self.app.add_routes([
            *(web.get(path, self._file) for path in self.files),
            web.post("/api/login", self._login),
            web.post("/api/lock", self._lock),
            *(web.post(f"/api/{name}", self._call(action)) for name, action in self.api.actions.items()),
        ])

    @property
    def link(self) -> str:
        return f"http://127.0.0.1:{self.port}/#code={self.code}"

    # ------------------------------------------------------------- protection
    @web.middleware
    async def _guard(self, request: web.Request, handler) -> web.StreamResponse:
        try:
            response = self._refuse(request) or await handler(request)
        except web.HTTPException as exc:
            response = _error(exc.status, exc.reason)
        except Rejected as exc:
            response = _error(400, str(exc))
        except KeyStoreError as exc:
            response = _error(409, str(exc))
        except ModelsConfigError as exc:
            response = _error(500, f"config/models.yaml: {exc}")
        except Exception:  # noqa: BLE001 — details go to the log, not to the page
            log.exception("admin request failed")
            response = _error(500, "Something went wrong. The terminal shows the details.")
        response.headers.update(HEADERS)
        return response

    def _refuse(self, request: web.Request) -> web.Response | None:
        host = request.headers.get("Host")
        if host not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):   # another site pointing its name at us
            return _error(403, "Open this page at 127.0.0.1.")
        if request.method == "GET":
            return None
        if request.headers.get("Origin") != f"http://{host}":
            return _error(403, "Request from another site refused.")
        if request.content_type != "application/json":
            return _error(415, "Expected JSON.")
        if request.path == "/api/login":
            return None
        given = request.headers.get("X-Session", "")
        if not self.session or not secrets.compare_digest(given.encode(), self.session.encode()):
            return _error(401, "Signed out. Start the admin app again for a new link.")
        if "X-Background" not in request.headers:              # refreshing by itself is not use
            self.last_used = time.monotonic()
        return None

    async def _body(self, request: web.Request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise Rejected("Expected a JSON object.")
        return body

    def _call(self, action):
        async def handler(request: web.Request) -> web.Response:
            answer = action(await self._body(request))
            return web.json_response(await answer if inspect.isawaitable(answer) else answer)
        return handler

    async def _file(self, request: web.Request) -> web.Response:
        path = self.files[request.path]
        charset = None if path.suffix == ".woff2" else "utf-8"
        return web.Response(body=path.read_bytes(), content_type=KINDS[path.suffix], charset=charset)

    # ---------------------------------------------------------------- sign-in
    async def _login(self, request: web.Request) -> web.Response:
        code = str((await self._body(request)).get("code", ""))
        if not self.code or not secrets.compare_digest(code.encode(), self.code.encode()):
            self.wrong_codes += 1
            if self.wrong_codes >= MAX_WRONG_CODES and self.session is None:
                log.warning("too many wrong sign-in codes: stopping")
                self.stopped.set()
            return _error(401, "This sign-in link was already used or is wrong. "
                               "Start the admin app again for a new link.")
        self.code = None
        self.session = secrets.token_urlsafe(32)
        self.last_used = time.monotonic()
        _link_file().unlink(missing_ok=True)
        return web.json_response({"session": self.session})

    async def _lock(self, request: web.Request) -> web.Response:
        self.session = None
        self.stopped.set()
        return web.json_response({})

    # ---------------------------------------------------------------- running
    async def run(self) -> None:
        runner = web.AppRunner(self.app, access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", self.port).start()
            write_private(_link_file(), self.link + "\n")
            _announce(self.link, self.port)
            while not self.stopped.is_set():
                left = IDLE_SECONDS - (time.monotonic() - self.last_used)
                if left <= 0:
                    print("[admin] stopped after 15 minutes without use.")
                    break
                try:
                    await asyncio.wait_for(self.stopped.wait(), left)
                except TimeoutError:
                    pass
            await asyncio.sleep(0.3)               # let the last answer go out
        finally:
            _link_file().unlink(missing_ok=True)
            await runner.cleanup()


def _link_file() -> Path:
    return config.PRIVATE_ENV_FILE.parent / "admin-link.txt"


def _announce(link: str, port: int) -> None:
    print(f"\n[admin] Open this link. It works once:\n\n  {link}\n\n"
          f"  On a server, first run this on your own PC:  ssh -L {port}:127.0.0.1:{port} you@your-server\n"
          "  Press Ctrl+C here when you are done.\n", flush=True)
    if os.name == "nt" or sys.platform == "darwin" or os.getenv("DISPLAY"):
        webbrowser.open(link)


def run_admin(cfg) -> None:
    async def _main() -> None:
        await AdminServer(cfg).run()
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        print("\n[admin] stopped.")
    except OSError as exc:
        raise SystemExit(f"\n[admin] could not start on port {PORT}: {exc}\n"
                         "  Is the admin app already open in another terminal?") from None
