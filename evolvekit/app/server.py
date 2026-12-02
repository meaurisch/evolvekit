"""The app's HTTP server: routing and security.

A standard-library `ThreadingHTTPServer`, bound to this machine, serving one
page (`static/app.html`), the JSON API (`api.py`), and the existing dashboard
for every run of a study. The rules are the dashboard's, and stricter because
the app writes:

* it binds to 127.0.0.1 and answers only to a loopback `Host` with its own
  port (DNS rebinding would otherwise let a hostile page talk to it by that
  page's name);
* a request the browser marks `Sec-Fetch-Site: cross-site` is refused;
* every request that changes something (POST, PUT, PATCH, DELETE) must carry
  a same-origin `Origin` -- which browsers always send on those methods --
  so no other site can make a visitor's browser start a run;
* everything but the page itself needs the key of this launch
  (`AppServer.token`): the address the app prints and opens carries it, the
  page keeps it and sends it as `X-Evolvekit-Token` (links that open in a
  new tab carry it as `?token=`), so a process on this machine that merely
  knows the port -- or a page served from another local port, which the
  `Origin` rule lets read -- can drive nothing. A refusal is sent before the
  body is read;
* bodies are limited to 200 MB, names from URLs are cleaned (`store.safe_name`)
  and every path is judged as text before the filesystem sees it.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import parse_qs, unquote, urlparse

from evolvekit.app import AppError
from evolvekit.app.running import clear_running, write_running
from evolvekit.app.store import MAX_UPLOAD, Home
from evolvekit.events import HEARTBEAT_INTERVAL_S
from evolvekit.resources import package_root

__all__ = ["AppServer", "DEFAULT_PORT", "FileResponse", "PAGE", "Request"]

DEFAULT_PORT = 8780
PORT_ATTEMPTS = 20
TICK_S = 5.0
"""How often the server looks for a queued run to launch (`jobs.launch_queued`)
and at the campaigns (`scheduler.tick`)."""
PAGE = package_root() / "app" / "static" / "app.html"
CHANGING = {"POST", "PUT", "PATCH", "DELETE"}
TOKEN_HEADER = "X-Evolvekit-Token"
TOKEN_QUERY = "token"
OPEN_PATHS = {"/", "/index.html"}
"""What is served without the key: the page, which shows a sentence when it has none."""
STATIC = PAGE.parent
STATIC_PREFIX = "/static/"
STATIC_TYPES = {
    ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2",
    ".svg": "image/svg+xml", ".png": "image/png", ".txt": "text/plain; charset=utf-8",
}
"""The page's own files (styles, scripts, fonts, their licences): public, the
same for everyone, so served without the key like the page. Only these
extensions, only files under `static/`, and nothing named in a URL is trusted
until it is judged as text (`_static_file`)."""
_STATIC_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
NO_TOKEN = "refused: open the app from the address it printed, which carries its key"
SKIPPED = 64 * 1024
"""The most of a refused request's body the server swallows to close cleanly;
a larger body is left unread and the connection is closed instead."""
_RUN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_DASHBOARD = re.compile(r"^/studies/(?P<slug>[^/]+)/runs/(?P<run>[^/]+)(?:/groups/(?P<group>[^/]+))?/dashboard/(?P<rest>.*)$")
"""A run's dashboard; a per-group run's group folder has its own (`runs/<id>/groups/<slug>/dashboard/`)."""
STATUS_FILES = ("events.jsonl", "runs.jsonl", "heartbeat.json", "reevaluations.jsonl", "work/noise.json",
                "work/balance.json")
"""The files of a run the status document is built from; a change to any
of them is a reason to build it again."""

<<<<<<< HEAD
PICKS_FILE = "picks.json"
"""The study's picks (`harness.picks`), two folders up from a run: the status document's
`progress.tradeoff.picks` is read from it."""
=======
STATUS_FRESH_S = HEARTBEAT_INTERVAL_S
"""A run that is alive (running or stalled) is built again once its document is
this old, whether or not a file changed: a process that dies writes nothing
more, and the page must still turn to `gone`. As long as a live run's own
heartbeat, which is a file that changes: shorter than that, every poll of an
open page would build again what a long run takes a second to."""
>>>>>>> 4b7e10467d24fd651109ef22d374344954786049

RunStamp = tuple[tuple[int, int] | None, ...]
"""`(size, mtime_ns)` of each of `STATUS_FILES` and of the study's `PICKS_FILE`, or `None` where the file is missing."""


def _run_stamp(run_dir: Path) -> RunStamp:
    stamp: list[tuple[int, int] | None] = []
    for path in (*(run_dir / name for name in STATUS_FILES), run_dir.parent.parent / PICKS_FILE):
        try:
            found = path.stat()
        except OSError:
            stamp.append(None)
        else:
            stamp.append((found.st_size, found.st_mtime_ns))
    return tuple(stamp)


def _stale(document: Any, built_at: float) -> bool:
    """Is this document of a live run older than `STATUS_FRESH_S`?"""
    health = document.get("health") if isinstance(document, dict) else None
    state = health.get("state") if isinstance(health, dict) else None
    return state in ("running", "stalled") and time.monotonic() - built_at > STATUS_FRESH_S


@dataclass
class Request:
    """What a handler gets: the parts of the URL, the body, and the home."""

    method: str
    path: str
    params: dict[str, str]
    query: dict[str, str]
    headers: Mapping[str, str]
    body: bytes
    home: Home
    server: "AppServer"
    _json: Any = field(default=None, repr=False)

    def json(self) -> dict[str, Any]:
        if self._json is None:
            if not self.body:
                self._json = {}
            else:
                try:
                    self._json = json.loads(self.body.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    raise AppError("the request's body is not JSON") from None
            if not isinstance(self._json, dict):
                raise AppError("the request's body must be a JSON object")
        return self._json


@dataclass
class FileResponse:
    body: bytes
    content_type: str
    filename: str | None = None
    status: int = 200


def _static_file(path: str) -> Path | None:
    """The file under `static/` that `path` names, or `None`: every part a
    plain name (no `..`, no drive, no encoded slash), a known extension, and
    the file really inside `static/` once resolved."""
    parts = path[len(STATIC_PREFIX):].split("/")
    if not parts or len(parts) > 3 or not all(_STATIC_NAME.match(part) for part in parts):
        return None
    if Path(parts[-1]).suffix.lower() not in STATIC_TYPES or any(".." in part for part in parts):
        return None
    target = STATIC.joinpath(*parts)
    try:
        resolved = target.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_file() or STATIC.resolve() not in resolved.parents:
        return None
    return resolved


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def _handler(app: "AppServer") -> type[BaseHTTPRequestHandler]:
    from evolvekit.app import api

    class Handler(BaseHTTPRequestHandler):
        server_version = "evolvekit-app"
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args: Any) -> None:  # the page polls; a log line per poll helps nobody
            return None

        # -- answering --------------------------------------------------------

        def _send(self, body: bytes, content_type: str, status: int = 200, headers: Mapping[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, payload: Any, status: int = 200) -> None:
            self._send(json.dumps(payload, allow_nan=False).encode("utf-8"), "application/json; charset=utf-8", status)

        def _error(self, message: str, status: int) -> None:
            try:
                self._json({"error": message}, status)
            except OSError:
                pass

        # -- who is asking ----------------------------------------------------

        def _allowed_hosts(self) -> set[str]:
            port = self.server.server_address[1]
            return {f"{name}:{port}" for name in ("127.0.0.1", "localhost", "[::1]")}

        def _refusal(self, path: str, query: dict[str, str]) -> str | None:
            """Why this request is not answered, judged from its headers and
            URL alone -- before any of its body is read."""
            if self.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
                return "refused: a request from another site"
            if _is_loopback(self.server.server_address[0]) and self.headers.get("Host", "").lower() not in self._allowed_hosts():
                return "refused: the app answers to 127.0.0.1 and localhost only"
            if self.command in CHANGING:
                origin = self.headers.get("Origin", "").lower()
                if origin not in {f"http://{host}" for host in self._allowed_hosts()}:
                    return "refused: a change must come from the app's own page"
            if path not in OPEN_PATHS and not path.startswith(STATIC_PREFIX) and not self._has_token(query):
                return NO_TOKEN
            return None

        def _has_token(self, query: dict[str, str]) -> bool:
            given = self.headers.get(TOKEN_HEADER) or query.get(TOKEN_QUERY) or ""
            return secrets.compare_digest(given.encode("utf-8"), app.token.encode("utf-8"))

        # -- dispatch ---------------------------------------------------------

        def _body(self) -> bytes | None:
            length = self.headers.get("Content-Length")
            if length is None:
                return b""
            try:
                size = int(length)
            except ValueError:
                self._error("Content-Length is not a number", 400)
                return None
            if size > MAX_UPLOAD:
                self._error("the upload is larger than 200 MB", 413)
                self.close_connection = True
                return None
            return self.rfile.read(size) if size > 0 else b""

        def _refuse(self, refusal: str) -> None:
            """The 403, without reading the body: a refused request can be as
            large as it likes and costs nothing. A small body (`SKIPPED`) is
            swallowed first, because closing a socket with unread bytes on it
            makes Windows reset the connection and the client lose the answer."""
            try:
                size = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                size = 0
            if 0 < size <= SKIPPED:
                self.rfile.read(size)
            else:
                self.close_connection = True
            self._error(refusal, 403)

        def _dispatch(self) -> None:
            url = urlparse(self.path)
            path = url.path
            query = {k: v[-1] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
            refusal = self._refusal(path, query)
            if refusal:
                self._refuse(refusal)
                return
            body = self._body() if self.command in CHANGING else b""
            if body is None:
                return
            try:
                if self.command in ("GET", "HEAD") and path in OPEN_PATHS:
                    self._send(PAGE.read_bytes(), "text/html; charset=utf-8")
                    return
                if path.startswith(STATIC_PREFIX):
                    found = _static_file(path) if self.command in ("GET", "HEAD") else None
                    if found is None:
                        self._error("not found", 404)
                    else:
                        self._send(found.read_bytes(), STATIC_TYPES[found.suffix.lower()])
                    return
                dashboard = _DASHBOARD.match(path)
                if dashboard and self.command in ("GET", "HEAD"):
                    self._dashboard(dashboard.group("slug"), dashboard.group("run"), dashboard.group("rest"), query,
                                    group=dashboard.group("group"))
                    return
                for method, pattern, handle in api.ROUTES:
                    match = pattern.fullmatch(path)
                    if match and (method == self.command or (method == "GET" and self.command == "HEAD")):
                        request = Request(
                            method=self.command, path=path,
                            params={k: unquote(v) for k, v in match.groupdict().items()},
                            query=query, headers=self.headers, body=body, home=app.home, server=app,
                        )
                        self._answer(handle(request))
                        return
                self._error("not found", 404)
            except AppError as exc:
                self._error(str(exc), exc.status)
            except (BrokenPipeError, ConnectionError):
                pass  # the tab was closed mid-response
            except Exception as exc:  # noqa: BLE001 - one request must never take the app down
                traceback.print_exc(file=sys.stderr)
                self._error(f"something went wrong inside the app: {type(exc).__name__}: {exc}", 500)

        def _answer(self, result: Any) -> None:
            if isinstance(result, FileResponse):
                headers = {}
                if result.filename:
                    headers["Content-Disposition"] = f'attachment; filename="{result.filename}"'
                self._send(result.body, result.content_type, result.status, headers)
            else:
                self._json(result)

        def _dashboard(self, slug: str, run: str, rest: str, query: dict[str, str], group: str | None = None) -> None:
            from evolvekit.dashboard import PAGE as DASHBOARD_PAGE
            from evolvekit.dashboard import _read_tail, _safe_path
            from evolvekit.status import candidate_detail

            root = app.home.study_root(unquote(slug))
            run = unquote(run)
            run_dir = root / "runs" / run
            if not _RUN.match(run) or not run_dir.is_dir():
                raise AppError(f"there is no run {run!r} in this study", 404)
            if group is not None:
                group = unquote(group)
                if not _RUN.match(group) or not (run_dir / "groups" / group).is_dir():
                    raise AppError(f"there is no group {group!r} in this run", 404)
                run_dir = run_dir / "groups" / group
            if rest in ("", "index.html"):
                self._send(DASHBOARD_PAGE.read_bytes(), "text/html; charset=utf-8")
            elif rest == "api/status":
                self._json(app.status_document(run_dir))
            elif rest.startswith("api/candidate/"):
                detail = candidate_detail(run_dir, unquote(rest.rsplit("/", 1)[-1]))
                self._json(detail or {"error": "no such candidate"}, 200 if detail else 404)
            elif rest == "api/log":
                target = _safe_path(run_dir, query.get("path", ""))
                if target is None:
                    raise AppError("not a readable file of this run", 404)
                self._send(_read_tail(target).encode("utf-8"), "text/plain; charset=utf-8")
            else:
                raise AppError("not found", 404)

        do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = _dispatch  # noqa: N815

    return Handler


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Connections that wait to be accepted: a browser opens several at once for the page's scripts, and one that the
    # system turns away leaves the page without its script (the default is 5).
    request_queue_size = 128
    # On Windows SO_REUSEADDR lets a second server bind a port in use (see the dashboard).
    allow_reuse_address = sys.platform != "win32"


class AppServer:
    """The app for one library home. `start()` serves from a thread and
    returns the URL; `serve_forever()` blocks."""

    def __init__(self, home: str | Path, *, port: int = DEFAULT_PORT, host: str = "127.0.0.1") -> None:
        self.home = Home(home)
        self.home.clean_trash()  # what has waited in the trash past its week goes, once, at the start
        self.work: dict[str, Any] = {}
        """Background work of this process (previews, test runs), by key."""
        self.assistant_provider: Any = None
        """A provider object to use instead of the one Settings name: for tests."""
        self.token = secrets.token_urlsafe(24)
        """The key of this launch: in the address the app opens, and on every
        request the page makes. A new one each time the app starts."""
        self.lock = threading.Lock()
        self._status_cache: dict[str, tuple[RunStamp, Any, float]] = {}
        self._server = self._bind(host, port)
        # The app says it is running, so `study open` can find it: the file
        # carries this launch's key, beside the home's .env (design §3.3).
        write_running(self.home.root, pid=os.getpid(), port=self.port, url=self.url_with_token, host=host)
        self._thread: threading.Thread | None = None
        self._ticker: threading.Thread | None = None
        self._stopping = threading.Event()

    def _bind(self, host: str, port: int) -> ThreadingHTTPServer:
        handler = _handler(self)
        last: OSError | None = None
        for candidate in [port + i for i in range(PORT_ATTEMPTS)] if port else [0]:
            try:
                return _Server((host, candidate), handler)
            except OSError as exc:
                last = exc
        raise OSError(f"no free port between {port} and {port + PORT_ATTEMPTS - 1} on {host}: {last}")

    @property
    def port(self) -> int:
        return self._server.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    @property
    def url_with_token(self) -> str:
        """The address to print and open: the page takes the key from it."""
        return f"{self.url}?{TOKEN_QUERY}={self.token}"

    def status_document(self, run_dir: Path) -> Any:
        """`build_status`, rebuilt only when a file of the run changed: a page
<<<<<<< HEAD
        that polls a run that waits, or one that ended, costs no more than a
        `stat` call per file of `STATUS_FILES`. A document that could not read
        the run's view (`HELD_OPEN`) is not kept."""
        from evolvekit.evaluate.balance import HELD_OPEN
=======
        that polls a run that waits, or one that ended, costs no more than
        three `stat` calls. A run that is alive is also rebuilt once its
        document is `STATUS_FRESH_S` old, for the death that leaves no file."""
>>>>>>> 4b7e10467d24fd651109ef22d374344954786049
        from evolvekit.status import build_status

        key, stamp = str(run_dir), _run_stamp(run_dir)
        with self.lock:
            cached = self._status_cache.get(key)
            if cached and cached[0] == stamp and not _stale(cached[1], cached[2]):
                return cached[1]
        built_at = time.monotonic()
        document = build_status(run_dir)
        if HELD_OPEN in (document.get("errors") or []):
            return document  # the view can be read again before any file changes
        with self.lock:
            self._status_cache[key] = (stamp, document, built_at)
        return document

    def tick_once(self) -> None:
        """One tick: launch the run that waits longest if nothing is active
        (one study at a time), then the scheduler's look at the campaigns
        (`scheduler.tick`, on the rehearsal clock while one is on). A fault in
        either is printed to stderr with its traceback, never raised; every
        line the scheduler says is printed to stdout -- the service's log --
        with the time it happened: `<rehearsal> rehearsal · <real> real · <line>`
        under the rehearsal clock, `<real> · <line>` otherwise."""
        from evolvekit.app import scheduler

        try:
            scheduler.launch_queued(self.home)  # `jobs.launch_queued`, under the scheduler's lock
        except Exception:  # noqa: BLE001 - the ticker must outlive a bad run directory
            traceback.print_exc(file=sys.stderr)
        try:
            clock = scheduler.clock_of(self.home)
            now = clock.now()
            said = scheduler.tick(self.home, now=now, speed=clock.speed)
        except Exception:  # noqa: BLE001 - nor a bad study or campaign
            traceback.print_exc(file=sys.stderr)
            return
        real = datetime.now().astimezone().isoformat(timespec="seconds")
        for line in said:
            when = f"{now.isoformat(timespec='seconds')} rehearsal · {real} real" if clock.simulated else real
            try:
                print(f"{when} · {line}", flush=True)
            except (UnicodeEncodeError, OSError):  # a console that cannot say it: the tick still happened
                traceback.print_exc(file=sys.stderr)

    def _tick(self) -> None:
        """Every `TICK_S`, `tick_once`."""
        while not self._stopping.wait(TICK_S):
            self.tick_once()

    def _start_ticker(self) -> None:
        if self._ticker is None or not self._ticker.is_alive():
            self._stopping.clear()
            self._ticker = threading.Thread(target=self._tick, name="evolvekit-app-ticker", daemon=True)
            self._ticker.start()

    def start(self) -> str:
        self._start_ticker()
        self._thread = threading.Thread(target=self._server.serve_forever, name="evolvekit-app", daemon=True)
        self._thread.start()
        return self.url

    def serve_forever(self) -> None:
        self._start_ticker()
        try:
            self._server.serve_forever()
        finally:
            self._stop_ticker()

    def _stop_ticker(self) -> None:
        self._stopping.set()
        if self._ticker is not None:
            self._ticker.join(timeout=TICK_S + 5)
            self._ticker = None

    def request_shutdown(self) -> None:
        """End `serve_forever` (or the thread `start` serves from), so its caller's `finally` runs:
        `POST /api/shutdown`. `shutdown` waits for the serving loop to end, so it runs on a thread of
        its own -- never the handler's, which that loop would be waiting on."""
        threading.Thread(target=self._server.shutdown, name="evolvekit-app-shutdown", daemon=True).start()

    def stop(self) -> None:
        self._stop_ticker()
        if self._thread is not None:
            self._server.shutdown()
            self._thread.join(timeout=5)
            self._thread = None
        self._server.server_close()
        clear_running(self.home.root, pid=os.getpid())


def route(method: str, pattern: str) -> Callable[[Callable[[Request], Any]], tuple[str, re.Pattern[str], Callable[[Request], Any]]]:
    """A routing-table entry; `{name}` in the pattern is one path segment."""
    compiled = re.compile(re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern))

    def entry(handle: Callable[[Request], Any]) -> tuple[str, re.Pattern[str], Callable[[Request], Any]]:
        return method, compiled, handle

    return entry
