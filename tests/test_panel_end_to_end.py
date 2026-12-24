#!/usr/bin/env python3
"""Run with python3 tests/test_panel_end_to_end.py. Two fake sessions send cards with owner-ask, the owner answers over
HTTP, and owner-ask gives the answer to the right session."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import server, state  # noqa: E402
from devenv_panel.units import UNITS  # noqa: E402
from panel_demo_state import CHOICE_CARD, HTML_CARD, FakeState, write_page_files  # noqa: E402

TIMEOUT_SECONDS = 30
EXIT_NO_PANEL = 3


class EndToEndTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = FakeState(folder.name)
        self.addCleanup(self.state.close)
        self.claude = self.state.start_session("claude")
        self.codex = self.state.start_session("codex")
        self.panel = state.Panel(str(self.state.folder), str(self.state.workspace), units=UNITS)
        self.token = server.new_token()
        page = write_page_files(Path(folder.name) / "static", UNITS)
        self.server = server.PanelServer(self.panel, self.token, 0, static_folder=page)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def call(self, path, content=None):
        address = f"http://{self.server.host}"
        headers = {"X-Devenv-Panel-Token": self.token, "Origin": address, "Content-Type": "application/json"}
        body = None if content is None else json.dumps(content).encode()
        request = urllib.request.Request(address + path, data=body, headers=headers)
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)

    def cards(self):
        return {entry["id"]: entry for entry in self.call("/api/state")["cards"]}

    def answer(self, card_id, **content):
        entry = self.cards()[card_id]
        self.call("/api/answer", {"start": entry["start"], "card": card_id, "card_sha256": entry["sha256"], **content})

    def ask(self, session, *arguments):
        return subprocess.run(session.owner_ask_command(*arguments), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", timeout=TIMEOUT_SECONDS)


class EndToEndTest(EndToEndTestCase):
    def test_should_show_the_cards_of_both_sessions(self):
        first, second = self.claude.submit(**CHOICE_CARD), self.codex.submit(**HTML_CARD)
        self.assertEqual({card_id: entry["start"] for card_id, entry in self.cards().items()},
                         {first: self.claude.start, second: self.codex.start})

    def test_should_show_the_agent_of_a_card_when_the_panel_takes_it(self):
        self.panel.announce()
        markers = ("DEVENV_ASKED_BY", "CODEX_THREAD_ID", "CLAUDECODE")
        environment = {name: value for name, value in os.environ.items() if name not in markers}
        sent = subprocess.run(self.claude.owner_ask_command("submit"), input=json.dumps(CHOICE_CARD),
                              env={**environment, "CLAUDECODE": "1"}, stdout=subprocess.PIPE, text=True,
                              encoding="utf-8", check=True, timeout=TIMEOUT_SECONDS)
        self.assertEqual(self.cards()[sent.stdout.split("\n", 1)[0]]["card"]["agent"], "Claude Code")

    def test_should_give_the_answer_to_a_session_that_waits(self):
        card = self.claude.submit(**CHOICE_CARD)
        environment = {**os.environ, "OWNER_ASK_POLL_SECONDS": "0.05"}
        waiter = subprocess.Popen(self.claude.owner_ask_command("wait", card, "--timeout", str(TIMEOUT_SECONDS)),
                                  stdout=subprocess.PIPE, text=True, encoding="utf-8", env=environment)
        self.addCleanup(waiter.communicate)
        self.addCleanup(waiter.kill)
        self.answer(card, choice=2, text="und die Prüfung")
        printed, _ = waiter.communicate(timeout=TIMEOUT_SECONDS)
        self.assertEqual(waiter.returncode, 0)
        self.assertIn("  choice 2: Use the price list\n  text: und die Prüfung\n", printed)

    def test_should_take_the_card_off_the_page_when_the_session_has_the_answer(self):
        card, other = self.claude.submit(**CHOICE_CARD), self.codex.submit(**HTML_CARD)
        self.answer(card, choice=1)
        self.ask(self.claude, "check")
        self.assertEqual(list(self.cards()), [other])

    def test_should_list_the_taken_card_as_recent(self):
        card = self.claude.submit(**CHOICE_CARD)
        self.answer(card, choice=1)
        self.ask(self.claude, "check")
        recent = [(entry["id"], entry["reason"]) for entry in self.call("/api/state")["recent"]]
        self.assertEqual(recent, [(card, "taken")])

    def test_should_give_the_answer_to_no_other_session(self):
        self.answer(self.claude.submit(**CHOICE_CARD), choice=1)
        self.codex.submit(**HTML_CARD)
        self.assertEqual(self.ask(self.codex, "check").stdout, "No new answer from the owner panel.\n")

    def test_should_send_the_sessions_to_the_terminal_when_the_switch_is_off(self):
        self.call("/api/switch", {"id": "inbox", "on": False})
        self.assertEqual(self.ask(self.claude, "status").returncode, EXIT_NO_PANEL)


class AddonEndToEndTest(EndToEndTestCase):
    """A tool of the workspace asks for a switch and reports; the owner clicks; nothing of the launcher is changed."""

    def setUp(self):
        super().setUp()
        folder = self.state.workspace / ".agents" / "addons"
        folder.mkdir(parents=True)
        (folder / "selftest.conf").write_text("title=Session self-test\nswitch=yes\nstatus=session\n")
        self.panel.announce()

    def entry(self):
        return self.call("/api/state")["units"]["addons"]["data"][1]

    def click(self, on):
        """As the page does: with the digest that the state gave it."""
        seen = {} if on is None else {"seen": self.entry()["switch"]["digest"]}
        self.call("/api/switch", {"id": "selftest", "on": on, **seen})

    def switch_in(self, session):
        """(what a tool in the session gets, its exit code)."""
        run = subprocess.run(session.panel_addon_command("switch", "selftest"), stdout=subprocess.PIPE, text=True,
                             timeout=TIMEOUT_SECONDS)
        return run.stdout, run.returncode

    def test_should_give_the_click_of_the_owner_to_the_tool_in_every_session(self):
        seen = [self.switch_in(self.claude)]
        for on in (True, False, None):
            self.click(on)
            seen.append(self.switch_in(self.claude))
            self.assertEqual(self.switch_in(self.codex), seen[-1])
            shown = self.entry()["switch"]
            self.assertEqual((shown["on"], shown["changed"]), (on, False))
        self.assertEqual(seen, [("unset\n", 2), ("on\n", 0), ("off\n", 1), ("unset\n", 2)])

    def test_should_leave_the_cards_alone_when_the_switch_of_a_tool_is_off(self):
        self.click(False)
        self.assertEqual(self.ask(self.claude, "status").returncode, 0)

    def test_should_show_the_reports_of_the_sessions(self):
        self.codex.report("selftest", "fail", "die Prüfung")
        self.claude.report("selftest", "running")
        shown = [(report["start"], report["state"], report["summary"]) for report in self.entry()["status"]]
        self.assertEqual(shown, [(self.claude.start, "running", ""), (self.codex.start, "fail", "die Prüfung")])


if __name__ == "__main__":
    unittest.main()
