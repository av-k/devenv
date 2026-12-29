#!/usr/bin/env python3
"""A stand-in server for working on the panel's page alone.

    python3 tests/panel_page_stub.py [--port N] [--lang ru] [--error CODE] [--left-out N]

It serves the page's files with the headers of the real server, answers GET /api/state with
tests/fixtures/panel/state-example.json and applies the writes in memory. The allowlist is a real one, in a
folder that goes away at the end; no session gets it, and the result is that of allowlist-apply.json. With --error
the next write gets that error code of the API. --left-out says that the Conveyor left N items out. Every write is
printed with its body.
"""

import argparse
import datetime
import http.server
import json
import pathlib
import re
import secrets
import sys
import tempfile

TESTS_DIR = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(TESTS_DIR.parent / "panel"))

from devenv_panel.allowlist import ERROR_CODES, Allowlist  # noqa: E402
from devenv_panel.server import BODY_LIMITS, STATIC_FOLDER, STATUS_BY_CODE, PageFiles  # noqa: E402
from devenv_panel.state import RequestRefused  # noqa: E402
from devenv_panel.units import UNITS  # noqa: E402
from panel_demo_state import DEMO_ALLOWLIST  # noqa: E402

STATE_FILE = TESTS_DIR / "fixtures" / "panel" / "state-example.json"
APPLY_FILE = TESTS_DIR / "fixtures" / "panel" / "allowlist-apply.json"

SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}
TOKEN_HEADER = "X-Devenv-Panel-Token"
ERROR_STATUS = {"bad-request": 400, "forbidden": 403, "no-such-card": 404, "no-such-switch": 404,
                "no-such-session": 404, "description-changed": 404, "no-gh-switch": 409,
                "card-changed": 409, "already-answered": 409, "not-answerable": 409, "session-not-connected": 409,
                **{code: STATUS_BY_CODE[code] for code in ERROR_CODES}}
MAX_BODY_BYTES = 16 * 1024
ANSWER_KEYS = ("choice", "text", "seen")


class ApiError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def show_apply(state, body):
    state["allowlist_apply"] = {**json.loads(APPLY_FILE.read_text(encoding="utf-8")), "digest": body.get("digest")}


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
    switch_id, on, seen = map(body.get, ("id", "on", "seen"))
    needs_seen = on is not None and switch_id != "inbox"
    if (set(body) != ({"id", "on", "seen"} if needs_seen else {"id", "on"}) or type(on) not in (bool, type(None))
            or (on is None and switch_id == "inbox")
            or (needs_seen and not re.fullmatch(r"[0-9a-f]{64}", str(seen)))):
        raise ApiError("bad-request")
    addons = state["units"]["addons"]["data"]
    addon = next((addon for addon in addons if addon["switch"] and addon["switch"]["id"] == switch_id), None)
    if addon is None or (needs_seen and addon["switch"]["digest"] is None):
        raise ApiError("no-such-switch")
    if needs_seen and seen != addon["switch"]["digest"]:
        raise ApiError("description-changed")
    if addon["source"] == "stored":
        addons.remove(addon)
    addon["switch"].update(on=on, changed=False)
    state["switches"].pop(switch_id, None)
    if on is not None:
        state["switches"][switch_id] = on


def apply_gh_auto(state, body):
    session = next((session for session in state["sessions"] if session["start"] == body.get("start")), None)
    if session is None:
        raise ApiError("no-such-session")
    if body.get("on") and session["gh_auto"] is None:
        raise ApiError("no-gh-switch")
    if body.get("on") and not session["connected"]:
        raise ApiError("session-not-connected")
    session["gh_auto"] = bool(body.get("on"))


def apply_clear(state, body):
    connected = [session["start"] for session in state["sessions"] if session["connected"]]
    cleared = set(body.get("starts", ())) - set(connected)
    for key in ("sessions", "cards"):
        state[key] = [entry for entry in state[key] if entry["start"] not in cleared]
    return {"not_cleared": [{"start": start, "error": "session-connected"} for start in body.get("starts", ())
                            if start in connected]}


WRITES = {"/api/answer": apply_answer, "/api/later": apply_later, "/api/switch": apply_switch,
          "/api/gh-auto": apply_gh_auto, "/api/clear": apply_clear}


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
        if int(length) > BODY_LIMITS.get(self.path, MAX_BODY_BYTES):
            raise ApiError("bad-request")
        try:
            body = json.loads(self.rfile.read(int(length)))
        except ValueError:
            raise ApiError("bad-request") from None
        if not isinstance(body, dict):
            raise ApiError("bad-request")
        return body

    def do_GET(self):
        allowlist = self.server.allowlist
        if self.path == "/api/state" or self.path == "/api/allowlist" and allowlist:
            try:
                self.check_caller(is_write=False)
            except ApiError as error:
                self.send_json(ERROR_STATUS[error.code], {"error": error.code})
                return
            if self.path == "/api/allowlist":
                self.send_json(200, allowlist.read())
            else:
                self.send_json(200, {**self.server.state, "allowlist": allowlist and allowlist.summary()})
        elif self.path in self.server.page_files:
            self.send(200, *self.server.page_files.read(self.path))
        else:
            self.send_json(404, {"error": "not-found"})

    def do_POST(self):
        try:
            body = self.read_body()
            print(f"POST {self.path} {json.dumps(body, ensure_ascii=False)}", flush=True)
            self.check_caller(is_write=True)
            writes = {**WRITES, **self.server.allowlist_writes}
            if self.path not in writes:
                raise ApiError("bad-request")
            if self.server.next_error:
                code, self.server.next_error = self.server.next_error, None
                raise ApiError(code)
            answer = writes[self.path](self.server.state, body)
        except (ApiError, RequestRefused) as error:
            print(f"  -> {error.code}", flush=True)
            self.send_json(ERROR_STATUS[error.code], {"error": error.code})
            return
        self.send_json(200, {"ok": True, **(answer or {})})


def language_code(text):
    if not re.fullmatch(r"[a-z]{2}", text):
        raise argparse.ArgumentTypeError("two small letters")
    return text


def make_server(port, lang, static_folder=STATIC_FOLDER, next_error=None, left_out=0, allowlist=None):
    page_files = PageFiles(static_folder, UNITS, lang)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), StubHandler)
    server.token = secrets.token_urlsafe(24)
    server.page_files = page_files
    server.next_error = next_error
    server.allowlist = allowlist
    server.allowlist_writes = {} if allowlist is None else {
        "/api/allowlist/check": lambda state, body: allowlist.check(body),
        "/api/allowlist/save": lambda state, body: allowlist.save(body),
        "/api/allowlist/apply": show_apply}
    server.state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    server.state["units"]["conveyor"]["data"]["left_out"] = left_out
    return server


def demo_allowlist(root):
    """A list with an old mistake, as the panel would show one of the owner."""
    file, own_folder = root / "allowlist.txt", root / "state"
    file.write_text(DEMO_ALLOWLIST, encoding="utf-8")
    own_folder.mkdir(mode=0o700)
    return Allowlist(str(file), workspace=str(root / "workspace"), own_folder=str(own_folder),
                     clone_file=str(TESTS_DIR.parent / "allowlist.txt"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=0, help="default: any free port")
    parser.add_argument("--lang", type=language_code, default="en")
    parser.add_argument("--error", choices=sorted(ERROR_STATUS), help="the answer to the next write")
    parser.add_argument("--left-out", type=int, default=0, help="items that the Conveyor left out")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as folder:
        try:
            server = make_server(args.port, args.lang, next_error=args.error, left_out=args.left_out,
                                 allowlist=demo_allowlist(pathlib.Path(folder).resolve()))
        except ValueError as error:
            sys.exit(f"the page is not complete: {error}")
        print(f"devenv panel: http://127.0.0.1:{server.server_port}/#t={server.token}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
