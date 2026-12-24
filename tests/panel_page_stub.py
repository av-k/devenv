#!/usr/bin/env python3
"""A stand-in server for working on the panel's page alone.

    python3 tests/panel_page_stub.py [--port N] [--lang ru] [--error CODE] [--left-out N]

It serves the page's files with the headers of the real server, answers GET /api/state with
tests/fixtures/panel/state-example.json and applies the three writes in memory. With --error the next write gets
that error code of the API. --left-out says that the board left N items out. Every write is printed with its body.
"""

import argparse
import datetime
import http.server
import json
import pathlib
import re
import secrets

TESTS_DIR = pathlib.Path(__file__).resolve().parent
STATIC_DIR = TESTS_DIR.parent / "panel" / "devenv_panel" / "static"
STATE_FILE = TESTS_DIR / "fixtures" / "panel" / "state-example.json"

# Path -> (file name, content type). No path from a request reaches the disk.
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/static/theme.js": ("theme.js", "text/javascript; charset=utf-8"),
    "/static/strings.js": ("strings.js", "text/javascript; charset=utf-8"),
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
    "/static/icon.svg": ("icon.svg", "image/svg+xml"),
    "/static/icon-waiting.svg": ("icon-waiting.svg", "image/svg+xml"),
}
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}
TOKEN_HEADER = "X-Devenv-Panel-Token"
ERROR_STATUS = {"bad-request": 400, "forbidden": 403, "no-such-card": 404, "no-such-switch": 404,
                "card-changed": 409, "already-answered": 409, "not-answerable": 409, "session-not-connected": 409}
MAX_BODY_BYTES = 16 * 1024
ANSWER_KEYS = ("choice", "text", "seen")


class ApiError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def find_card(state, body):
    for entry in state["cards"]:
        if entry["start"] == body.get("start") and entry["id"] == body.get("card"):
            return entry
    raise ApiError("no-such-card")


def apply_answer(state, body):
    entry = find_card(state, body)
    card = entry["card"]
    if entry["state"] == "not-connected":
        raise ApiError("session-not-connected")
    if card["kind"] in ("stop", "host-run"):
        raise ApiError("not-answerable")
    if body.get("card_sha256") != entry["sha256"]:
        raise ApiError("card-changed")
    if entry["state"] != "open":
        raise ApiError("already-answered")
    content = {key: body[key] for key in ANSWER_KEYS if key in body}
    if not content:
        raise ApiError("bad-request")
    if "choice" in content:
        content["choice_label"] = card["options"][content["choice"] - 1]["label"]
    answered = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry["answer"] = {"format": 1, "card": entry["id"], "card_sha256": entry["sha256"], "answered": answered,
                       **content}
    entry["state"] = "sent"


def apply_later(state, body):
    find_card(state, body)["later"] = bool(body.get("later"))


def apply_switch(state, body):
    if body.get("id") not in state["switches"]:
        raise ApiError("no-such-switch")
    state["switches"][body["id"]] = bool(body.get("on"))
    for addon in state["addons"]:
        if addon["switch"] and addon["switch"]["id"] == body["id"]:
            addon["switch"]["on"] = bool(body.get("on"))


WRITES = {"/api/answer": apply_answer, "/api/later": apply_later, "/api/switch": apply_switch}


class StubHandler(http.server.BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def send(self, status, content_type, content):
        self.send_response(status)
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status, data):
        self.send(status, "application/json", json.dumps(data).encode())

    def check_caller(self, is_write):
        own = f"127.0.0.1:{self.server.server_port}"
        if not secrets.compare_digest(self.headers.get(TOKEN_HEADER, "").encode(), self.server.token.encode()):
            raise ApiError("forbidden")
        if self.headers.get("Host") != own or (is_write and self.headers.get("Origin") != f"http://{own}"):
            raise ApiError("forbidden")

    def read_body(self):
        length = self.headers.get("Content-Length", "")
        if self.headers.get("Content-Type") != "application/json" or not length.isdigit():
            raise ApiError("bad-request")
        if int(length) > MAX_BODY_BYTES:
            raise ApiError("bad-request")
        try:
            body = json.loads(self.rfile.read(int(length)))
        except ValueError:
            raise ApiError("bad-request") from None
        if not isinstance(body, dict):
            raise ApiError("bad-request")
        return body

    def do_GET(self):
        if self.path == "/api/state":
            try:
                self.check_caller(is_write=False)
            except ApiError as error:
                self.send_json(ERROR_STATUS[error.code], {"error": error.code})
                return
            self.send_json(200, self.server.state)
        elif self.path in STATIC_FILES:
            name, content_type = STATIC_FILES[self.path]
            content = (STATIC_DIR / name).read_bytes()
            if name == "index.html":
                content = content.replace(b"__LANG__", self.server.lang.encode())
            self.send(200, content_type, content)
        else:
            self.send_json(404, {"error": "not-found"})

    def do_POST(self):
        try:
            body = self.read_body()
            print(f"POST {self.path} {json.dumps(body, ensure_ascii=False)}", flush=True)
            self.check_caller(is_write=True)
            if self.path not in WRITES:
                raise ApiError("bad-request")
            if self.server.next_error:
                code, self.server.next_error = self.server.next_error, None
                raise ApiError(code)
            WRITES[self.path](self.server.state, body)
        except ApiError as error:
            print(f"  -> {error.code}", flush=True)
            self.send_json(ERROR_STATUS[error.code], {"error": error.code})
            return
        self.send_json(200, {"ok": True})


def language_code(text):
    if not re.fullmatch(r"[a-z]{2}", text):
        raise argparse.ArgumentTypeError("two small letters")
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=0, help="default: any free port")
    parser.add_argument("--lang", type=language_code, default="en")
    parser.add_argument("--error", choices=sorted(ERROR_STATUS), help="the answer to the next write")
    parser.add_argument("--left-out", type=int, default=0, help="items that the board left out")
    args = parser.parse_args()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), StubHandler)
    server.token = secrets.token_urlsafe(24)
    server.lang = args.lang
    server.next_error = args.error
    server.state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    server.state["board"]["left_out"] = args.left_out
    print(f"devenv panel: http://127.0.0.1:{server.server_port}/#t={server.token}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
