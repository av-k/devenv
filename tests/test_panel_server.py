#!/usr/bin/env python3
"""Run with python3 tests/test_panel_server.py. The HTTP server of the panel, on a free port in this process, and the
start checks of the devenv-panel program."""

import contextlib
import fcntl
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import allowlist, apply, cards, server, state  # noqa: E402
from devenv_panel.units import UNITS, Unit  # noqa: E402
from panel_demo_state import HOST_RUN_CARD, PANEL, RECORDER, SLUG, FakeState, write_page_files  # noqa: E402
import panel_page_stub  # noqa: E402

EXAMPLES = REPOSITORY / "tests" / "fixtures" / "panel"
CARD_ID = "q-20261224T120512Z-3fa9c1d2"
TOKEN = "the-token-of-this-test"
CLIENT_SECONDS = 20
REFUSAL_SECONDS = 10
SHORT_CONNECTION_SECONDS = 0.5
# For what must come at once. A test that waits for another thread fails after it and does not hang.
WAIT_SECONDS = 3
BOARD = {"read_at": "2026-12-24T12:29:58Z", "tickets_total": 0, "tickets_without_state": 0, "left_out": 0,
         "stations": []}
INBOX = {"id": "inbox", "source": "panel", "title": {}, "what": {}, "agents": [], "configured": {}, "order": 0,
         "switch": {"id": "inbox", "on": True, "changed": False, "digest": None}, "status": None,
         "not_reported": None, "reports_left_out": False, "warnings": []}
WRITES = ("/api/switch", "/api/gh-auto", "/api/clear")
LIST_TEXT = "# --- Shop ---\nshop.example.com\n"
FAKE_UNITS = (
    Unit(id="conveyor", script="conveyor.js", read=lambda context: (BOARD, []), most_bytes=1024),
    Unit(id="addons", script="addons.js", read=lambda context: ([INBOX], []), most_bytes=1024),
)
FIXED_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}
# A card, its answer and the texts by language have keys of their own; the board reader has its own tests.
FREE_KEYS = ("card", "answer", "title", "what", "configured", "host_command", "switch", "switches", "stations")


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_bytes())


def shape(value):
    """The key sets of the fixed parts, down to the first entry of every list."""
    if isinstance(value, dict):
        return {key: "free" if key in FREE_KEYS else shape(inner) for key, inner in value.items()}
    if isinstance(value, list):
        return [shape(value[0])] if value and isinstance(value[0], dict) else "list"
    return "value"


def write_docker(folder, script):
    """A stand-in that runs these lines of sh with the real PATH."""
    docker = folder / "docker"
    docker.write_text(f"#!/bin/sh\nPATH={shlex.quote(os.environ['PATH'])}\n{script}\n")
    docker.chmod(0o755)
    if not os.access(docker, os.X_OK):
        raise unittest.SkipTest("no program starts from the temporary folder here (noexec)")


def wait_for(is_so):
    end = time.monotonic() + CLIENT_SECONDS
    while not is_so():
        if time.monotonic() > end:
            raise AssertionError("it does not happen")
        time.sleep(0.02)


class ServerTestCase(unittest.TestCase):
    client_seconds = CLIENT_SECONDS
    connection_seconds = server.CONNECTION_SECONDS
    max_connections = server.MAX_CONNECTIONS

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = FakeState(folder.name)
        self.addCleanup(self.state.close)
        self.session = self.state.start_session()
        static = write_page_files(Path(folder.name) / "static", UNITS)
        self.server = server.PanelServer(self.new_panel(), TOKEN, 0, static_folder=static,
                                         connection_seconds=self.connection_seconds,
                                         max_connections=self.max_connections)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.address = f"127.0.0.1:{self.server.server_port}"

    def new_panel(self):
        self.state.allowlist.write_text(LIST_TEXT)
        listed = allowlist.Allowlist(str(self.state.allowlist), workspace=str(self.state.workspace),
                                     own_folder=str(self.state.folder), clone_file=str(REPOSITORY / "allowlist.txt"))
        return state.Panel(str(self.state.folder), str(self.state.workspace), lang="ru", units=FAKE_UNITS,
                           allowlist=listed, applier=apply.Applier(listed))

    def request(self, method, path, body=None, **headers):
        """Sends the headers of the page, changed by `headers` (with - for _): None leaves one out, a list repeats it.
        Returns (status, headers, body)."""
        sent = {"Host": self.address, "X-Devenv-Panel-Token": TOKEN}
        if method == "POST":
            sent.update({"Origin": f"http://{self.address}", "Content-Type": "application/json",
                         "Content-Length": str(len(body or b""))})
        sent.update({name.replace("_", "-"): value for name, value in headers.items()})
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=self.client_seconds)
        with contextlib.closing(connection):
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for name, value in sent.items():
                for one in value if isinstance(value, list) else [value]:
                    if one is not None:
                        connection.putheader(name, one)
            connection.endheaders(body)
            response = connection.getresponse()
            return response.status, response.headers, response.read()

    def post(self, path, content, **headers):
        """Returns (status, the object of the answer)."""
        body = content if isinstance(content, bytes) else json.dumps(content).encode()
        status, _, answer = self.request("POST", path, body, **headers)
        return status, json.loads(answer)

    def read_state(self):
        return json.loads(self.request("GET", "/api/state")[2])

    def put_card(self, name="card-choice"):
        """Returns the part of a request that names this card."""
        raw = json.dumps({**example(name), "id": CARD_ID}).encode()
        (self.session.cards / f"{CARD_ID}.json").write_bytes(raw)
        return {"start": self.session.start, "card": CARD_ID, "card_sha256": cards.card_digest(raw)}

    def first_line_for(self, sent):
        """The first line of the answer to these bytes and the end of the stream after them."""
        with socket.create_connection(("127.0.0.1", self.server.server_port), CLIENT_SECONDS) as connection:
            connection.sendall(sent)
            connection.shutdown(socket.SHUT_WR)
            return connection.makefile("rb").readline()


class SenderTest(ServerTestCase):
    def assert_forbidden(self, method, path, **headers):
        status, _, body = self.request(method, path, b"{}" if method == "POST" else None, **headers)
        self.assertEqual((status, json.loads(body)), (403, {"error": "forbidden"}))

    def test_should_refuse_a_wrong_or_missing_token(self):
        for token in (None, "", "wrong", TOKEN + "x", "\u00e9", [TOKEN, TOKEN]):
            with self.subTest(token=token):
                self.assert_forbidden("GET", "/api/state", X_Devenv_Panel_Token=token)

    def test_should_refuse_a_write_without_a_token(self):
        for path in WRITES:
            with self.subTest(path=path):
                self.assert_forbidden("POST", path, X_Devenv_Panel_Token=None)

    def test_should_refuse_another_host(self):
        port = self.server.server_port
        for host in (None, "127.0.0.1", f"localhost:{port}", f"evil.example:{port}", "127.0.0.1:1",
                     [self.address, self.address]):
            with self.subTest(host=host):
                self.assert_forbidden("GET", "/api/state", Host=host)

    def test_should_refuse_another_host_for_the_page(self):
        self.assert_forbidden("GET", "/", Host="evil.example")
        for path in WRITES:
            self.assert_forbidden("POST", path, Host="evil.example")

    def test_should_refuse_a_write_without_the_exact_origin(self):
        for origin in (None, "null", "http://evil.example", f"https://{self.address}", f"http://{self.address}/",
                       f"http://localhost:{self.server.server_port}"):
            for path in WRITES:
                with self.subTest(origin=origin, path=path):
                    self.assert_forbidden("POST", path, Origin=origin)

    def test_should_need_no_token_for_the_page(self):
        self.assertEqual(self.request("GET", "/", X_Devenv_Panel_Token=None)[0], 200)


class RequestFormTest(ServerTestCase):
    switch_on = b'{"id": "inbox", "on": true}'

    def assert_bad_request(self, body, **headers):
        self.assertEqual(self.post("/api/switch", body, **headers), (400, {"error": "bad-request"}))

    def test_should_refuse_another_content_type(self):
        for content_type in (None, "text/plain", "application/x-www-form-urlencoded", "application/jsonx"):
            with self.subTest(content_type=content_type):
                self.assert_bad_request(self.switch_on, Content_Type=content_type)

    def test_should_refuse_a_content_length_that_is_not_one_number(self):
        length = str(len(self.switch_on))
        for given in (None, "", "x", "-1", f"+{length}", "2_7", [length, length]):
            with self.subTest(given=given):
                self.assert_bad_request(self.switch_on, Content_Length=given)

    def test_should_refuse_a_body_over_the_limit(self):
        self.assert_bad_request(self.switch_on + b" " * server.MAX_BODY_BYTES)

    def test_should_refuse_a_transfer_encoding(self):
        self.assert_bad_request(self.switch_on, Transfer_Encoding="chunked")

    def test_should_refuse_a_body_that_is_not_one_json_object(self):
        for body in (b"", b"[]", b"{", b"{} {}", b"\xff", b'{"id": "inbox", "id": "inbox", "on": true}'):
            with self.subTest(body=body):
                self.assert_bad_request(body)

    def test_should_refuse_a_body_shorter_than_its_length(self):
        head = (f"POST /api/switch HTTP/1.1\r\nHost: {self.address}\r\nX-Devenv-Panel-Token: {TOKEN}\r\n"
                f"Origin: http://{self.address}\r\nContent-Type: application/json\r\nContent-Length: 500\r\n\r\n")
        self.assertIn(b" 400 ", self.first_line_for(head.encode() + self.switch_on))

    def test_should_take_a_content_type_with_a_charset(self):
        status, _ = self.post("/api/switch", self.switch_on, Content_Type="application/json; charset=utf-8")
        self.assertEqual(status, 200)

    def test_should_refuse_other_methods(self):
        for method in ("OPTIONS", "HEAD", "PUT", "DELETE", "PATCH", "TRACE", "get"):
            with self.subTest(method=method):
                self.assertEqual(self.request(method, "/api/state")[0], 405)

    def test_should_refuse_the_method_of_another_call(self):
        for method, path in (("GET", "/api/answer"), ("POST", "/api/state"), ("POST", "/")):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.request(method, path, b"{}" if method == "POST" else None)[0], 405)

    def test_should_answer_a_broken_request_line_with_400(self):
        self.assertIn(b" 400 ", self.first_line_for(b"GET / HTTP/x\r\n\r\n"))

    def test_should_answer_too_many_headers_with_400(self):
        self.assertIn(b" 400 ", self.first_line_for(b"GET / HTTP/1.1\r\n" + b"X-A: b\r\n" * 200 + b"\r\n"))


class AnswersTest(ServerTestCase):
    def test_should_let_as_many_connections_wait_as_it_serves(self):
        self.assertEqual(self.server.request_queue_size, server.MAX_CONNECTIONS)

    def test_should_give_404_for_a_path_outside_the_table(self):
        for path in ("/static/../server.py", "/static/%2e%2e/server.py", "/static/", "/static/x.js", "/index.html",
                     "/api/other", "/?x=1", "/../../etc/passwd", "http://evil.example/"):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)

    def test_should_give_404_for_a_write_to_an_unknown_path(self):
        self.assertEqual(self.post("/api/other", {})[0], 404)

    def test_should_give_404_for_a_page_file_that_is_missing(self):
        (self.server.page_files.folder / "style.css").unlink()
        self.assertEqual(self.request("GET", "/static/style.css")[0], 404)

    def test_should_put_the_language_into_the_page(self):
        self.assertTrue(self.request("GET", "/")[2].startswith(b'<html lang="ru">\n'))

    def test_should_send_a_script_with_its_content_type(self):
        headers = self.request("GET", "/static/app.js")[1]
        self.assertEqual(headers["Content-Type"], "text/javascript; charset=utf-8")

    def test_should_send_the_fixed_headers_with_every_answer(self):
        for method, path, token in (("GET", "/", TOKEN), ("GET", "/api/state", TOKEN), ("GET", "/api/state", "x"),
                                    ("GET", "/none", TOKEN), ("OPTIONS", "/api/state", TOKEN)):
            with self.subTest(method=method, path=path):
                headers = self.request(method, path, X_Devenv_Panel_Token=token)[1]
                self.assertEqual({name: headers[name] for name in FIXED_HEADERS}, FIXED_HEADERS)

    def test_should_not_name_its_software(self):
        headers = self.request("GET", "/")[1]
        self.assertEqual((headers["Server"], headers["Date"]), (None, None))

    def test_should_send_the_icon_of_a_waiting_question(self):
        (self.server.page_files.folder / "icon-waiting.svg").write_text("<svg/>")
        status, headers, body = self.request("GET", "/static/icon-waiting.svg")
        self.assertEqual((status, headers["Content-Type"], body), (200, "image/svg+xml", b"<svg/>"))

    def test_should_serve_the_same_page_files_in_the_stand_in(self):
        stub = panel_page_stub.make_server(0, "ru", static_folder=self.server.page_files.folder)
        self.addCleanup(stub.server_close)
        thread = threading.Thread(target=stub.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, WAIT_SECONDS)
        self.addCleanup(stub.shutdown)
        for path in server.static_files(UNITS):
            with self.subTest(path=path):
                _, headers, body = self.request("GET", path)
                connection = http.client.HTTPConnection("127.0.0.1", stub.server_port, timeout=CLIENT_SECONDS)
                with contextlib.closing(connection):
                    connection.request("GET", path)
                    response = connection.getresponse()
                    self.assertEqual((response.status, response.headers["Content-Type"], response.read()),
                                     (200, headers["Content-Type"], body))

    def test_should_apply_a_switch_in_the_stand_in_as_the_panel_does(self):
        stand_in = example("state-example")
        digests = {entry["id"]: entry["switch"]["digest"] for entry in stand_in["units"]["addons"]["data"]
                   if entry["switch"]}
        for request in ({"id": "baseline", "on": True, "seen": digests["baseline"]},
                        {"id": "reports", "on": False, "seen": digests["reports"]}, {"id": "baseline", "on": None},
                        {"id": "old-tool", "on": None}):
            panel_page_stub.apply_switch(stand_in, request)
        shown = {entry["id"]: entry["switch"] for entry in stand_in["units"]["addons"]["data"] if entry["switch"]}
        self.assertEqual(stand_in["switches"], {"inbox": True, "reports": False})
        self.assertEqual((shown["baseline"], shown["reports"]),
                         ({"id": "baseline", "on": None, "changed": False, "digest": digests["baseline"]},
                          {"id": "reports", "on": False, "changed": False, "digest": digests["reports"]}))
        self.assertNotIn("old-tool", [entry["id"] for entry in stand_in["units"]["addons"]["data"]])
        stand_in = example("state-example")
        other = "0" * 64
        for code, request in (("no-such-switch", {"id": "selftest", "on": True, "seen": other}),
                              ("no-such-switch", {"id": "old-tool", "on": True, "seen": other}),
                              ("description-changed", {"id": "baseline", "on": True, "seen": other}),
                              ("bad-request", {"id": "baseline", "on": True}),
                              ("bad-request", {"id": "baseline", "on": True, "seen": "0"}),
                              ("bad-request", {"id": "baseline", "on": None, "seen": other}),
                              ("bad-request", {"id": "inbox", "on": True, "seen": other}),
                              ("bad-request", {"id": "inbox", "on": None}), ("bad-request", {"id": "inbox", "on": 1})):
            with self.subTest(request=request), self.assertRaisesRegex(panel_page_stub.ApiError, code):
                panel_page_stub.apply_switch(stand_in, request)

    def test_should_have_every_file_of_the_page_in_its_folder(self):
        server.PageFiles(server.STATIC_FOLDER, UNITS, "en")

    def test_should_load_every_file_of_the_page_that_the_html_names(self):
        html = (server.STATIC_FOLDER / "index.html").read_text()
        named = set(re.findall(r'(?:src|href)="([^"]+)"', html))
        self.assertEqual(named - set(server.static_files(UNITS)), set())

    def test_should_never_send_a_cors_header(self):
        headers = self.request("OPTIONS", "/api/state", Origin="http://evil.example",
                               Access_Control_Request_Method="GET")[1]
        self.assertEqual([name for name in headers if name.lower().startswith("access-control")], [])

    def test_should_give_a_failure_as_500_without_its_text(self):
        def fail():
            raise RuntimeError("SECRET")
        self.server.panel.read_core = fail
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            status, _, body = self.request("GET", "/api/state")
        self.assertEqual((status, json.loads(body)), (500, {"error": "internal"}))
        self.assertNotIn("SECRET", log.getvalue())


class ApiTest(ServerTestCase):
    def test_should_give_the_state_with_exactly_the_keys_of_the_example_file(self):
        self.put_card()
        note = {**example("closing-taken"), "card": CARD_ID}
        (self.session.done / f"{CARD_ID}.json").write_text(json.dumps(note))
        (self.session.cards / "notes.txt").touch()
        self.assertEqual(shape(self.read_state()), shape(example("state-example")))

    def test_should_give_the_state_with_a_file_name_that_is_not_utf8(self):
        with open(os.fsencode(self.session.cards) + b"/bad\xff", "w"):
            pass
        self.assertEqual(self.read_state()["notices"][0]["file"], "cards/bad\ufffd")

    def test_should_give_strict_json_for_an_answer_file_with_a_huge_number(self):
        def not_json(name):
            raise ValueError(name)
        request = self.put_card()
        (self.session.answers / f"{CARD_ID}.json").write_text(
            f'{{"format":1,"card":"{CARD_ID}","card_sha256":"{request["card_sha256"]}",'
            '"answered":"2026-12-24T12:00:00Z","text":1e999}')
        entry = json.loads(self.request("GET", "/api/state")[2], parse_constant=not_json)["cards"][0]
        self.assertEqual((entry["state"], entry["answer"]), ("changed", None))

    def test_should_write_an_answer_file_of_mode_0600(self):
        status = self.post("/api/answer", {**self.put_card(), "choice": 1})
        mode = stat.S_IMODE((self.session.answers / f"{CARD_ID}.json").stat().st_mode)
        self.assertEqual((status, mode), ((200, {"ok": True}), 0o600))

    def test_should_refuse_a_second_answer(self):
        request = {**self.put_card(), "choice": 1}
        self.post("/api/answer", request)
        self.assertEqual(self.post("/api/answer", request), (409, {"error": "already-answered"}))

    def test_should_refuse_an_old_digest(self):
        request = {**self.put_card(), "card_sha256": "0" * 64, "choice": 1}
        self.assertEqual(self.post("/api/answer", request), (409, {"error": "card-changed"}))

    def test_should_refuse_an_answer_to_a_stop_card(self):
        request = {**self.put_card("card-stop"), "text": "yes"}
        self.assertEqual(self.post("/api/answer", request), (409, {"error": "not-answerable"}))

    def test_should_refuse_an_answer_to_a_session_that_is_not_connected(self):
        request = {**self.put_card(), "choice": 1}
        self.session.disconnect()
        self.assertEqual(self.post("/api/answer", request), (409, {"error": "session-not-connected"}))

    def test_should_refuse_an_answer_to_a_card_that_is_gone(self):
        request = {"start": self.session.start, "card": CARD_ID, "card_sha256": "0" * 64, "choice": 1}
        self.assertEqual(self.post("/api/answer", request), (404, {"error": "no-such-card"}))

    def test_should_put_a_card_off(self):
        request = self.put_card()
        status = self.post("/api/later", {"start": request["start"], "card": request["card"], "later": True})
        self.assertEqual((status, self.read_state()["cards"][0]["later"]), ((200, {"ok": True}), True))

    def test_should_write_the_switch_into_the_settings_file(self):
        self.post("/api/switch", {"id": "inbox", "on": False})
        settings = json.loads((self.state.folder / "settings" / "addons.json").read_bytes())
        self.assertEqual(settings["switches"], {"inbox": False})

    def test_should_set_the_switch_of_a_description_and_take_it_back(self):
        folder = self.state.workspace / ".agents" / "addons"
        folder.mkdir(parents=True)
        (folder / "tool.conf").write_text("switch=yes\n")
        seen = {"seen": hashlib.sha256(b"switch=yes\n").hexdigest()}
        shown = []
        for on, given in ((True, seen), (False, seen), (None, {})):
            self.assertEqual(self.post("/api/switch", {"id": "tool", "on": on, **given}), (200, {"ok": True}))
            shown.append(self.read_state()["switches"])
        self.assertEqual(shown, [{"inbox": True, "tool": True}, {"inbox": True, "tool": False}, {"inbox": True}])

    def test_should_refuse_to_take_the_value_of_the_inbox_away(self):
        self.assertEqual(self.post("/api/switch", {"id": "inbox", "on": None}), (400, {"error": "bad-request"}))

    def test_should_refuse_an_unknown_switch(self):
        self.assertEqual(self.post("/api/switch", {"id": "other", "on": False, "seen": "0" * 64}),
                         (404, {"error": "no-such-switch"}))

    def test_should_refuse_a_click_on_a_description_that_was_not_shown(self):
        folder = self.state.workspace / ".agents" / "addons"
        folder.mkdir(parents=True)
        (folder / "tool.conf").write_text("switch=yes\n")
        self.assertEqual(self.post("/api/switch", {"id": "tool", "on": True, "seen": "0" * 64}),
                         (404, {"error": "description-changed"}))
        self.assertEqual(self.read_state()["switches"], {"inbox": True})


class GhSwitchTest(ServerTestCase):
    def setUp(self):
        super().setUp()
        self.claude = self.state.start_session("claude", number=2, has_gh_switch=True)

    def turn(self, on, session=None):
        return self.post("/api/gh-auto", {"start": (session or self.claude).start, "on": on})

    def shown(self):
        return {entry["start"]: entry["gh_auto"] for entry in self.read_state()["sessions"]}

    def test_should_turn_the_permission_of_one_session_on_and_off(self):
        other = self.state.start_session("claude", number=3, has_gh_switch=True)
        permission = self.claude.answers / "gh-auto.json"
        for on in (True, True, False, False):
            self.assertEqual(self.turn(on), (200, {"ok": True}))
            self.assertEqual(self.shown(), {self.session.start: None, self.claude.start: on, other.start: False})
            self.assertEqual(json.loads(permission.read_text()) if on else permission.exists(), on and {"format": 1})
        self.assertEqual(list(self.claude.answers.iterdir()), [])

    def test_should_have_the_switch_at_a_shell_where_the_owner_starts_claude(self):
        shell = self.state.start_session("shell", has_gh_switch=True)
        self.assertIs(self.shown()[shell.start], False)
        self.assertEqual(self.turn(True, shell), (200, {"ok": True}))
        self.assertIs(self.shown()[shell.start], True)

    def test_should_give_no_permission_to_a_session_without_the_switch(self):
        codex = self.state.start_session("codex", has_gh_switch=True)
        for session in (self.session, codex):
            self.assertEqual(self.turn(True, session), (409, {"error": "no-gh-switch"}))
            self.assertEqual(list(session.answers.iterdir()), [])
            self.assertIsNone(self.shown()[session.start])

    def test_should_give_a_lost_session_no_permission_and_take_the_one_it_has(self):
        self.turn(True)
        self.claude.disconnect()
        # Without a card, so only the permission keeps it on the page.
        self.assertIs(self.shown()[self.claude.start], True)
        self.assertEqual(self.turn(True), (409, {"error": "session-not-connected"}))
        self.assertEqual(self.turn(False), (200, {"ok": True}))
        self.assertNotIn(self.claude.start, self.shown())

    def test_should_refuse_what_is_no_press_of_the_switch(self):
        start = self.claude.start
        for content in ({"start": start}, {"start": start, "on": 1}, {"start": start, "on": None}, {"on": True},
                        {"start": "../x", "on": True}, {"start": start, "on": True, "until": 5}):
            with self.subTest(content=content):
                self.assertEqual(self.post("/api/gh-auto", content), (400, {"error": "bad-request"}))
        gone = {"start": "devenv-x.20261224T120000Z.00000000", "on": True}
        self.assertEqual(self.post("/api/gh-auto", gone), (404, {"error": "no-such-session"}))


class ClearTest(ServerTestCase):
    def setUp(self):
        super().setUp()
        self.archive = self.state.folder / "owner" / "cleared-cards"
        self.put_card()
        self.connected = self.state.start_session("codex")
        self.session.disconnect()

    def clear(self, *starts):
        return self.post("/api/clear", {"starts": list(starts)})

    def shown(self):
        """(the starts of the sessions, the starts of the cards)."""
        shown = self.read_state()
        return [entry["start"] for entry in shown["sessions"]], [entry["start"] for entry in shown["cards"]]

    def test_should_take_a_lost_session_off_the_page_and_keep_its_cards_in_the_archive(self):
        self.assertEqual(self.shown(), ([self.connected.start, self.session.start], [self.session.start]))
        card = (self.session.cards / f"{CARD_ID}.json").read_bytes()
        self.assertEqual(self.clear(self.session.start), (200, {"ok": True, "not_cleared": []}))
        self.assertEqual(self.shown(), ([self.connected.start], []))
        [folder] = self.archive.iterdir()
        self.assertRegex(folder.name, rf"^{re.escape(self.session.start)}\.\d{{8}}T\d{{6}}Z\.[0-9a-f]{{8}}$")
        self.assertEqual({file.name: file.read_bytes() for file in folder.iterdir()}, {f"{CARD_ID}.json": card})

    def test_should_refuse_a_session_that_connected_after_the_look_and_clear_the_others(self):
        back = self.state.start_session("claude", number=2, connected=False)
        shutil.copy(self.session.cards / f"{CARD_ID}.json", back.cards)
        self.assertEqual(len(self.shown()[1]), 2)
        back.connect()
        self.assertEqual(self.clear(back.start, self.session.start),
                         (200, {"ok": True, "not_cleared": [{"start": back.start, "error": "session-connected"}]}))
        self.assertEqual(self.shown(), ([self.connected.start, back.start], [back.start]))

    def test_should_refuse_a_session_whose_lock_cannot_be_opened(self):
        self.session.lock.unlink()
        self.session.lock.symlink_to(self.connected.lock)
        self.assertEqual(self.clear(self.session.start)[1]["not_cleared"],
                         [{"start": self.session.start, "error": "session-connected"}])
        self.assertTrue((self.session.cards / f"{CARD_ID}.json").exists())

    def test_should_take_back_the_permission_of_a_session_without_a_card(self):
        for number, missing in enumerate(((), ("cards",), ("cards", "done", "status", "")), 2):
            with self.subTest(missing=missing):
                session = self.state.start_session("claude", number, has_gh_switch=True)
                self.post("/api/gh-auto", {"start": session.start, "on": True})
                for name in missing:
                    (session.requests / name).rmdir()
                session.disconnect()
                self.assertIn(session.start, self.shown()[0])
                self.assertEqual(self.clear(session.start), (200, {"ok": True, "not_cleared": []}))
                self.assertNotIn(session.start, self.shown()[0])
                self.assertFalse((session.answers / "gh-auto.json").exists())

    def test_should_follow_no_link_in_the_place_of_a_folder(self):
        for name in ("cards", "requests"):
            with self.subTest(name=name):
                session = self.state.start_session("claude", len(name), connected=False)
                (session.cards / f"{CARD_ID}.json").write_text("kept")
                outside = self.state.root / f"outside-{name}"
                getattr(session, name).rename(outside)
                getattr(session, name).symlink_to(outside)
                self.assertEqual(self.clear(session.start), (200, {"ok": True, "not_cleared": []}))
                kept = outside if name == "cards" else outside / "cards"
                self.assertEqual((kept / f"{CARD_ID}.json").read_text(), "kept")
                moved = [entry.readlink() for entry in self.archive.glob(f"{session.start}.*")]
                # Without `requests` there is no folder of cards to move.
                self.assertEqual(moved, [outside] if name == "cards" else [])
                self.assertEqual(os.path.lexists(session.cards), name == "requests")

    @unittest.skipIf(os.geteuid() == 0, "root can write to any folder")
    def test_should_take_the_permission_back_also_when_the_cards_cannot_be_moved(self):
        session = self.state.start_session("claude", number=2, has_gh_switch=True)
        shutil.copy(self.session.cards / f"{CARD_ID}.json", session.cards)
        self.post("/api/gh-auto", {"start": session.start, "on": True})
        session.disconnect()
        session.requests.chmod(0o500)
        self.addCleanup(session.requests.chmod, 0o700)
        with contextlib.redirect_stderr(io.StringIO()):
            _, answer = self.clear(session.start)
        self.assertEqual(answer["not_cleared"], [{"start": session.start, "error": "not-cleared"}])
        self.assertEqual(list(session.answers.iterdir()), [])
        self.assertIn(session.start, self.shown()[1])

    def test_should_say_which_session_could_not_be_cleared(self):
        (self.state.folder / "owner").symlink_to(self.state.root)
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            _, answer = self.clear(self.session.start)
        self.assertEqual(answer["not_cleared"], [{"start": self.session.start, "error": "not-cleared"}])
        self.assertIn(f"the cards of {self.session.start} are not cleared: symbolic-link", log.getvalue())
        self.assertEqual(self.shown()[1], [self.session.start])

    def test_should_take_all_sessions_that_one_page_can_show(self):
        gone = [f"{'x' * 97}{number}.20261224T120000Z.00000000" for number in range(100, 299)]
        status, answer = self.clear(*gone, self.session.start)
        self.assertEqual((status, [entry["start"] for entry in answer["not_cleared"]]), (200, gone))
        self.assertEqual(self.shown()[1], [])

    def test_should_refuse_what_is_no_list_of_sessions(self):
        for starts in ([], "x", None, ["../x"], [1], [self.session.start] * (state.MAX_SESSIONS_SHOWN + 1)):
            with self.subTest(starts=starts):
                self.assertEqual(self.post("/api/clear", {"starts": starts}), (400, {"error": "bad-request"}))
        self.assertEqual(self.shown()[1], [self.session.start])


class AllowlistTest(ServerTestCase):
    paths = (("GET", "/api/allowlist"), ("POST", "/api/allowlist/check"), ("POST", "/api/allowlist/save"),
             ("POST", "/api/allowlist/apply"))

    def content(self, text=f"{LIST_TEXT}new.example.com\n", **changes):
        return {"text": text, "digest": self.digest(), **changes}

    def digest(self):
        return hashlib.sha256(self.state.allowlist.read_bytes()).hexdigest()

    def use_docker(self, script):
        """Puts a stand-in for docker on PATH, the only program there."""
        folder = self.state.root / "bin"
        folder.mkdir()
        write_docker(folder, script)
        changed = mock.patch.dict(os.environ, {"PATH": str(folder)})
        changed.start()
        self.addCleanup(changed.stop)

    def assert_each(self, status, **headers):
        """Every path of the allowlist refuses these headers, and the file stays as it is."""
        for method, path in self.paths:
            content = {"digest": self.digest()} if path == "/api/allowlist/apply" else self.content()
            body = json.dumps(content).encode() if method == "POST" else None
            if method == "GET" and "Origin" in headers:
                continue
            with self.subTest(path=path, headers=headers):
                self.assertEqual(self.request(method, path, body, **headers)[0], status)
        self.assertEqual((self.state.allowlist.read_text(), self.server.panel.applier.progress()), (LIST_TEXT, None))

    def test_should_refuse_a_request_with_missing_wrong_or_repeated_headers(self):
        port = self.server.server_port
        for token in (None, "", "wrong", [TOKEN, TOKEN]):
            self.assert_each(403, X_Devenv_Panel_Token=token)
        for host in (None, "127.0.0.1", f"localhost:{port}", f"evil.example:{port}", [self.address, self.address]):
            self.assert_each(403, Host=host)
        own = f"http://{self.address}"
        for origin in (None, "null", "http://evil.example", f"https://{self.address}", [own, own]):
            self.assert_each(403, Origin=origin)

    def test_should_refuse_another_method(self):
        for method, path in (("POST", "/api/allowlist"), ("GET", "/api/allowlist/check"),
                             ("GET", "/api/allowlist/save"), ("GET", "/api/allowlist/apply"),
                             ("PUT", "/api/allowlist/save"),
                             ("DELETE", "/api/allowlist")):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.request(method, path, b"{}" if method == "POST" else None)[0], 405)

    def test_should_read_check_and_save_the_file(self):
        read = json.loads(self.request("GET", "/api/allowlist")[2])
        self.assertEqual((read["text"], read["reason"]), (LIST_TEXT, None))
        content = {"text": f"{LIST_TEXT}new.example.com\n", "digest": read["digest"]}
        status, checked = self.post("/api/allowlist/check", content)
        self.assertEqual((status, checked["ok"], checked["can_save"]), (200, True, True))
        self.assertEqual(self.state.allowlist.read_text(), LIST_TEXT)
        status, saved = self.post("/api/allowlist/save", content)
        self.assertEqual((status, saved["ok"], self.state.allowlist.read_text()), (200, True, content["text"]))
        self.assertEqual(saved["digest"], json.loads(self.request("GET", "/api/allowlist")[2])["digest"])
        self.assertEqual(self.read_state()["allowlist"]["lines_on"], 2)

    def test_should_give_the_code_and_the_status_of_a_refusal(self):
        for status, code, content in ((409, "allowlist-changed", self.content(digest="0" * 64)),
                                      (409, "allowlist-invalid", self.content("*.example.com\n")),
                                      (409, "allowlist-too-large", self.content("#" * (allowlist.MAX_FILE_BYTES + 1))),
                                      (400, "bad-request", self.content(path="/x"))):
            with self.subTest(code=code):
                self.assertEqual(self.post("/api/allowlist/save", content), (status, {"error": code}))

    def test_should_have_a_status_for_every_refusal_of_the_allowlist(self):
        self.assertLessEqual({*allowlist.ERROR_CODES, *apply.ERROR_CODES}, set(server.STATUS_BY_CODE))

    def test_should_take_a_body_up_to_the_limit_of_its_path(self):
        switch = b'{"id": "inbox", "on": true}'
        for path, body, most, code in (("/api/switch", switch, server.MAX_BODY_BYTES, None),
                                       ("/api/later", b"{}", server.MAX_BODY_BYTES, "bad-request"),
                                       ("/api/allowlist/apply", b"{}", server.MAX_BODY_BYTES, "bad-request"),
                                       ("/api/allowlist/check", json.dumps(self.content()).encode(), 512 * 1024, None),
                                       ("/api/allowlist/save", json.dumps(self.content()).encode(), 512 * 1024, None)):
            with self.subTest(path=path):
                # The length alone: the server refuses it unread, and a client that still sends can miss the answer.
                self.assertEqual(self.post(path, b"", Content_Length=str(most + 1)), (400, {"error": "bad-request"}))
                self.assertEqual(self.post(path, body.ljust(most))[1].get("error"), code)

    def test_should_take_the_largest_text_that_a_file_may_have(self):
        text = "shop.example.com\n#" + '"' * (allowlist.MAX_FILE_BYTES - 18)
        self.assertEqual(self.post("/api/allowlist/save", self.content(text))[0], 200)
        self.assertEqual(self.state.allowlist.stat().st_size, allowlist.MAX_FILE_BYTES)

    def test_should_show_the_questions_while_a_save_waits_for_the_lock(self):
        holder = os.open(self.state.root, os.O_RDONLY)
        self.addCleanup(os.close, holder)
        fcntl.flock(holder, fcntl.LOCK_EX)
        content, answers = self.content(), []
        saving = threading.Thread(target=lambda: answers.append(self.post("/api/allowlist/save", content)))
        saving.start()
        started = time.monotonic()
        self.read_state()
        self.assertLess(time.monotonic() - started, allowlist.LOCK_SECONDS / 2)
        fcntl.flock(holder, fcntl.LOCK_UN)
        saving.join(CLIENT_SECONDS)
        self.assertEqual(answers[0][0], 200)

    def test_should_answer_an_apply_at_once_and_show_in_the_state_how_it_goes(self):
        started, may_end = self.state.root / "started", self.state.root / "may-end"
        self.addCleanup(may_end.touch)
        self.use_docker(f"touch {started}; until [ -e {may_end} ]; do sleep 0.05; done")
        self.assertIsNone(self.read_state()["allowlist_apply"])
        shown = self.read_state()["allowlist"]["digest"]
        self.assertEqual(self.post("/api/allowlist/apply", {"digest": shown}), (200, {"ok": True}))
        wait_for(started.exists)
        # The list and the questions stay in use while docker works.
        self.assertEqual(self.post("/api/answer", {**self.put_card(), "choice": 1}), (200, {"ok": True}))
        self.assertEqual(self.post("/api/allowlist/save", self.content())[0], 200)
        running = self.read_state()
        self.assertEqual((running["allowlist_apply"]["digest"], running["allowlist_apply"]["over"]), (shown, None))
        self.assertNotEqual(running["allowlist"]["digest"], shown)
        second = self.post("/api/allowlist/apply", {"digest": self.digest()})
        self.assertEqual(second, (409, {"error": "apply-running"}))
        may_end.touch()
        wait_for(lambda: self.read_state()["allowlist_apply"]["over"])
        self.assertEqual(self.read_state()["allowlist_apply"]["sessions"], [])

    def test_should_refuse_to_apply_a_list_that_the_page_does_not_show(self):
        for status, code, content in ((409, "allowlist-changed", {"digest": "0" * 64}),
                                      (400, "bad-request", {"digest": self.digest(), "list": LIST_TEXT})):
            with self.subTest(code=code):
                self.assertEqual(self.post("/api/allowlist/apply", content), (status, {"error": code}))

    def test_should_have_no_such_path_without_an_allowlist(self):
        self.server.panel.allowlist = self.server.panel.applier = None
        for method, path in self.paths:
            with self.subTest(path=path):
                self.assertEqual(self.request(method, path, b"{}" if method == "POST" else None)[0], 404)
        self.assertIsNone(self.read_state()["allowlist"])
        self.assertIsNone(self.read_state()["allowlist_apply"])


class SlowClientTest(ServerTestCase):
    """A client that sends nothing, half a request or one byte at a time. A browser's spare connection is one."""

    def slow_client(self):
        client = socket.create_connection(("127.0.0.1", self.server.server_port), CLIENT_SECONDS)
        self.addCleanup(client.close)
        return client

    def test_should_answer_while_other_clients_send_nothing(self):
        for _ in range(3):
            self.slow_client()
        started = time.monotonic()
        self.assertEqual(self.request("GET", "/")[0], 200)
        self.assertLess(time.monotonic() - started, server.CONNECTION_SECONDS / 2)

    def test_should_answer_one_request_of_the_api_at_a_time(self):
        read_core = self.server.panel.read_core
        inside, most_inside = [], []

        def slow_read_core():
            inside.append(1)
            most_inside.append(len(inside))
            time.sleep(0.2)
            inside.pop()
            return read_core()
        self.server.panel.read_core = slow_read_core
        clients = [threading.Thread(target=self.read_state) for _ in range(3)]
        for client in clients:
            client.start()
        for client in clients:
            client.join()
        self.assertEqual(most_inside, [1, 1, 1])


class SlowUnitTest(ServerTestCase):
    client_seconds = WAIT_SECONDS

    def new_panel(self):
        self.read_started, self.may_end = threading.Event(), threading.Event()

        def read(context):
            self.read_started.set()
            self.may_end.wait(CLIENT_SECONDS)
            return BOARD, []
        self.addCleanup(self.may_end.set)
        return state.Panel(str(self.state.folder), str(self.state.workspace),
                           units=(Unit(id="conveyor", script="conveyor.js", read=read, most_bytes=1024),))

    def wait_for_the_unit(self):
        # Its client gives up when the test fails: no news then.
        with contextlib.suppress(socket.timeout):
            self.read_state()

    def test_should_take_an_answer_and_show_the_cards_while_a_unit_is_read(self):
        request = self.put_card()
        waiting = threading.Thread(target=self.wait_for_the_unit, daemon=True)
        waiting.start()
        self.addCleanup(waiting.join, WAIT_SECONDS)
        self.addCleanup(self.may_end.set)
        self.assertTrue(self.read_started.wait(WAIT_SECONDS), "no request reads the unit")
        try:
            self.assertEqual(self.post("/api/answer", {**request, "choice": 1}), (200, {"ok": True}))
            read = self.read_state()
        except socket.timeout:
            self.fail("a request waits for the read of the unit")
        self.assertFalse(self.may_end.is_set())
        self.assertEqual((read["cards"][0]["state"], read["units"]["conveyor"]["problem"]), ("sent", "not-read"))


class PageFilesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = write_page_files(Path(folder.name) / "static", UNITS)
        self.page = self.folder / "index.html"

    def read_page(self):
        return server.PageFiles(self.folder, UNITS, "en").read("/")[1].decode()

    def test_should_put_the_files_of_the_units_in_the_place_of_the_markers(self):
        self.page.write_text("<head>\n<!-- unit styles -->\n<b>\n  <!-- unit scripts -->\n</head>\n")
        self.assertEqual(self.read_page(), """\
<head>
<link rel="stylesheet" href="/static/units/activity.css">
<link rel="stylesheet" href="/static/units/conveyor.css">
<link rel="stylesheet" href="/static/units/addons.css">
<link rel="stylesheet" href="/static/units/help.css">
<b>
<script src="/static/units/activity.js" defer></script>
<script src="/static/units/conveyor.js" defer></script>
<script src="/static/units/addons.js" defer></script>
<script src="/static/units/help.js" defer></script>
</head>
""")

    def test_should_refuse_a_page_without_each_marker_alone_on_one_line(self):
        for page in ("<!-- unit styles -->\n", "<!-- unit scripts -->\n", "<!-- unit styles --><!-- unit scripts -->",
                     "<!-- unit styles -->\n" * 2 + "<!-- unit scripts -->\n"):
            with self.subTest(page=page), self.assertRaisesRegex(ValueError, "index.html must hold the line"):
                self.page.write_text(page)
                self.read_page()

    def test_should_refuse_a_folder_without_a_file_of_the_core(self):
        (self.folder / "ui.js").unlink()
        with self.assertRaisesRegex(ValueError, "missing or cannot be read: .*/static/ui.js"):
            self.read_page()

    def test_should_refuse_a_file_that_cannot_be_read(self):
        read_bytes = Path.read_bytes

        def fail_for_one(path):
            if path.name == "help.css":
                raise PermissionError
            return read_bytes(path)
        with mock.patch.object(Path, "read_bytes", fail_for_one), \
                self.assertRaisesRegex(ValueError, "missing or cannot be read: .*/static/units/help.css"):
            self.read_page()

    def test_should_give_the_paths_and_types_of_the_core_and_the_units(self):
        files = server.static_files((Unit(id="reports", script="reports.js", style="look.css"),
                                     Unit(id="help", script="help.js")))
        self.assertEqual({path: files[path] for path in files.keys() - server.CORE_FILES.keys()}, {
            "/static/units/reports.js": ("units/reports.js", "text/javascript; charset=utf-8"),
            "/static/units/look.css": ("units/look.css", "text/css; charset=utf-8"),
            "/static/units/help.js": ("units/help.js", "text/javascript; charset=utf-8")})

    def test_should_refuse_a_table_for_a_name_that_breaks_the_rule(self):
        with self.assertRaisesRegex(ValueError, "script"):
            server.static_files((Unit(id="reports", script="../app.js"),))


class ConnectionLimitTest(ServerTestCase):
    connection_seconds = SHORT_CONNECTION_SECONDS
    max_connections = 2

    def assert_closed_by_the_server(self, client, within):
        client.settimeout(within)
        try:
            self.assertEqual(client.recv(1), b"")
        except ConnectionError:
            pass  # closed with data unread: the same end

    def test_should_close_a_client_that_sends_nothing_or_half_a_request(self):
        for sent in (b"", b"GET / HT", b"GET / HTTP/1.1\r\nHost: a\r\n"):
            with self.subTest(sent=sent):
                with socket.create_connection(("127.0.0.1", self.server.server_port), CLIENT_SECONDS) as slow:
                    slow.sendall(sent)
                    self.assert_closed_by_the_server(slow, SHORT_CONNECTION_SECONDS * 6)

    def test_should_close_a_client_that_sends_one_byte_at_a_time(self):
        with socket.create_connection(("127.0.0.1", self.server.server_port), CLIENT_SECONDS) as slow:
            stop = threading.Event()

            def drip():
                with contextlib.suppress(OSError):
                    while not stop.wait(SHORT_CONNECTION_SECONDS / 5):
                        slow.sendall(b"G")
            dripping = threading.Thread(target=drip)
            dripping.start()
            try:
                self.assert_closed_by_the_server(slow, SHORT_CONNECTION_SECONDS * 6)
            finally:
                stop.set()
                dripping.join()

    def test_should_let_ctrl_c_out_when_it_comes_after_the_start_of_the_thread(self):
        start = threading.Thread.start

        def start_and_end(thread):
            start(thread)
            thread.join()
            raise KeyboardInterrupt
        ours, theirs = socket.socketpair()
        theirs.close()
        with ours, mock.patch.object(threading.Thread, "start", start_and_end), self.assertRaises(KeyboardInterrupt):
            self.server.process_request(ours, ("127.0.0.1", 0))

    def test_should_give_the_place_back_when_no_thread_can_start(self):
        ours, theirs = socket.socketpair()
        failing = mock.patch.object(threading.Thread, "start", side_effect=RuntimeError)
        with ours, theirs, failing:
            for _ in range(self.max_connections + 1):
                with self.assertRaises(RuntimeError):
                    self.server.process_request(ours, ("127.0.0.1", 0))

    def test_should_close_a_connection_over_the_limit_at_once(self):
        held = [socket.create_connection(("127.0.0.1", self.server.server_port), CLIENT_SECONDS) for _ in range(2)]
        try:
            # The two are in their threads once the server has taken a third one.
            with socket.create_connection(("127.0.0.1", self.server.server_port), CLIENT_SECONDS) as third:
                self.assert_closed_by_the_server(third, SHORT_CONNECTION_SECONDS / 2)
        finally:
            for client in held:
                client.close()

    def test_should_take_connections_again_when_the_slow_ones_are_over(self):
        held = [socket.create_connection(("127.0.0.1", self.server.server_port), CLIENT_SECONDS) for _ in range(2)]
        try:
            for client in held:
                self.assert_closed_by_the_server(client, SHORT_CONNECTION_SECONDS * 6)
            self.assertEqual(self.request("GET", "/")[0], 200)
        finally:
            for client in held:
                client.close()


class ProgramTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.state = self.root / "state"
        self.program = self.copy_of_the_program()

    def copy_of_the_program(self):
        """The real program beside small stand-ins for the files of the page."""
        folder = self.root / "panel"
        (folder / "devenv_panel").mkdir(parents=True)
        shutil.copy(PANEL, folder)
        shutil.copy(RECORDER, folder)
        shutil.copy(PANEL.parent / "apply-allowlist.sh", folder)
        for module in (PANEL.parent / "devenv_panel").glob("*.py"):
            shutil.copy(module, folder / "devenv_panel")
        write_page_files(folder / "devenv_panel" / "static", UNITS)
        return folder / PANEL.name

    def command(self, **options):
        given = {"workspace": self.workspace, "state": self.state, "slug": SLUG, "port": 0, **options}
        arguments = [f"--{name.replace('_', '-')}={value}" for name, value in given.items()]
        return [sys.executable, "-I", str(self.program), *arguments]

    def start(self, **options):
        """Returns the process, and the address and the token of its first line."""
        process = subprocess.Popen(self.command(**options), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(process.communicate)
        self.addCleanup(process.kill)
        line = process.stdout.readline()
        self.assertRegex(line, r"^devenv panel: http://127\.0\.0\.1:[0-9]+/#t=[A-Za-z0-9_-]{20,}\n$")
        address, token = line.split()[-1].split("/#t=")
        return process, address, token

    def stop(self, process):
        """As Ctrl-C does. Returns what the program wrote to stderr."""
        process.send_signal(signal.SIGINT)
        return process.communicate(timeout=CLIENT_SECONDS)[1]

    def assert_refused(self, reason, **options):
        try:
            run = subprocess.run(self.command(**options), capture_output=True, text=True, timeout=REFUSAL_SECONDS)
        except subprocess.TimeoutExpired:
            self.fail("the panel started")
        self.assertEqual((run.returncode, run.stdout, run.stderr.count("\n")), (2, "", 1), run.stderr)
        self.assertIn(reason, run.stderr)

    def test_should_refuse_a_state_folder_inside_the_workspace(self):
        self.assert_refused("lies inside the workspace", state=self.workspace / "a" / "state")

    def test_should_make_nothing_inside_the_workspace_when_it_refuses(self):
        self.assert_refused("lies inside the workspace", state=self.workspace / "a" / "state")
        self.assertEqual(os.listdir(self.workspace), [])

    def test_should_refuse_a_state_path_with_a_parent_part(self):
        self.assert_refused("'..'", state=f"{self.workspace}/new/../../elsewhere")

    def test_should_make_nothing_inside_the_workspace_for_a_state_path_with_a_parent_part(self):
        self.assert_refused("'..'", state=f"{self.workspace}/new/../../elsewhere")
        self.assertEqual(os.listdir(self.workspace), [])

    def test_should_refuse_a_state_folder_that_docker_cannot_mount(self):
        self.assert_refused("which docker cannot mount", state=self.state.with_name("a:b"))

    def test_should_refuse_a_workspace_inside_the_state_folder(self):
        workspace = self.state / "workspace"
        self.state.mkdir(0o700)
        workspace.mkdir()
        self.assert_refused("lies inside the state folder", workspace=workspace)

    def test_should_refuse_a_state_folder_that_lies_inside_the_workspace_through_a_link(self):
        (self.workspace / "inner").mkdir()
        (self.root / "link").symlink_to(self.workspace / "inner")
        self.assert_refused("lies inside the workspace", state=self.root / "link" / "state")

    def test_should_refuse_the_workspace_itself_as_the_state_folder(self):
        self.assert_refused("lies inside the workspace", state=self.workspace)

    def test_should_refuse_a_state_folder_that_is_a_link(self):
        (self.root / "real").mkdir(0o700)
        self.state.symlink_to(self.root / "real")
        for given in (self.state, f"{self.state}/"):
            with self.subTest(given=given):
                self.assert_refused("is a symbolic link", state=given)

    def test_should_refuse_a_state_folder_that_is_open_to_others(self):
        self.state.mkdir()
        self.state.chmod(0o750)
        self.assert_refused("is open to group or others")

    def test_should_refuse_a_state_folder_that_is_a_file(self):
        self.state.touch(0o600)
        self.assert_refused("is not a directory")

    def test_should_refuse_a_workspace_state_folder_that_is_a_link(self):
        self.state.mkdir(0o700)
        (self.root / "real").mkdir(0o700)
        (self.state / SLUG).symlink_to(self.root / "real")
        self.assert_refused("is a symbolic link")

    def test_should_refuse_a_workspace_state_folder_that_is_open_to_others(self):
        self.state.mkdir(0o700)
        (self.state / SLUG).mkdir()
        (self.state / SLUG).chmod(0o705)
        self.assert_refused("is open to group or others")

    @unittest.skipIf(os.geteuid() == 0, "root owns the folder")
    def test_should_refuse_a_state_folder_of_another_user(self):
        self.assert_refused("belongs to another user", state="/usr")

    def test_should_refuse_a_slug_that_does_not_match(self):
        for slug in ("..", "../x-1a2b3c4d", "Shop-1a2b3c4d", "shop", "", f"{SLUG}\n"):
            with self.subTest(slug=slug):
                self.assert_refused("--slug", slug=slug)

    def test_should_refuse_a_host_run_template_that_cannot_be_used(self):
        for template in ("run.sh", "run {script} {other}", "run {script} {", "run {script!r}", ""):
            with self.subTest(template=template):
                self.assert_refused("--host-run", host_run=template)

    def test_should_refuse_a_host_run_template_with_a_field_inside_quotes(self):
        self.assert_refused("outside quotes", host_run='cd "{workspace}" && bash {script}')

    def test_should_refuse_a_wrong_language_code(self):
        self.assert_refused("--lang", lang="english")

    def test_should_refuse_a_port_that_is_taken(self):
        with socket.create_server(("127.0.0.1", 0)) as taken:
            self.assert_refused("cannot listen on port", port=taken.getsockname()[1])

    def test_should_refuse_to_start_without_a_file_of_a_unit(self):
        (self.program.parent / "devenv_panel" / "static" / "units" / "conveyor.js").unlink()
        self.assert_refused("static/units/conveyor.js")

    def test_should_refuse_to_start_with_units_that_cannot_stand_together(self):
        with open(self.program.parent / "devenv_panel" / "units.py", "a") as module:
            module.write("\nUNITS += UNITS[:1]\n")
        self.assert_refused(f"two units have the id {UNITS[0].id!r}")

    def capabilities_file(self):
        return self.state / SLUG / "settings" / "capabilities.json"

    def test_should_say_which_later_card_keys_and_what_of_the_add_ons_it_takes(self):
        self.start()
        self.assertEqual(json.loads(self.capabilities_file().read_bytes()),
                         {"format": 1, "card_keys": ["agent"], "addons": ["switch", "status"]})
        self.assertEqual(stat.S_IMODE(self.capabilities_file().stat().st_mode), 0o600)

    def test_should_take_back_what_it_said_when_it_ends(self):
        process, _, _ = self.start()
        self.assertTrue(self.capabilities_file().is_file())
        log = self.stop(process)
        self.assertEqual((self.capabilities_file().exists(), log, process.returncode), (False, "", 0))

    def test_should_say_nothing_when_the_port_is_taken(self):
        with socket.create_server(("127.0.0.1", 0)) as taken:
            self.assert_refused("cannot listen on port", port=taken.getsockname()[1])
        self.assertFalse(self.capabilities_file().exists())

    def test_should_start_with_one_line_when_it_cannot_write_what_it_takes(self):
        folder = self.state / SLUG
        folder.mkdir(parents=True, mode=0o700)
        self.state.chmod(0o700)
        folder.chmod(0o700)
        (folder / "settings").touch()
        process, _, _ = self.start()
        lines = self.stop(process).splitlines()
        self.assertEqual((len(lines), process.returncode), (1, 0), lines)
        self.assertIn("devenv panel: cannot write settings/capabilities.json", lines[0])

    def test_should_make_the_missing_state_folders_with_mode_0700(self):
        self.start()
        modes = [stat.S_IMODE(folder.stat().st_mode) for folder in (self.state, self.state / SLUG)]
        self.assertEqual(modes, [0o700, 0o700])

    def test_should_give_the_state_to_the_holder_of_the_printed_token(self):
        _, address, token = self.start(lang="ru")
        self.assertEqual(self.state_of(address, token)["lang"], "ru")

    def state_of(self, address, token):
        connection = http.client.HTTPConnection(address.replace("http://", ""), timeout=CLIENT_SECONDS)
        with contextlib.closing(connection):
            connection.request("GET", "/api/state", headers={"X-Devenv-Panel-Token": token})
            return json.loads(connection.getresponse().read())

    def test_should_start_and_say_what_is_wrong_with_an_allowlist_it_cannot_use(self):
        os.mkfifo(self.root / "pipe")
        for reason, path in (("missing", self.root / "none.txt"), ("not-a-regular-file", self.root),
                             ("not-a-regular-file", self.root / "pipe"), ("not-a-full-path", "-x")):
            with self.subTest(path=path):
                process, *page = self.start(allowlist=path)
                self.assertEqual(self.state_of(*page)["allowlist"],
                                 {"path": str(path), "reason": reason, "digest": None, "lines_on": None,
                                  "changed": None})
                self.assertEqual(self.stop(process), "")

    def test_should_know_the_list_of_its_own_clone_and_of_its_project(self):
        for reason, path in (("file-of-the-clone", self.root / "allowlist.txt"),
                             ("inside-project", self.workspace / "allowlist.txt"), (None, self.root / "own.txt")):
            path.write_text(LIST_TEXT)
            with self.subTest(path=path):
                _, *page = self.start(allowlist=path)
                self.assertEqual(self.state_of(*page)["allowlist"]["reason"], reason)

    def test_should_show_a_host_command_that_records_its_run(self):
        made = FakeState(self.root / "made")
        self.addCleanup(made.close)
        made.start_session().submit(**HOST_RUN_CARD)
        _, *page = self.start(workspace=made.workspace, state=made.state, host_run="exit 3; bash {script}")
        command = self.state_of(*page)["cards"][0]["host_command"]
        python, *options, recorder = shlex.split(command)[:5]
        self.assertTrue(os.path.isabs(python))
        self.assertEqual((options, recorder), (["-I", "-B", "-S"], str(self.program.with_name(RECORDER.name))))
        run = subprocess.run(["bash", "-c", command], stdin=subprocess.DEVNULL, timeout=CLIENT_SECONDS)
        shown = self.state_of(*page)["cards"][0]["run"]
        self.assertEqual((run.returncode, shown["state"], shown["exit"]), (3, "ended", 3))

    def test_should_write_the_token_nowhere(self):
        process, _, token = self.start()
        log = self.stop(process)
        files = [path.read_text() for path in self.root.rglob("*") if path.is_file()]
        self.assertNotIn(token, "".join([log, *files]))

    def test_should_end_at_the_first_ctrl_c_while_it_applies_the_allowlist(self):
        folder, listed, started = self.root / "bin", self.root / "own.txt", self.root / "started"
        folder.mkdir()
        # It ends by itself soon after the test.
        write_docker(folder, f"touch {started}; exec sleep {REFUSAL_SECONDS}")
        listed.write_text(LIST_TEXT)
        with mock.patch.dict(os.environ, {"PATH": str(folder)}):
            process, address, token = self.start(allowlist=listed)
        body = json.dumps({"digest": hashlib.sha256(listed.read_bytes()).hexdigest()}).encode()
        connection = http.client.HTTPConnection(address.partition("//")[2], timeout=CLIENT_SECONDS)
        with contextlib.closing(connection):
            connection.request("POST", "/api/allowlist/apply", body, {
                "Origin": address, "Content-Type": "application/json", "X-Devenv-Panel-Token": token})
            self.assertEqual(connection.getresponse().status, 200)
        wait_for(started.exists)
        began = time.monotonic()
        self.assertEqual((self.stop(process), process.returncode), ("", 0))
        self.assertLess(time.monotonic() - began, WAIT_SECONDS)

    def test_should_end_cleanly_at_ctrl_c(self):
        process, _, _ = self.start()
        self.assertEqual((self.stop(process), process.returncode), ("", 0))


if __name__ == "__main__":
    unittest.main()
