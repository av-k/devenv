"""The HTTP server of the owner panel: the page, its files and the API.

An answer steers an agent session, and the allowlist opens the network for all of them, also for the open ones. So a
request must come from the page that the owner opened: every call of the API carries the token of this run, `Host` is
the address of this server (a page of another site that points its own name at 127.0.0.1 has another one), and a write
carries the page's `Origin`.
"""

import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
from pathlib import Path
import re
import secrets
import socket
import socketserver
import sys
import threading
import time

from devenv_panel import allowlist, cards
from devenv_panel.output import to_json, where_it_failed
from devenv_panel.state import RequestRefused, encode_state
from devenv_panel.units import UNITS, check_registry

ADDRESS = "127.0.0.1"
STATIC_FOLDER = Path(__file__).resolve().parent / "static"
LANG_MARKER = b"__LANG__"
# Each stands alone on a line of index.html, once.
STYLES_MARKER = b"<!-- unit styles -->"
SCRIPTS_MARKER = b"<!-- unit scripts -->"

TOKEN_HEADER = "X-Devenv-Panel-Token"
TOKEN_BYTES = 32
CONNECTION_SECONDS = 5
# Connections that are served at the same time; one more is closed at once. A browser opens six to one address.
MAX_CONNECTIONS = 32
MAX_BODY_BYTES = 16 * 1024
# A path without an entry here takes at most MAX_BODY_BYTES.
BODY_LIMITS = {"/api/allowlist/check": allowlist.MAX_BODY_BYTES, "/api/allowlist/save": allowlist.MAX_BODY_BYTES,
               # The names of all sessions that one page can show.
               "/api/clear": 32 * 1024}
CONTENT_LENGTH_PATTERN = re.compile(r"[0-9]{1,8}")

HTML = "text/html; charset=utf-8"
JSON = "application/json; charset=utf-8"
JAVASCRIPT = "text/javascript; charset=utf-8"
CSS = "text/css; charset=utf-8"
CORE_FILES = {
    "/": ("index.html", HTML),
    "/static/ui.js": ("ui.js", JAVASCRIPT),
    "/static/app.js": ("app.js", JAVASCRIPT),
    "/static/theme.js": ("theme.js", JAVASCRIPT),
    "/static/strings.js": ("strings.js", JAVASCRIPT),
    "/static/style.css": ("style.css", CSS),
    "/static/icon.svg": ("icon.svg", "image/svg+xml"),
    "/static/icon-waiting.svg": ("icon-waiting.svg", "image/svg+xml"),
}
API_PREFIX = "/api/"
API_METHODS = {"/api/state": "GET", "/api/answer": "POST", "/api/later": "POST", "/api/switch": "POST",
               "/api/gh-auto": "POST", "/api/clear": "POST",
               "/api/allowlist": "GET", "/api/allowlist/check": "POST", "/api/allowlist/save": "POST",
               "/api/allowlist/apply": "POST"}

HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}

STATUS_BY_CODE = {
    "bad-request": 400, "forbidden": 403, "not-found": 404, "no-such-card": 404, "no-such-switch": 404,
    "no-such-session": 404, "description-changed": 404, "method-not-allowed": 405, "card-changed": 409,
    "already-answered": 409, "not-answerable": 409, "session-not-connected": 409, "no-gh-switch": 409,
    "allowlist-changed": 409, "allowlist-not-editable": 409, "allowlist-invalid": 409, "allowlist-too-large": 409,
    "allowlist-busy": 409, "apply-running": 409, "allowlist-not-written": 500, "internal": 500,
}


def new_token():
    return secrets.token_urlsafe(TOKEN_BYTES)


def static_files(registry):
    """The only files that can be served: {path of the request: (name in the static folder, content type)}."""
    check_registry(registry)
    files = dict(CORE_FILES)
    for unit in registry:
        files[f"/static/units/{unit.script}"] = (f"units/{unit.script}", JAVASCRIPT)
        if unit.style:
            files[f"/static/units/{unit.style}"] = (f"units/{unit.style}", CSS)
    return files


class PageFiles:
    """The files of the page in `folder`, with the units of `registry`. Raises ValueError when they are not complete."""

    def __init__(self, folder, registry, lang):
        self.folder = Path(folder)
        self._registry = registry
        self._lang = lang
        self._files = static_files(registry)
        for path in self._files:
            self._check(path)

    def __contains__(self, path):
        return path in self._files

    def read(self, path):
        """(content type, content) for the path of a request, which must be `in` this object."""
        name, content_type = self._files[path]
        content = (self.folder / name).read_bytes()
        return content_type, self._filled(content) if content_type == HTML else content

    def _check(self, path):
        file = self.folder / self._files[path][0]
        try:
            if file.is_file():
                self.read(path)
                return
        except OSError:
            pass
        raise ValueError(f"a file of the page is missing or cannot be read: {file}")

    def _filled(self, page):
        styles = [f'<link rel="stylesheet" href="/static/units/{unit.style}">' for unit in self._registry
                  if unit.style]
        scripts = [f'<script src="/static/units/{unit.script}" defer></script>' for unit in self._registry]
        page = _with_lines(page, STYLES_MARKER, styles)
        page = _with_lines(page, SCRIPTS_MARKER, scripts)
        return page.replace(LANG_MARKER, self._lang.encode("ascii"))


def _with_lines(page, marker, lines):
    """The page with `lines` in the place of the marker line."""
    page_lines = page.split(b"\n")
    places = [index for index, line in enumerate(page_lines) if line.strip() == marker]
    if len(places) != 1:
        raise ValueError(f"index.html must hold the line {marker.decode('ascii')} once")
    page_lines[places[0]:places[0] + 1] = [line.encode("ascii") for line in lines]
    return b"\n".join(page_lines)


class PanelServer(ThreadingHTTPServer):
    """Every connection has a thread of its own: a browser keeps spare connections open, and with one thread a
    connection that sends nothing held every other request until its time was over. The panel's own folder is still
    read and written by one request at a time (`one_at_a_time`), so two writes cannot mix; the units are read
    outside that lock, and the allowlist and its way to the open sessions have locks of their own. `port` 0 takes a
    free one. Raises ValueError for a page that is not complete.
    """

    # Another panel on the same port must fail, not share it.
    allow_reuse_port = False
    # A thread that waits for a slow client must not keep the program from ending.
    daemon_threads = True
    # With the default of 5, connections that come at the same time wait a second for their turn.
    request_queue_size = MAX_CONNECTIONS

    def __init__(self, panel, token, port, *, registry=UNITS, static_folder=STATIC_FOLDER,
                 connection_seconds=CONNECTION_SECONDS, max_connections=MAX_CONNECTIONS):
        self.panel = panel
        self.token = token
        self.page_files = PageFiles(static_folder, registry, panel.lang)
        self.connection_seconds = connection_seconds
        self.one_at_a_time = threading.Lock()
        self._free_connections = threading.BoundedSemaphore(max_connections)
        super().__init__((ADDRESS, port), _Handler)

    def process_request(self, request, client_address):
        if not self._free_connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            # No thread was started, so none gives the place back. Not for Ctrl-C: it can come when the thread runs and
            # gives the place back itself. The second return raised an error in place of Ctrl-C, and the panel went on.
            self._free_connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._free_connections.release()

    @property
    def host(self):
        return f"{ADDRESS}:{self.server_port}"

    @property
    def page_address(self):
        """With the token in the fragment, which a browser does not send."""
        return f"http://{self.host}/#t={self.token}"

    def server_bind(self):
        # HTTPServer asks the name service for the name of the address here, which can take seconds.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        """In place of a traceback. A client that went away is no error."""
        error = sys.exc_info()[1]
        if not isinstance(error, (ConnectionError, socket.timeout)):
            log_failure(error)


class _Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.timeout = self.server.connection_seconds
        super().setup()
        self.rfile.close()
        deadline = time.monotonic() + self.server.connection_seconds
        self.rfile = io.BufferedReader(_ReaderWithDeadline(self.connection, deadline))

    def do_GET(self):
        self._answer(self._get)

    def do_POST(self):
        self._answer(self._post)

    def send_error(self, code, message=None, explain=None):
        """What the base class refuses by itself: a method without a do_ function (501) and broken requests."""
        self._send_refusal("method-not-allowed" if code == 501 else "bad-request")

    def log_message(self, format, *arguments):
        """Nothing for a request: its text comes from the client, and the page asks every two seconds."""

    def _answer(self, respond):
        try:
            content_type, body = respond()
        except RequestRefused as refusal:
            self._send_refusal(refusal.code)
        except (ConnectionError, socket.timeout):
            raise
        except Exception as error:
            log_failure(error)
            self._send_refusal("internal")
        else:
            self._send(200, content_type, body)

    def _get(self):
        self._check_method("GET")
        self._check_sender()
        if self.path == "/api/state":
            return JSON, self._state()
        if self.path == "/api/allowlist" and self.server.panel.allowlist:
            return JSON, to_json(self.server.panel.allowlist.read())
        if self.path in self.server.page_files:
            return self._page_file()
        raise RequestRefused("not-found")

    def _state(self):
        panel = self.server.panel
        with self.server.one_at_a_time:
            core = panel.read_core()
        # Without the lock: a unit that takes long must not keep an answer of the owner waiting.
        return encode_state(panel.with_units(core))

    def _post(self):
        self._check_method("POST")
        self._check_sender()
        self._check_header("Origin", f"http://{self.server.host}")
        request = self._read_json_body(BODY_LIMITS.get(self.path, MAX_BODY_BYTES))
        panel = self.server.panel
        if self.path in ("/api/allowlist/check", "/api/allowlist/save") and panel.allowlist:
            call = panel.allowlist.save if self.path == "/api/allowlist/save" else panel.allowlist.check
            return JSON, to_json({"ok": True, **call(request)})
        if self.path == "/api/allowlist/apply" and panel.applier:
            panel.applier.start(request)
            return JSON, to_json({"ok": True})
        writes = {"/api/answer": panel.answer, "/api/later": panel.set_later, "/api/switch": panel.set_switch,
                  "/api/gh-auto": panel.set_gh_auto, "/api/clear": panel.clear}
        if self.path not in writes:
            raise RequestRefused("not-found")
        with self.server.one_at_a_time:
            answer = writes[self.path](request)
        return JSON, to_json({"ok": True, **(answer or {})})

    def _check_method(self, method):
        allowed = "GET" if self.path in self.server.page_files else API_METHODS.get(self.path, method)
        if method != allowed:
            raise RequestRefused("method-not-allowed")

    def _check_sender(self):
        self._check_header("Host", self.server.host)
        if self.path.startswith(API_PREFIX):
            self._check_header(TOKEN_HEADER, self.server.token)

    def _check_header(self, name, expected):
        """Exactly one header with exactly this value."""
        given = self.headers.get_all(name, [])
        if len(given) != 1 or not hmac.compare_digest(given[0].encode("utf-8", "replace"), expected.encode("utf-8")):
            raise RequestRefused("forbidden")

    def _read_json_body(self, most_bytes):
        lengths = self.headers.get_all("Content-Length", [])
        content_types = self.headers.get_all("Content-Type", [])
        if len(content_types) != 1 or content_types[0].partition(";")[0].strip().lower() != "application/json":
            raise RequestRefused("bad-request")
        if len(lengths) != 1 or not CONTENT_LENGTH_PATTERN.fullmatch(lengths[0]) or int(lengths[0]) > most_bytes:
            raise RequestRefused("bad-request")
        if "Transfer-Encoding" in self.headers:
            raise RequestRefused("bad-request")
        body = self.rfile.read(int(lengths[0]))
        request, errors = cards.parse_json_object(body, most_bytes)
        if len(body) != int(lengths[0]) or errors:
            raise RequestRefused("bad-request")
        return request

    def _page_file(self):
        try:
            return self.server.page_files.read(self.path)
        except FileNotFoundError:
            raise RequestRefused("not-found") from None

    def _send_refusal(self, code):
        self._send(STATUS_BY_CODE[code], JSON, to_json({"error": code}))

    def _send(self, status, content_type, body):
        self.connection.settimeout(self.server.connection_seconds)
        self.close_connection = True
        # The base class takes a broken request for HTTP/0.9 and would send no status and no headers.
        self.request_version = self.protocol_version
        # Not send_response: it adds the version of Python.
        self.send_response_only(status)
        for name, value in HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


class _ReaderWithDeadline(io.RawIOBase):
    """Reads a socket until a moment. The timeout of a socket starts again with every byte, so a client that sends
    one byte at a time would hold the next request for hours."""

    def __init__(self, connection, deadline):
        super().__init__()
        self._connection = connection
        self._deadline = deadline

    def readable(self):
        return True

    def readinto(self, buffer):
        left = self._deadline - time.monotonic()
        if left <= 0:
            raise socket.timeout("the request took too long")
        self._connection.settimeout(left)
        return self._connection.recv_into(buffer)


def log_failure(error):
    print(f"devenv panel: a request failed: {where_it_failed(error)}", file=sys.stderr, flush=True)
